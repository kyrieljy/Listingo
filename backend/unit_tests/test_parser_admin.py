import json
from io import BytesIO
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from backend.app.api.parser_admin import router
from backend.app.database import get_session
from sqlalchemy import delete
from backend.app.models import ParserSiteConfig, User
from backend.app.services.auth import require_admin
from backend.unit_tests.test_clone import db


@pytest.fixture
def admin_client(db,monkeypatch):
    factory,settings,owner=db
    app=FastAPI();app.include_router(router)
    app.state.session_factory=factory;app.state.settings=settings
    def session_dep():
        with factory() as session:yield session
    def admin():
        with factory() as session:return session.get(User,owner)
    app.dependency_overrides[get_session]=session_dep;app.dependency_overrides[require_admin]=admin
    data=BytesIO();Image.new('RGB',(512,512),'red').save(data,'PNG')
    async def fetch(url,**kwargs):
        if kwargs.get('page'):
            return b'''<input id="ASIN" value="B000000001"><script>var x={'colorImages':{'initial':[{'bad':1}]}};</script>'''.replace(b"[{'bad':1}]",b'[{"hiRes":"https://m.media-amazon.com/images/I/A._AC_SL1500_.jpg"}]'),url,'text/html'
        return data.getvalue(),url,'image/png'
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    with TestClient(app) as client:yield client,app


def test_site_controls_diagnostics_and_same_id_retry(admin_client):
    client,_=admin_client
    sites=client.get('/api/v1/admin/link-parsers/sites').json()
    assert sites[0]['site']=='amazon_us' and sites[0]['acceptance']=='未验收'
    assert {s['site'] for s in sites if s['enabled']}=={'amazon_us','amazon_uk','amazon_de','amazon_jp','amazon_br'}
    assert all(not s['enabled'] for s in sites if s['site'] not in {'amazon_us','amazon_uk','amazon_de','amazon_jp','amazon_br'})
    assert client.put('/api/v1/admin/link-parsers/sites/amazon_us',json={'enabled':True,'adapter_version':'eval-code','concurrency':1}).status_code==422
    response=client.post('/api/v1/admin/link-parsers/diagnose',json={'link':'https://www.amazon.com/dp/B000000001'})
    assert response.status_code==201,response.text
    ident=response.json()['id']
    detail=client.get(f'/api/v1/admin/link-parsers/records/{ident}').json()
    assert detail['status']=='succeeded' and len(detail['assets'])==1 and detail['origin']=='admin'
    assert client.post(f'/api/v1/admin/link-parsers/records/{ident}/retry').json()['id']==ident
    detail=client.get(f'/api/v1/admin/link-parsers/records/{ident}').json()
    assert [a['number'] for a in detail['attempts']]==[1,2]
    assert detail['attempts'][0]['result']['images'][0]['region']=='gallery'
    assert client.get('/api/v1/admin/link-parsers/metrics').json()['counts']['closed']==0
    assert client.get('/api/v1/admin/link-parsers/metrics?include_tests=true').json()['counts']['closed']==1
    assert client.put('/api/v1/admin/link-parsers/sites/amazon_us',json={'enabled':False,'concurrency':1}).status_code==200
    assert client.post(f'/api/v1/admin/link-parsers/records/{ident}/retry').status_code==409


def test_everyinfra_encrypted_config_and_gallery_trial(admin_client,monkeypatch):
    from backend.app.security import ApiKeyCipher
    from backend.app.models import OneBoundAccount
    client,app = admin_client
    app.state.cipher = ApiKeyCipher(app.state.settings.secret_key_path)
    path = '/api/v1/admin/link-parsers/everyinfra'
    link = {'link':'https://detail.tmall.com/item.htm?id=123'}
    assert client.post(path+'/diagnose',json=link).status_code == 409
    assert client.put(path,json={'key':'trial-key-for-local-test'}).json() == {'configured':True}
    with app.state.session_factory() as session:
        assert 'trial-key-for-local-test' not in session.get(OneBoundAccount,3).credentials
    async def reply(key,path,payload, **headers):
        assert payload['platform']=='taobao' and key=='trial-key-for-local-test'
        return 200,dict(results=dict(id=123,images=['//img.alicdn.com/a.png']),billing=dict(charged=True,charged_usd=.0045))
    monkeypatch.setattr('backend.app.services.everyinfra.api',reply)
    response=client.post(path+'/diagnose',json=link)
    assert response.status_code==201,response.text
    record=client.get('/api/v1/admin/link-parsers/records/'+response.json()['id']).json()
    assert record['status']=='succeeded' and len(record['assets'])==1,record
    assert record['calls'][0]['confirmed_amount']==4500


