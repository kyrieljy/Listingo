import json
from datetime import timedelta
from types import SimpleNamespace
import pytest
from sqlalchemy import select
from backend.app.services.amazon_parser import extract_amazon, identity
from backend.app.models import CloneImport, ParserAttempt, utcnow
from backend.app.services.parser_metrics import parser_metrics
from backend.unit_tests.test_clone import db


def page(asin,variant,wrapper):
    images=[dict(hiRes=f'https://m.media-amazon.com/images/I/{asin}-{i}._AC_SL1500_.jpg',large=f'https://m.media-amazon.com/images/I/{asin}-{i}._AC_SX300_.jpg') for i in range(6)]
    images.append(dict(variant='VIDEO',hiRes='https://m.media-amazon.com/images/I/VIDEO.jpg'))
    data=json.dumps(images)
    if wrapper=='parse':data="A.$.parseJSON('"+data.replace("'","\\'")+"')"
    if wrapper=='jsonparse':data='JSON.parse('+json.dumps(data)+')'
    return f'''<title>Test product {asin}</title><input id="ASIN" value="{asin}">
    <script>var gallery={{'colorImages':{{'initial':{data},'{variant}':[{{"hiRes":"https://m.media-amazon.com/images/I/WRONGSKU.jpg"}}]}}}};</script>
    <div id="imageBlock"><img id="landingImage" src="https://m.media-amazon.com/images/I/{asin}-0._AC_SX300_.jpg"></div>
    <div class="recommendations"><img src="https://m.media-amazon.com/images/I/RECOMMEND.jpg"></div>
    <div id="aplus"><img src="https://m.media-amazon.com/images/I/APLUS.jpg"></div>
    <div id="productDescription"><img src="https://m.media-amazon.com/images/I/DETAIL.jpg"></div>
    <div class="reviews"><img src="https://m.media-amazon.com/images/I/REVIEW.jpg"></div>'''


@pytest.mark.parametrize('index',range(30))
def test_thirty_synthetic_structure_cases(index):
    # Structural regression cases, NOT thirty real manually labelled products.
    asin=f'B{index:09d}';source=page(asin,'other-sku',['plain','parse','jsonparse'][index%3])
    result=extract_amazon(source,f'https://www.amazon.com/dp/{asin}')
    assert result.page_asin==asin and result.gallery_recognized
    assert [i['identity'] for i in result.images]==[f'/images/I/{asin}-{i}.jpg' for i in range(6)]
    assert all(i['region']=='gallery' for i in result.images)
    assert not result.reasons


def test_mismatched_asin_never_returns_images():
    result=extract_amazon(page('B000000001','x','parse'),'https://www.amazon.com/dp/B000000002')
    assert not result.images and result.reasons==['ASIN_MISMATCH']


def test_fallback_scoped_dynamic_images():
    source='''<input id="ASIN" value="B000000001"><div id="imageBlock"><img id="landingImage" data-a-dynamic-image='{ "https://m.media-amazon.com/images/I/MAIN._AC_SX300_.jpg":[300,300],"https://m.media-amazon.com/images/I/MAIN._AC_SL1500_.jpg":[1500,1500] }'><div data-asin="B000000002"><img src="https://m.media-amazon.com/images/I/OTHER.jpg"></div></div><div id="aplus"><img src="https://m.media-amazon.com/images/I/DETAIL.jpg"></div>'''
    result=extract_amazon(source,'https://www.amazon.com/dp/B000000001')
    assert len(result.images)==1 and 'SL1500' in result.images[0]['url']
    assert result.reasons==['GALLERY_UNRECOGNIZED']


def test_metrics_retries_do_not_inflate_denominator(db):
    factory,_,owner=db
    now=utcnow()
    with factory() as session:
        for origin,initial,final in [('user',0,2),('user',1,1),('admin',0,3),('probe',1,1)]:
            task=CloneImport(user_id=owner,source_url='https://www.amazon.com/dp/B000000001',platform='amazon',origin=origin,status='succeeded',asset_ids_json=json.dumps(['a']*final),completed_at=now,adapter_version='amazon-us-v1')
            session.add(task);session.flush()
            for number,count in enumerate([initial,final],1):
                session.add(ParserAttempt(import_id=task.id,number=number,adapter_version='amazon-us-v1',status='succeeded' if count else 'failed',image_count=count,completed_at=now,duration_ms=100,queue_ms=300,stages_json='[]'))
        session.commit()
        data=parser_metrics(session)
        assert data['counts']['closed']==2 and data['counts']['first_available']==1
        assert data['first_usable_rate']==50 and data['final_usable_rate']==100
        assert data['duration_ms']=={'p50':100,'p95':100}
        assert data['queue_ms']=={'p50':300,'p95':300}
        assert data['end_to_end_ms']=={'p50':400,'p95':400}
        assert parser_metrics(session,include_tests=True)['counts']['closed']==4


def test_alerts_and_empty_denominator(db):
    factory,_,owner=db
    with factory() as session:
        assert parser_metrics(session)['final_usable_rate'] is None
        for i in range(20):session.add(CloneImport(user_id=owner,source_url='https://www.amazon.com/dp/B000000001',platform='amazon',origin='user',status='failed',completed_at=utcnow(),error_code='STRUCTURE_UNRECOGNIZED'))
        session.commit();result=parser_metrics(session,end=utcnow()+timedelta(seconds=1))
        assert result['final_usable_rate']==0 and len(result['alerts'])==2
