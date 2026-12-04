import asyncio
from datetime import timedelta
from io import BytesIO
import json

import httpx
from PIL import Image
import pytest
from sqlalchemy import select

from backend.app.models import CloneImport, User, utcnow
from backend.app.services.amazon_browser import access_state, browser_response
from backend.app.services.clone_jobs import run_import
from backend.app.services.clone_links import LinkError
from backend.app.services.parser_access import AccessCoordinator, cached_import, ProcessingBudget
from backend.app.services.parser_metrics import parser_metrics
from backend.unit_tests.test_amazon_normalization import FIXTURE, URL
from backend.unit_tests.test_clone import db


CONTINUE='''<html><title>Amazon.com</title><form action="/errors_page/validateCaptcha" method="get"><input type="hidden" name="opaque" value="not-read"><button>Continue shopping</button></form></html>'''


@pytest.mark.parametrize('source,url,expected',[
    (CONTINUE,'https://www.amazon.com/dp/B00PIZ8FOA','continue'),
    (CONTINUE.replace('type="hidden"','type="text"'),'','verification'),
    ('<input id="captchacharacters">','','verification'),
    ('<title>Amazon Sign-In</title><input type="password">','','login'),
    ('<title>Amazon.com</title>','https://www.amazon.com/checkpoint/continue','verification'),
    ('<title>Normal product</title>','','open'),
])
def test_access_confirmation_is_distinct_from_human_challenges(source,url,expected):
    assert access_state(source,url)==expected


def test_browser_transport_keeps_browser_headers_and_does_not_leak_ip_cookies(monkeypatch):
    requests=[]
    async def ip(*args):return '8.8.8.8'
    monkeypatch.setattr('backend.app.services.amazon_browser.public_ip',ip)
    def handler(request):
        requests.append(request)
        return httpx.Response(200,content=b'ok',headers=[('set-cookie','anon_a=1; Path=/'),('set-cookie','anon_b=2; Path=/')])
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            status,body,headers=await browser_response(client,'https://www.amazon.com/dp/B00PIZ8FOA',{'user-agent':'actual-browser','cookie':'owned=public','authorization':'must-drop'})
            assert status==200 and body==b'ok' and '\n' in headers['set-cookie']
            await browser_response(client,'https://m.media-amazon.com/script.js',{'user-agent':'actual-browser'})
    asyncio.run(run())
    assert requests[0].url.host=='8.8.8.8'
    assert requests[0].headers['host']=='www.amazon.com'
    assert requests[0].headers['cookie']=='owned=public'
    assert 'authorization' not in requests[0].headers and 'cookie' not in requests[1].headers


def test_browser_transport_rejects_private_addresses_before_sending(monkeypatch):
    async def deny(*args):raise LinkError('private','INVALID_URL')
    monkeypatch.setattr('backend.app.services.amazon_browser.public_ip',deny)
    sent=[]
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:sent.append(req))) as client:
            with pytest.raises(LinkError):await browser_response(client,'https://www.amazon.com/dp/B00PIZ8FOA',{})
    asyncio.run(run());assert not sent


def install_fetch(monkeypatch):
    calls=[]
    async def fetch(url,**kwargs):
        calls.append('page' if kwargs.get('page') else 'image')
        if kwargs.get('page'):return FIXTURE.read_bytes(),url,'text/html'
        data=BytesIO();Image.new('RGB',(512,512),'red' if '71Lj' in url else 'blue').save(data,'PNG')
        return data.getvalue(),url,'image/png'
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    return calls


def create(factory,owner,url=URL):
    with factory() as session:
        task=CloneImport(user_id=owner,source_url=url,platform='amazon');session.add(task);session.commit();return task.id


def test_same_product_concurrent_requests_share_owned_cache_and_do_not_refresh_original_ttl(db,monkeypatch):
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    calls=install_fetch(monkeypatch)
    first,second=create(factory,owner),create(factory,owner)
    async def run():await asyncio.gather(run_import(first,factory,settings),run_import(second,factory,settings))
    asyncio.run(run())
    assert calls.count('page')==1 and calls.count('image')==2
    with factory() as session:
        rows=[session.get(CloneImport,i) for i in [first,second]]
        assert all(row.status=='succeeded' for row in rows)
        assert rows[0].asset_ids_json==rows[1].asset_ids_json
        metrics=parser_metrics(session)
        assert metrics['counts']['cache_hits']==1 and metrics['cache_hit_rate']==50
        cached=next(row for row in rows if json.loads(row.metadata_json)['cache_source_import_id'])
        meta=json.loads(cached.metadata_json);meta['fetched_at']=(utcnow()-timedelta(minutes=11)).isoformat();cached.metadata_json=json.dumps(meta)
        other=next(row for row in rows if row.id!=cached.id);other.completed_at=utcnow()-timedelta(minutes=11)
        session.commit()
    assert cached_import(factory,owner,URL,'new','amazon-us-v1',600) is None