def test_admin_endpoints_require_admin(admin_client):
    client,app=admin_client
    def deny():raise HTTPException(403,'需要管理员权限')
    app.dependency_overrides[require_admin]=deny
    assert client.get('/api/v1/admin/link-parsers/sites').status_code==403
    assert client.post('/api/v1/admin/link-parsers/diagnose',json={'link':'https://www.amazon.com/dp/B000000001'}).status_code==403


def test_production_sites_start_closed_and_require_release_evidence(admin_client):
    client, app = admin_client
    app.state.settings.production = True
    with app.state.session_factory.begin() as session:
        session.execute(delete(ParserSiteConfig))

    prefix = '/api/v1/admin/link-parsers/sites'
    assert not any(site['enabled'] for site in client.get(prefix).json())
    payload = {'enabled': True, 'adapter_version': 'amazon-us-v1'}
    assert client.put(f'{prefix}/amazon_us', json=payload).status_code == 409
    assert client.put(f'{prefix}/amazon_us', json={**payload, 'enabled': False}).status_code == 200


def test_quality_report_does_not_accept_insufficient_live_runs(admin_client, monkeypatch):
    from datetime import datetime, timezone
    from backend.app.api import parser_admin
    fixed = datetime(2026, 12, 3, tzinfo=timezone.utc)
    monkeypatch.setattr(parser_admin, "utcnow", lambda: fixed)
    client,_=admin_client
    report=dict(adapter_version='amazon-us-v1',sample_count=30,categories=5,golden_total=30,golden_passed=30,runs=30,successful_runs=30,dates=['2026-11-28'],precision=1,gallery_recall=1,wrong_product_images=0,p95_ms=10000,human_reviewed=True)
    response=client.post('/api/v1/admin/link-parsers/quality',json=report)
    assert response.status_code==200 and response.json()['status']=='未验收'
    report.update(runs=90,successful_runs=86,dates=['2026-11-28','2026-11-29'])
    assert client.post('/api/v1/admin/link-parsers/quality',json=report).json()['status']=='未验收'
    report.update(linux_chromium=True,all_samples_three_runs_two_dates=True)
    assert client.post('/api/v1/admin/link-parsers/quality',json=report).json()['status']=='已验收'
    report.update(wrong_product_images=1)
    assert client.post('/api/v1/admin/link-parsers/quality',json=report).json()['status']=='未验收'
    assert client.get('/api/v1/admin/link-parsers/metrics?site=amazon_us').json()['quality']['status']=='未验收'


def test_country_management_filters_and_versions_are_independent(admin_client):
    client,_=admin_client
    assert client.put('/api/v1/admin/link-parsers/sites/amazon_de',json={'enabled':True,'adapter_version':'amazon-us-v1'}).status_code==422
    assert client.put('/api/v1/admin/link-parsers/sites/amazon_de',json={'enabled':True,'adapter_version':'amazon-de-v1'}).status_code==200
    response=client.post('/api/v1/admin/link-parsers/diagnose',json={'link':'https://www.amazon.de/dp/B000000001'})
    assert response.status_code==201
    ident=response.json()['id']
    detail=client.get(f'/api/v1/admin/link-parsers/records/{ident}').json()
    assert detail['status']=='succeeded' and detail['adapter_version']=='amazon-de-v1'
    assert [r['id'] for r in client.get('/api/v1/admin/link-parsers/records?site=amazon_de').json()['items']]==[ident]
    assert client.get('/api/v1/admin/link-parsers/records?site=amazon_us').json()['items']==[]
    assert client.get('/api/v1/admin/link-parsers/metrics?site=amazon_de&include_tests=true').json()['counts']['closed']==1
    assert client.get('/api/v1/admin/link-parsers/metrics?site=amazon_us&include_tests=true').json()['counts']['closed']==0
