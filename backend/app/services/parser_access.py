"""Bounded per-process public-site pacing and owner-isolated anonymous sessions."""
import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time
from weakref import WeakKeyDictionary

from sqlalchemy import select
from backend.app.models import Asset, CloneImport, utcnow
from backend.app.services.amazon_browser import BrowserState
from backend.app.services.amazon_parser import asin_from_url
from backend.app.services.clone_links import LinkError
from backend.app.services.parser_sites import same_site as same_country, product_id, site_for, china_variant_requested


class ProcessingBudget:
    def __init__(self,started=None):
        self.started=time.monotonic() if started is None else started
        self.queued_seconds=0;self.waiting_since=None

    @contextmanager
    def queue(self):
        if self.waiting_since is not None:raise RuntimeError('overlapping queue accounting')
        self.waiting_since=time.monotonic()
        try:yield
        finally:
            self.queued_seconds+=time.monotonic()-self.waiting_since
            self.waiting_since=None

    def active_seconds(self):
        now=time.monotonic();pending=now-self.waiting_since if self.waiting_since is not None else 0
        return max(0,now-self.started-self.queued_seconds-pending)

    async def run(self,coro,seconds):
        task=asyncio.create_task(coro)
        try:
            while True:
                remaining=seconds-self.active_seconds()
                if remaining<=0:raise asyncio.TimeoutError()
                done,_=await asyncio.wait({task},timeout=remaining)
                if done:return task.result()
        finally:
            if not task.done():task.cancel()
            await asyncio.gather(task,return_exceptions=True)


class AccessCoordinator:
    def __init__(self):
        self.page_gate=asyncio.Lock();self.browser_gate=asyncio.Lock();self.image_gate=asyncio.Semaphore(3);self.next_page=0;self.cooldown_until=0
        self.flights={};self.sessions=OrderedDict();self.job_gates={}

    def check(self):
        seconds=self.cooldown_until-time.monotonic()
        if seconds>0:raise LinkError(f'该站点暂时限制访问，已暂停新的解析请求，请约{max(1,round(seconds/60))}分钟后重试。','SITE_COOLDOWN')

    def trip(self,seconds):
        self.cooldown_until=max(self.cooldown_until,time.monotonic()+seconds)
        self.sessions.clear()

    async def wait_turn(self,interval):
        async with self.page_gate:
            self.check()
            delay=self.next_page-time.monotonic()
            if delay>0:await asyncio.sleep(delay)
            self.check();self.next_page=time.monotonic()+interval

    async def page(self,fetch,interval):
        await self.wait_turn(interval)
        return await fetch()

    @asynccontextmanager
    async def singleflight(self,key):
        lock,count=self.flights.get(key,(asyncio.Lock(),0));self.flights[key]=(lock,count+1)
        try:
            async with lock:yield
        finally:
            _,count=self.flights[key]
            if count==1:del self.flights[key]
            else:self.flights[key]=(lock,count-1)

    def session(self,owner):
        now=time.monotonic()
        self.sessions=OrderedDict((k,v) for k,v in self.sessions.items() if now-v[0]<600)
        _,state=self.sessions.pop(owner,(now,BrowserState()))
        self.sessions[owner]=(now,state)
        while len(self.sessions)>32:self.sessions.popitem(last=False)
        return state


_coordinators=WeakKeyDictionary()


def coordinator(factory,site='amazon_us'):
    loop=asyncio.get_running_loop()
    factories=_coordinators.setdefault(loop,WeakKeyDictionary())
    if factory not in factories:factories[factory]={}
    countries=factories[factory]
    if site not in countries:countries[site]=AccessCoordinator()
    return countries[site]


def cached_import(factory,owner,url,ident,version,ttl):
    if ttl<=0:return None
    asin=product_id(url)
    with factory() as session:
        rows=session.scalars(select(CloneImport).where(CloneImport.user_id==owner,CloneImport.id!=ident,
            CloneImport.adapter_version==version,CloneImport.status=='succeeded',
            CloneImport.completed_at>=utcnow()-timedelta(seconds=ttl)).order_by(CloneImport.completed_at.desc()).limit(100)).all()
        for row in rows:
            if not same_country(url,row.source_url):continue
            if row.entry in {'onebound_test','everyinfra_test'}:continue
            if row.platform!='amazon' and row.source_url!=url:continue
            if row.platform in {'taobao','tmall','1688'} and (row.source_url != url or china_variant_requested(url)):
                continue
            if not (row.source_url==url or asin and asin in {row.product_id or row.asin,product_id(row.source_url)}):continue
            try:
                ids=json.loads(row.asset_ids_json);metadata=json.loads(row.metadata_json)
                if any(str(stage.get('stage','')).startswith('onebound') for stage in metadata.get('stages',[])):continue
                fetched=metadata.get('fetched_at')
                if not fetched and metadata.get('cache_source_import_id'):continue
                fetched=datetime.fromisoformat(fetched) if fetched else row.completed_at
                if fetched.tzinfo is None:fetched=fetched.replace(tzinfo=timezone.utc)
                if fetched<utcnow()-timedelta(seconds=ttl):continue
                if {i.get('asset_id') for i in metadata.get('images',[])}!=set(ids):continue
            except (ValueError,TypeError,AttributeError):continue
            if not ids:continue
            assets=session.scalars(select(Asset).where(Asset.id.in_(ids),Asset.user_id==owner)).all()
            if len(assets)!=len(ids) or not all(Path(asset.file_path).is_file() for asset in assets):continue
            return dict(id=row.id,title=row.title,asin=row.product_id or row.asin,ids=ids,metadata=metadata,fetched_at=fetched.isoformat())
    return None
