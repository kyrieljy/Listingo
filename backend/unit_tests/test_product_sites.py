import asyncio
import json
from io import BytesIO
import pytest
from PIL import Image
from backend.app.services.parser_sites import SITES,site_for,product_id,allowed_page_redirect
from backend.app.services.product_parser import extract_product,access_state
from backend.app.services.clone_links import platform_for_url,LinkError
from backend.app.models import CloneImport
from backend.app.services.clone_jobs import run_import
from backend.app.services.parser_metrics import parser_metrics
from backend.unit_tests.test_clone import db
from backend.unit_tests.test_parser_admin import admin_client

URLS={
 'temu_us':'https://www.temu.com/us/item-g-123456789012345.html',
 'taobao_cn':'https://item.taobao.com/item.htm?id=123456789012345',
 'tmall_cn':'https://detail.tmall.com/item.htm?id=123456789012345',
 'pinduoduo_cn':'https://mobile.yangkeduo.com/goods.html?goods_id=123456789012345',
 '1688_cn':'https://detail.1688.com/offer/123456789012345.html'}

def source(platform,ident='123456789012345'):
    image='https://img.'+{'temu':'kwcdn.com','taobao':'alicdn.com','tmall':'alicdn.com','pinduoduo':'pddpic.com','1688':'alicdn.com'}[platform]+'/main.jpg'
    if platform=='temu':state={'goods':{'goods_id':ident,'goods_name':'Product','goods_gallery':[image]}}
    elif platform in {'taobao','tmall'}:state={'data':{'item':{'itemId':ident,'title':'Product','images':[image]}}}
    elif platform=='pinduoduo':state={'goods':{'goods_id':ident,'goods_name':'Product','goods_gallery':[image]}}
    else:state={'data':{'offerId':ident,'subject':'Product','imageList':[image]}}
    state['recommendations']={'goods':{'goods_id':ident,'goods_gallery':['https://img.pddpic.com/noise.jpg']}}
    return '<script>window.rawData='+json.dumps(state)+'</script>'

@pytest.mark.parametrize('site,url',URLS.items())
def test_candidate_adapter_identity_and_noise_boundary(site,url):
    platform=platform_for_url(url)
    assert site_for(url)==site and product_id(url)=='123456789012345'
    result=extract_product(source(platform),url)
    assert result.gallery_recognized and len(result.images)==1
    assert not extract_product(source(platform,'999'),url).images
    with pytest.raises(LinkError):platform_for_url(url.replace('.com','.com.evil.test'))


def test_region_and_platform_boundaries():
    assert product_id('https://detail.m.1688.com/page/index.htm?offerId=570956851772')=='570956851772'
    assert product_id('https://m.1688.com/other?offerId=570956851772') is None
    assert product_id(URLS['taobao_cn']+'&id=12') is None
    assert site_for('https://www.temu.com/goods.html?goods_id=1')=='temu_unknown'
    for country in ['us','uk','de','jp','br']:
        assert site_for(f'https://www.temu.com/{country}/item-g-123.html')=='temu_'+country
    assert not allowed_page_redirect(URLS['temu_us'],URLS['temu_us'].replace('/us/','/br/'))
    assert not allowed_page_redirect(URLS['pinduoduo_cn'],URLS['temu_us'])
    assert allowed_page_redirect(URLS['taobao_cn'],URLS['tmall_cn'])


@pytest.mark.parametrize('site', ['taobao_cn','tmall_cn','1688_cn'])
def test_chinese_desktop_bootstrap_gallery_and_explicit_variant(site):
    url = URLS[site]
    ident = product_id(url)
    images = ['//img.alicdn.com/front.jpg', '//img.alicdn.com/back.jpg']
    if site == '1688_cn':
        name = 'context'
        state = {'result': {'data': {
            'Root': {'fields': {'dataJson': {'tempModel': {'offerId': ident}}}},
            'gallery': {'fields': {'offerImgList': images}},
            'description': {'fields': {'offerImgList': ['//img.alicdn.com/detail.jpg']}},
        }}}
    else:
        name = '__ICE_APP_CONTEXT__'
        item = {'itemId': ident, 'images': images}
        state = {'loaderData': {'home': {'data': {'res': {'item': item}}}}}
    source = '<script>window.' + name + '=' + json.dumps(state) + ';</script>'
    result = extract_product(source, url)
    assert [image['url'] for image in result.images] == ['https:' + image for image in images]
    assert not extract_product(source, url.replace(ident, '999')).images
    separator = '&' if '?' in url else '?'
    with pytest.raises(LinkError) as failure:
        extract_product(source, url, requested_url=url + separator + 'skuId=123')
    assert failure.value.code == 'VARIANT_UNCONFIRMED'