def test_cache_never_reuses_another_users_assets(db,monkeypatch):
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    calls=install_fetch(monkeypatch)
    with factory() as session:
        other=User(phone='other-access',username='other-access',display_name='other',uid='other-access');session.add(other);session.commit();other_id=other.id
    first,second=create(factory,owner),create(factory,other_id)
    async def run():await run_import(first,factory,settings);await run_import(second,factory,settings)
    asyncio.run(run());assert calls.count('page')==2
    with factory() as session:assert session.get(CloneImport,first).asset_ids_json!=session.get(CloneImport,second).asset_ids_json


def test_direct_canonical_cache_hit_does_not_claim_a_new_asin_mapping(db,monkeypatch):
    factory,settings,owner=db;settings.parser_page_interval_seconds=0;calls=install_fetch(monkeypatch)
    first=create(factory,owner);second=create(factory,owner,'https://www.amazon.com/dp/B072MPKF5X')
    async def run():await run_import(first,factory,settings);await run_import(second,factory,settings)
    asyncio.run(run());assert calls.count('page')==1
    with factory() as session:
        meta=json.loads(session.get(CloneImport,second).metadata_json)
        assert not any(w['code']=='ASIN_NORMALIZED' for w in meta['warnings'])
        assert meta['requested_asin']=='B072MPKF5X' and not meta['identity_resolution']


def test_verification_stops_browser_and_cools_down_subsequent_uncached_requests(db,monkeypatch):
    factory,settings,owner=db;settings.parser_page_interval_seconds=0;calls=[]
    async def fetch(url,**kwargs):calls.append('fetch');return b'<input id="captchacharacters">',url,'text/html'
    async def render(url):calls.append('browser');raise AssertionError('must not attempt human verification')
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch);monkeypatch.setattr('backend.app.services.clone_jobs.rendered_html',render)
    first,second=create(factory,owner),create(factory,owner,'https://www.amazon.com/dp/B09VFHTBT7')
    async def run():await run_import(first,factory,settings);await run_import(second,factory,settings)
    asyncio.run(run());assert calls==['fetch']
    with factory() as session:
        assert session.get(CloneImport,first).error_code=='VERIFICATION_REQUIRED'
        assert session.get(CloneImport,second).error_code=='SITE_COOLDOWN'


def test_simple_confirmation_gets_one_browser_fallback(db,monkeypatch):
    factory,settings,owner=db;calls=install_fetch(monkeypatch);browser_calls=[]
    base_fetch=__import__('backend.app.services.clone_jobs',fromlist=['fetch_public']).fetch_public
    async def fetch(url,**kwargs):
        if kwargs.get('page'):return CONTINUE.encode(),url,'text/html'
        return await base_fetch(url,**kwargs)
    async def render(url):browser_calls.append(url);return FIXTURE.read_text(encoding='utf-8')
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch);monkeypatch.setattr('backend.app.services.clone_jobs.rendered_html',render)
    ident=create(factory,owner);asyncio.run(run_import(ident,factory,settings))
    assert browser_calls==[URL]
    with factory() as session:assert session.get(CloneImport,ident).status=='succeeded'


def test_page_pacing_and_cooldown_use_no_busy_retries(monkeypatch):
    now=[0.0];sleeps=[]
    monkeypatch.setattr('backend.app.services.parser_access.time.monotonic',lambda:now[0])
    async def sleep(seconds):sleeps.append(seconds);now[0]+=seconds
    monkeypatch.setattr('backend.app.services.parser_access.asyncio.sleep',sleep)
    async def fetch():return 'page'
    async def run():
        gate=AccessCoordinator();await gate.page(fetch,2);await gate.page(fetch,2)
        gate.trip(300)
        with pytest.raises(LinkError) as e:await gate.page(fetch,2)
        assert e.value.code=='SITE_COOLDOWN'
    asyncio.run(run());assert sleeps==[2]


