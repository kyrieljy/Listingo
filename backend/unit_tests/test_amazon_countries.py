import asyncio
import json
from io import BytesIO
from unittest.mock import patch

import httpx
from PIL import Image
import pytest
from sqlalchemy import select

from backend.app.models import CloneImport,ParserSiteConfig
from backend.app.services.amazon_sites import AMAZON_SITES,country_for_url,same_country,versions_for
from backend.app.services.amazon_browser import access_state,browser_response
from backend.app.services.amazon_parser import extract_amazon
from backend.app.services.clone_jobs import run_import
from backend.app.services.parser_access import coordinator,cached_import
from backend.app.services.parser_metrics import parser_metrics
from backend.app.services.parser_network import SNIStream,NetworkProfile,active_network,proxy_public_ip
from backend.app.services.amazon_native_browser import BrowserRelay,secure_browser_url
from backend.unit_tests.test_clone import db


@pytest.mark.parametrize('site',AMAZON_SITES.values(),ids=lambda site:site.key)
def test_country_identity_mapping_and_local_confirmation(site):
    url=f'https://www.{site.domain}/dp/B000000001'
    assert country_for_url(url)==site
    assert country_for_url(url.replace(site.domain,site.domain+'.evil.test')) is None
    source=f'<head><link rel="canonical" href="https://www.{site.domain}/dp/B000000002"></head><input id="ASIN" value="B000000002"><script>'+json.dumps({'colorImages':{'initial':[{'asin':'B000000002','hiRes':'https://m.media-amazon.com/images/I/one.jpg'}]}})+'</script>'
    parsed=extract_amazon(source,url)
    assert len(parsed.images)==1 and parsed.page_asin=='B000000002'
    assert parsed.warnings[0]['code']=='ASIN_NORMALIZED'
    for label in site.continue_labels:
        form=f'<form action="/errors_page/validateCaptcha" method="get"><input type="hidden"><button>{label}</button></form>'
        assert access_state(form,url)=='continue'
        assert access_state(form+'<input id="captchacharacters">',url)=='verification'
    other='amazon.de' if site.domain!='amazon.de' else 'amazon.com'
    assert not extract_amazon(source.replace(site.domain,other),url).images


def test_country_locks_sessions_and_cooldowns_are_isolated(db):
    factory,_,owner=db
    async def run():
        us,de=coordinator(factory,'amazon_us'),coordinator(factory,'amazon_de')
        assert us is not de and us.image_gate is not de.image_gate
        assert us.session(owner) is not de.session(owner)
        us.trip(300)
        de.check()
        assert coordinator(factory,'amazon_de') is de
    asyncio.run(run())


def test_same_asin_does_not_reuse_another_countrys_images_and_metrics(db,monkeypatch):
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    calls=[]
    async def fetch(url,**kwargs):
        calls.append(url)
        if kwargs.get('page'):
            site=country_for_url(url)
            return ('<input id="ASIN" value="B000000001"><script>'+json.dumps({'colorImages':{'initial':[{'hiRes':f'https://m.media-amazon.com/images/I/{site.key}.jpg'}]}})+'</script>').encode(),url,'text/html'
        data=BytesIO();Image.new('RGB',(512,512),'red' if 'amazon_us' in url else 'blue').save(data,'PNG')
        return data.getvalue(),url,'image/png'
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    with factory() as session:
        rows=[CloneImport(user_id=owner,platform='amazon',source_url=f'https://www.{domain}/dp/B000000001') for domain in ('amazon.com','amazon.de')]
        session.add_all(rows);session.commit();ids=[r.id for r in rows]
    async def run():
        for ident in ids:await run_import(ident,factory,settings)
    asyncio.run(run())
    with factory() as session:
        rows=[session.get(CloneImport,i) for i in ids]
        assert all(row.status=='succeeded' for row in rows)
        assert rows[0].asset_ids_json!=rows[1].asset_ids_json
        assert parser_metrics(session,site='amazon_de')['counts']['closed']==1
        assert parser_metrics(session,site='amazon_us')['counts']['closed']==1
    # Even if the version were shared, the cache must enforce country identity.
    with factory() as session:
        us=session.get(CloneImport,ids[0]);us.adapter_version='amazon-de-v1';session.commit()
    assert cached_import(factory,owner,'https://www.amazon.de/dp/B000000001',ids[1],'amazon-de-v1',600) is None


def test_proxy_stream_preserves_checked_ip_but_verifies_original_hostname():
    calls=[]
    class Fake:
        async def start_tls(self,context,host,timeout):calls.append(host);return self
    async def run():
        stream=SNIStream(Fake(),'8.8.8.8','www.amazon.co.jp')
        await stream.start_tls(object(),'8.8.8.8',10)
        await stream.start_tls(object(),'proxy.example.test',10)
    asyncio.run(run())
    assert calls==['www.amazon.co.jp','proxy.example.test']