@pytest.mark.parametrize('body,state',[
 ('<title>安全验证</title>','verification'),('<input type="password">','login'),
 ('<title>商品</title><script>var label="登录"</script>','open')])
def test_access_state_is_structural(body,state):assert access_state(body)==state

def mock_supplier(factory,settings,monkeypatch,url,final=None):
    from backend.app.security import ApiKeyCipher
    from backend.app.models import OneBoundAccount
    from backend.app.services.everyinfra import CDNS
    platform=platform_for_url(url)
    with factory() as session:
        session.add(OneBoundAccount(id=3,credentials=ApiKeyCipher(settings.secret_key_path).encrypt('test-key'),daily_budget_mills=250000))
        session.commit()
    domain=CDNS.get(platform,('alicdn.com',))[0]
    async def reply(key,path,payload=None, **headers):
        return 200,dict(results=dict(id=product_id(url),url=final or url,images=[f'https://img.{domain}/main.png']),billing=dict(charged=True,charged_usd=.002))
    monkeypatch.setattr('backend.app.services.everyinfra.api',reply)


@pytest.mark.parametrize('site,url',[(site,url) for site,url in URLS.items() if site!='pinduoduo_cn'])
def test_real_import_pipeline_with_mock_transport(db,monkeypatch,site,url):
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    mock_supplier(factory,settings,monkeypatch,url)
    platform=platform_for_url(url);data=BytesIO();Image.new('RGB',(512,512),'red').save(data,'PNG')
    async def fetch(target,**kwargs):return (source(platform).encode(),target,'text/html') if kwargs.get('page') else (data.getvalue(),target,'image/png')
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    with factory() as session:
        task=CloneImport(user_id=owner,source_url=url,platform=platform,origin='admin',entry='diagnostic');session.add(task);session.commit();ident=task.id
    asyncio.run(run_import(ident,factory,settings))
    with factory() as session:
        task=session.get(CloneImport,ident)
        assert task.status=='succeeded',task.error
        assert task.product_id=='123456789012345' and task.asin is None and task.site==site
        assert len(json.loads(task.asset_ids_json))==1
        assert parser_metrics(session,site=site)['counts']['closed']==0
        assert parser_metrics(session,site=site,include_tests=True)['counts']['closed']==1


def test_candidate_opening_gate_and_diagnostic(admin_client,monkeypatch):
    client,_=admin_client
    sites=client.get('/api/v1/admin/link-parsers/sites').json()
    assert len(sites)==len(SITES)
    assert client.put('/api/v1/admin/link-parsers/sites/pinduoduo_cn',json={'enabled':True,'adapter_version':'everyinfra-pinduoduo-cn-v1'}).status_code==409
    assert client.put('/api/v1/admin/link-parsers/sites/pinduoduo_cn',json={'enabled':False,'adapter_version':'everyinfra-pinduoduo-cn-v1'}).status_code==200
    async def fetch(url,**kwargs):raise LinkError('login','LOGIN_REQUIRED')
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    response=client.post('/api/v1/admin/link-parsers/diagnose',json={'link':URLS['pinduoduo_cn']})
    assert response.status_code==201,response.text
    row=client.get('/api/v1/admin/link-parsers/records/'+response.json()['id']).json()
    assert row['error_code']=='NOT_PRODUCT' and row['metadata']['site']=='pinduoduo_cn'


def test_observed_temu_challenge_is_not_rendered_as_product():
    assert access_state("<script>var url='https://static.kwcdn.com/upload-static/assets/chl/js/test.js';var mode='challenge';</script>")=='access_check_unknown'


def test_paused_walmart_overrides_saved_enabled_config_and_supported_hint(admin_client):
    from backend.app.models import ParserSiteConfig
    from backend.app.api.clone import supported_sites
    from backend.app.services.parser_runtime import config_for, validate_site
    client, app = admin_client
    site = SITES['walmart_us']
    with app.state.session_factory() as session:
        config = ParserSiteConfig(site=site.key, enabled=True, adapter_version=site.version,
                                  concurrency=2, timeout_seconds=45)
        session.add(config)
        session.commit()
        effective = config_for(session, site.key)
        assert not effective.enabled
        assert effective.concurrency == 2 and effective.timeout_seconds == 45
        assert config.enabled  # Effective pause must not mutate saved settings/history.
        assert 'walmart' not in supported_sites(None, None, session)
        with pytest.raises(LinkError) as error:
            validate_site(session, 'https://www.walmart.com/ip/1752657021', 'walmart')
        assert error.value.code == 'SITE_DISABLED'
    rows = client.get('/api/v1/admin/link-parsers/sites').json()
    assert not next(row for row in rows if row['site'] == site.key)['enabled']
    assert client.put('/api/v1/admin/link-parsers/sites/' + site.key,
                      json={'enabled': True, 'adapter_version': site.version}).status_code == 409