def test_anonymous_sessions_are_owner_isolated_bounded_and_expire(monkeypatch):
    now=[0.0];monkeypatch.setattr('backend.app.services.parser_access.time.monotonic',lambda:now[0])
    gate=AccessCoordinator();one=gate.session('one');one.cookies=[{'name':'anonymous'}]
    assert gate.session('one') is one and gate.session('two').cookies==[]
    now[0]=601
    assert gate.session('one') is not one and gate.session('one').cookies==[]
    for i in range(40):gate.session(str(i))
    assert len(gate.sessions)==32


def test_waiting_for_browser_does_not_consume_processing_budget():
    async def run():
        budget=ProcessingBudget()
        async def work():
            with budget.queue():await asyncio.sleep(.08)
            await asyncio.sleep(.005)
            return 'done'
        assert await budget.run(work(),.05)=='done'
        assert budget.queued_seconds>=.075 and budget.active_seconds()<.05
    asyncio.run(run())


def test_actual_processing_timeout_still_cancels_work():
    async def run():
        budget=ProcessingBudget()
        with pytest.raises(asyncio.TimeoutError):await budget.run(asyncio.sleep(.2),.01)
    asyncio.run(run())


def test_parallel_downloads_are_bounded_and_keep_original_gallery_order(db,monkeypatch):
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    state={'active':0,'peak':0};completed=[]
    async def fetch(url,**kwargs):
        if kwargs.get('page'):
            asin=url.rsplit('/',1)[-1]
            body=f'<input id="ASIN" value="{asin}"><script>'+json.dumps({'colorImages':{'initial':[{'hiRes':f'https://m.media-amazon.com/images/I/{i}.jpg'} for i in range(1,5)]}})+'</script>'
            return body.encode(),url,'text/html'
        i=int(url.rsplit('/',1)[-1].split('.')[0]);state['active']+=1;state['peak']=max(state['peak'],state['active'])
        try:await asyncio.sleep((5-i)*.005)
        finally:state['active']-=1
        completed.append(i);data=BytesIO();Image.new('RGB',(512,512),(i*40,0,0)).save(data,'PNG')
        return data.getvalue(),url,'image/png'
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    ids=[create(factory,owner,'https://www.amazon.com/dp/'+asin) for asin in ['B000000001','B000000002']]
    async def run():await asyncio.gather(*(run_import(i,factory,settings) for i in ids))
    asyncio.run(run());assert 1<state['peak']<=3
    with factory() as session:
        for ident in ids:
            task=session.get(CloneImport,ident);meta=json.loads(task.metadata_json)
            assert task.status=='succeeded'
            assert [image['order'] for image in meta['images']]==[1,2,3,4]


@pytest.mark.parametrize('force_refresh', [False, True])
def test_explicit_refresh_bypasses_owned_cache_but_keeps_normal_cache_default(db,monkeypatch,force_refresh):
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    calls=install_fetch(monkeypatch)
    first,second=create(factory,owner),create(factory,owner)
    async def run():
        await run_import(first,factory,settings)
        await run_import(second,factory,settings,force_refresh=force_refresh)
    asyncio.run(run())
    assert calls.count('page')==(2 if force_refresh else 1)
    with factory() as session:
        task=session.get(CloneImport,second)
        assert task.status=='succeeded'
        meta=json.loads(task.metadata_json)
        assert bool(meta['cache_source_import_id']) is not force_refresh
        assert any(s['stage']=='force_refresh' for s in meta['stages']) is force_refresh


def test_forced_refresh_keeps_site_cooldown_and_clears_stale_images_on_failure(db,monkeypatch):
    from backend.app.services.parser_access import coordinator
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    calls=install_fetch(monkeypatch)
    ident=create(factory,owner)
    async def run():
        await run_import(ident,factory,settings)
        with factory() as session:
            task=session.get(CloneImport,ident);assert json.loads(task.asset_ids_json)
            task.status='queued';session.commit()
        coordinator(factory,'amazon_us').trip(60)
        await run_import(ident,factory,settings,force_refresh=True)
    asyncio.run(run())
    assert calls.count('page')==1
    with factory() as session:
        task=session.get(CloneImport,ident)
        assert task.status=='failed' and task.error_code=='SITE_COOLDOWN'
        assert json.loads(task.asset_ids_json)==[]