def test_native_browser_http_upgrade_preserves_product_and_rejects_credentials():
    assert secure_browser_url('http://www.amazon.com.br:80/dp/B000000001?th=1')=='https://www.amazon.com.br/dp/B000000001?th=1'
    assert secure_browser_url('https://www.amazon.co.jp/dp/B000000001')=='https://www.amazon.co.jp/dp/B000000001'
    with pytest.raises(ValueError):secure_browser_url('http://user:secret@www.amazon.com.br/dp/B000000001')


def test_verified_gallery_100_pixel_side_is_retained_but_product_upload_limit_stays_128(db,monkeypatch):
    from backend.app.services.storage import store_upload
    from fastapi import UploadFile,HTTPException
    from starlette.datastructures import Headers
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    data=BytesIO();Image.new('RGB',(100,700),'blue').save(data,'PNG');content=data.getvalue()
    async def fetch(url,**kwargs):
        if kwargs.get('page'):
            return b'<input id="ASIN" value="B000000001"><script>{"colorImages":{"initial":[{"hiRes":"https://m.media-amazon.com/images/I/tall.jpg"}]}}</script>',url,'text/html'
        return content,url,'image/png'
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    with factory() as session:
        row=CloneImport(user_id=owner,platform='amazon',source_url='https://www.amazon.com/dp/B000000001');session.add(row);session.commit();ident=row.id
    async def run():
        await run_import(ident,factory,settings)
        with pytest.raises(HTTPException):await store_upload(UploadFile(filename='product.png',file=BytesIO(content),headers=Headers({'content-type':'image/png'})),settings)
    asyncio.run(run())
    with factory() as session:
        task=session.get(CloneImport,ident);assert task.status=='succeeded'
        assert json.loads(task.metadata_json)['warnings'][0]['code']=='LOW_RESOLUTION'


@pytest.mark.parametrize('response',[
    {'Status':0,'Question':[{'name':'www.amazon.co.jp.','type':1}],'Answer':[{'type':1,'data':'127.0.0.1'}]},
    {'Status':0,'Question':[{'name':'wrong.example.','type':1}],'Answer':[{'type':1,'data':'8.8.8.8'}]},
    {'Status':3,'Question':[{'name':'www.amazon.co.jp.','type':1}],'Answer':[]},
])
def test_encrypted_dns_rejects_private_mismatched_and_missing_answers(response,monkeypatch):
    client=httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,json=response)))
    monkeypatch.setattr('backend.app.services.parser_network.httpx.AsyncClient',lambda **kwargs:client)
    async def run():
        token=active_network.set(NetworkProfile(proxy='http://127.0.0.1:9999'))
        try:
            with pytest.raises(ValueError,match='公网'):await proxy_public_ip('www.amazon.co.jp')
        finally:active_network.reset(token)
    asyncio.run(run())


def test_503_ordinary_confirmation_is_handled_without_treating_captcha_as_success(monkeypatch):
    async def ip(*args):return '8.8.8.8'
    monkeypatch.setattr('backend.app.services.amazon_browser.public_ip',ip)
    async def run():
        ordinary='<form action="/errors_page/validateCaptcha" method="get"><input type="hidden"><button>Continuar comprando</button></form>'
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(503,text=ordinary))) as client:
            status,_,headers=await browser_response(client,'https://www.amazon.com.br/dp/B000000001',{})
            assert status==200 and headers['x-listingo-upstream-status']=='503'
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(503,text=ordinary+'<input id="captchacharacters">'))) as client:
            with pytest.raises(httpx.HTTPStatusError):await browser_response(client,'https://www.amazon.com.br/dp/B000000001',{})
    asyncio.run(run())


def test_native_relay_rejects_foreign_and_private_targets_before_connection(monkeypatch):
    looked=[]
    async def reject(host,port):
        from backend.app.services.clone_links import LinkError
        looked.append(host);raise LinkError('链接地址不可访问','INVALID_URL')
    monkeypatch.setattr('backend.app.services.amazon_native_browser.public_ip',reject)
    async def run():
        token=active_network.set(None)
        try:
            async with BrowserRelay('https://www.amazon.com/dp/B000000001') as relay:
                for host in ['www.amazon.de','127.0.0.1','www.amazon.com']:
                    reader,writer=await asyncio.open_connection('127.0.0.1',relay.server.sockets[0].getsockname()[1])
                    writer.write(f'CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n'.encode());await writer.drain()
                    reply=await reader.read();assert b'502 Bad Gateway' in reply
                    writer.close();await writer.wait_closed()
                assert relay.error.code=='INVALID_URL'
        finally:active_network.reset(token)
    asyncio.run(run())
    assert looked==['www.amazon.com']