def test_unknown_gallery_does_not_collect_recommendation_or_og_image():
    url=URLS['taobao_cn']
    result=extract_product('<meta property="og:image" content="https://img.alicdn.com/noise.jpg"><script>'+json.dumps({'recommendation':{'data':{'item':{'itemId':'123456789012345','images':['https://img.alicdn.com/noise.jpg']}}}})+'</script>',url)
    assert not result.images and not result.gallery_recognized


def test_verified_and_authorized_trial_candidates_can_be_enabled(admin_client, monkeypatch):
    client,_=admin_client
    from backend.app.api import parser_admin
    monkeypatch.setattr(parser_admin, 'verification_for', lambda site: {
        'network': 'passed' if site in {'ebay_us', 'pinduoduo_cn'} else 'pending',
    })
    expected = {
        'ebay_us', 'ebay_uk', 'ebay_de', 'temu_us', 'temu_uk', 'temu_de', 'temu_jp', 'temu_br',
        'taobao_cn', 'tmall_cn', '1688_cn', 'jd_cn', 'aliexpress_global', 'xianyu_cn',
        'etsy_us', 'olx_br',
        'shopee_id', 'shopee_tw', 'shopee_vn', 'shopee_sg', 'shopee_my',
        'shopee_ph', 'shopee_th', 'shopee_br', 'shopee_mx',
    }
    for site in SITES.values():
        if site.platform=='amazon':continue
        response=client.put('/api/v1/admin/link-parsers/sites/'+site.key,json={'enabled':True,'adapter_version':site.version})
        assert response.status_code==(200 if site.key in expected else 409)


def test_observed_china_access_pages_stop_before_rendering():
    assert access_state('<script>window._config_={"action":"captcha","url":"https://detail.1688.com/offer/1.html/_____tmd_____/punish"}</script>')=='verification'
    assert access_state('<script>var host="https://login.taobao.com/member/login.jhtml";var path="login_jump";</script>')=='login'
    assert access_state('<script>window.rawData={"store":{"initDataObj":{"needLogin":true}}};</script>')=='login'


