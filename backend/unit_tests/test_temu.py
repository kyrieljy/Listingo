import asyncio
import json
from unittest.mock import patch
import httpx
import pytest
from backend.app.services.temu_access import classify
from backend.app.services.clone_links import LinkError

@pytest.mark.parametrize('source,state',[
 ('<script>var challenge="label";</script>','open'),
 ('<script src="https://static.kwcdn.com/upload-static/assets/chl/js/test.js"></script>','access_check_unknown'),
 ('<iframe src="https://www.temu.com/captcha/frame"></iframe>','verification'),
 ('<input name="captcha_answer">','verification'),
 ('<input type="hidden" name="captcha_label">','open'),
 ('<input type="password">','login'),
 ('<title>Product</title><script>var login="label"</script>','open'),
])
def test_classification_needs_structural_evidence(source,state):assert classify(source).state==state


def test_observed_product_data_429_is_not_a_gallery_or_captcha():
    url='https://www.temu.com/us/item-g-123456789012345.html'
    source='<script>window.rawData='+json.dumps({'store':{'goodsId':'123456789012345','goods':{},'error':{'message':'Request failed with status code 429'}}})+'</script>'
    result=classify(source,url)
    assert result.state=='rate_limited' and result.reason=='temu_product_data_http_429'
    assert classify(source,url.replace('123456789012345','999')).state=='open'


def test_only_reviewed_access_script_revision_is_automatic():
    from backend.app.services.temu_access import CHECK_SCRIPT_SHA256,reviewed_check_url
    path=next(iter(CHECK_SCRIPT_SHA256))
    assert classify('<script src="https://static.kwcdn.com'+path+'"></script>').state=='automatic_check'
    assert classify('<script src="https://static.kwcdn.com'+path.replace('.js','-new.js')+'"></script>').state=='access_check_unknown'
    assert reviewed_check_url('<script src="https://static.kwcdn.com.evil.test'+path+'"></script>') is None


def test_observed_dynamic_image_verification_stops_without_title_change():
    source='<title>Product - Temu</title><h2>Security Verification</h2><p>Please click on the requested object</p><p>Please complete the verification to continue.</p><button>Submit</button><button>Refresh</button>'
    assert classify(source).state=='verification'
    assert classify(source).reason=='interactive_image_selection'
    assert classify(source.replace('<button>','<div role="button">').replace('</button>','</div>')).reason=='interactive_image_selection'
    assert classify('<title>Product</title><script>'+json.dumps(source)+'</script>').state=='open'


from backend.unit_tests.test_clone import db

def test_missing_supplier_credentials_never_fall_back_to_temu_website(db,monkeypatch):
    from backend.app.models import CloneImport
    from backend.app.services.clone_jobs import run_import
    factory,settings,owner=db;settings.parser_page_interval_seconds=0
    body=b'<title>Product - Temu</title><h2>Security Verification</h2><p>Please click on an object</p><p>Complete the verification to continue.</p><button>Submit</button>'
    calls=[]
    async def fetch(url,**kwargs):calls.append(url);return body,url,'text/html'
    async def forbidden(*args,**kwargs):raise AssertionError('human verification must not launch another browser')
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    monkeypatch.setattr('backend.app.services.clone_jobs.rendered_html',forbidden)
    with factory() as session:
        tasks=[CloneImport(user_id=owner,source_url=f'https://www.temu.com/us/item-g-{i}.html',platform='temu',origin='probe') for i in [123,456]]
        session.add_all(tasks);session.commit();ids=[t.id for t in tasks]
    async def run():
        for ident in ids:await run_import(ident,factory,settings)
    asyncio.run(run())
    with factory() as session:
        first,second=[session.get(CloneImport,i) for i in ids]
        assert first.error_code==second.error_code=='EVERYINFRA_NOT_CONFIGURED'
        assert first.asset_ids_json=='[]' and second.asset_ids_json=='[]'
    assert not calls


def test_market_uses_product_region_not_english_or_dr_us():
    from backend.app.services.temu_region import market_evidence,validate_market
    url='https://www.temu.com/us/item-g-123.html'
    state={'store':{'goodsId':'123','dr':'us','localInfo':{'language':'en','currency':'SGD'},'webLayoutData':{'headerData':{'region':{'regionInfo':{'regionId':179,'regionShortName':'SG','regionName':'Singapore'}}}}}}
    source='<script>window.rawData='+json.dumps(state)+'</script>'
    evidence=market_evidence(source,url)
    assert evidence['site'] is None and evidence['country_code']=='SG'
    with pytest.raises(LinkError) as error:validate_market(source,url,'temu_us')
    assert error.value.code=='SITE_MISMATCH'
    assert market_evidence(source,url.replace('123','999')) is None