def test_identity_migration_backfills_and_preserves_asin():
    import importlib.util
    from pathlib import Path
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    spec=importlib.util.spec_from_file_location('identity_migration',Path('backend/migrations/versions/708192a3b4c5_product_identity.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    engine=sa.create_engine('sqlite://')
    with engine.begin() as connection:
        connection.exec_driver_sql('CREATE TABLE clone_import (id VARCHAR(36) PRIMARY KEY,source_url TEXT,platform VARCHAR(30),asin VARCHAR(10))')
        connection.execute(sa.text('INSERT INTO clone_import VALUES (:id,:url,:platform,:asin)'),dict(id='a',url='https://www.amazon.de/dp/B000000001',platform='amazon',asin='B000000001'))
        module.op=Operations(MigrationContext.configure(connection));module.upgrade()
        row=connection.execute(sa.text('SELECT site,product_id,asin FROM clone_import')).one()
        assert tuple(row)==('amazon_de','B000000001','B000000001')
        module.downgrade()
        assert 'product_id' not in {c['name'] for c in sa.inspect(connection).get_columns('clone_import')}
    engine.dispose()


def test_taobao_tmall_mapping_retains_source_and_final_site_metrics(db,monkeypatch):
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    mock_supplier(factory,settings,monkeypatch,URLS['taobao_cn'],URLS['tmall_cn'])
    data=BytesIO();Image.new('RGB',(512,512),'red').save(data,'PNG')
    async def fetch(url,**kwargs):return (source('tmall').encode(),URLS['tmall_cn'],'text/html') if kwargs.get('page') else (data.getvalue(),url,'image/png')
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    with factory() as session:
        task=CloneImport(user_id=owner,source_url=URLS['taobao_cn'],platform='taobao',origin='admin',entry='diagnostic');session.add(task);session.commit();ident=task.id
    asyncio.run(run_import(ident,factory,settings))
    with factory() as session:
        task=session.get(CloneImport,ident)
        assert task.status=='succeeded',task.error
        assert task.source_url==URLS['taobao_cn'] and task.site=='taobao_cn' and task.platform=='taobao'
        assert json.loads(task.metadata_json)['identity_resolution']['type']=='same_id_storefront_mapping'
        assert task.adapter_version=='everyinfra-taobao-cn-v1'
        assert parser_metrics(session,site='tmall_cn',include_tests=True)['counts']['closed']==0
        assert parser_metrics(session,site='taobao_cn',include_tests=True)['counts']['closed']==1


def test_acceptance_never_passes_empty_or_cached_evidence():
    from scripts.product_acceptance import aggregate
    manifest=dict(site='temu_us',cases=[],independent=False,audit_zero_overlap=False)
    assert aggregate(manifest,[])['status']=='未验收'
    report=dict(created_at='2026-12-01T09:00:00+00:00',implementation_sha256='wrong',cache_enabled=True,cases=[])
    result=aggregate(manifest,[report,report])
    assert result['status']=='未验收' and not result['automatic_opening_performed']
    assert '重复轮次报告' in result['reasons']


def test_public_dns_prefers_ipv4_but_rejects_any_private_answer(monkeypatch):
    from backend.app.services.clone_links import public_ip
    async def check():
        loop=asyncio.get_running_loop()
        async def answers(*args,**kwargs):return [(None,None,None,None,('2606:4700:4700::1111',443)),(None,None,None,None,('8.8.8.8',443))]
        monkeypatch.setattr(loop,'getaddrinfo',answers)
        assert await public_ip('public.test',443)=='8.8.8.8'
        async def mixed(*args,**kwargs):return [(None,None,None,None,('8.8.8.8',443)),(None,None,None,None,('127.0.0.1',443))]
        monkeypatch.setattr(loop,'getaddrinfo',mixed)
        with pytest.raises(LinkError):await public_ip('mixed.test',443)
    asyncio.run(check())

@pytest.mark.parametrize(("url", "action", "id_field", "product", "album", "cdn"), [
    ("https://www.etsy.com/listing/1691101525/example", "profile", "listing_id", "1691101525", "images", "i.etsystatic.com"),
    ("https://www.walmart.com/ip/1752657021", "profile", "item_id", "1752657021", "images", "i5.walmartimages.com"),
    ("https://shopee.sg/product/285901479/15134762530", "product_specs", "item_id", "15134762530", "image_urls", "down-sg.img.susercontent.com"),
    ("https://sp.olx.com.br/category/product-123456789", "product_detail", "id", "123456789", "images", "img.olx.com.br"),
    ("https://item.jd.com/100012043978.html", "product_detail", "item_id", "100012043978", "image_urls", "img10.360buyimg.com"),
])
def test_catalog_gallery_actions_use_only_the_current_product_album(url, action, id_field, product, album, cdn):
    from backend.app.services.everyinfra import gallery
    from backend.app.services.everyinfra_catalog import DETAILS
    from backend.app.services.clone_links import platform_for_url

    detail = DETAILS[platform_for_url(url)]
    assert detail.action == action and detail.gallery_field == album
    images = [f"https://{cdn}/album/first.jpg", f"https://{cdn}/album/second.jpg"]
    item = {id_field: product, "url": url, album: images, "description_images": [f"https://{cdn}/detail.jpg"],
            "image_url": f"https://{cdn}/thumbnail.jpg"}
    assert [image["url"] for image in gallery({"results": item}, url).images] == images
    item.pop(album)
    if platform_for_url(url) == "walmart":
        partial = gallery({"results": item}, url)
        assert partial.reasons == ["MAIN_IMAGE_ONLY"]
        assert [image["url"] for image in partial.images] == [item["image_url"]]
        return
    with pytest.raises(LinkError, match="主副图"):
        gallery({"results": item}, url)


def test_shopee_validates_storefront_and_shop_for_the_same_item_id():
    from backend.app.services.everyinfra import gallery
    from backend.app.services.parser_sites import product_id, site_for

    url = "https://shopee.com.br/i.123.456"
    assert product_id(url) == "456" and site_for(url) == "shopee_br"
    assert product_id("https://shopee.com.br/product/123/456.789") is None
    item = {"item_id": "456", "shop_id": "123", "image_urls": ["https://down-br.img.susercontent.com/img.jpg"]}
    for final in ("https://shopee.sg/product/123/456", "https://shopee.com.br/product/124/456"):
        with pytest.raises(LinkError, match="商城或店铺"):
            gallery({"results": {**item, "url": final}}, url)


def test_ebay_listing_is_identified_by_item_number():
    from backend.app.services.everyinfra import gallery
    url = "https://www.ebay.co.uk/itm/133576802017"
    item = {"item_id": "133576802017", "product_id": "1024", "url": url,
            "images": ["https://i.ebayimg.com/images/item.jpg"]}
    assert gallery({"results": item}, url).page_asin == "133576802017"
