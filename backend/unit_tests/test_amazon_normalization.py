import asyncio
from io import BytesIO
import json
from pathlib import Path

from PIL import Image
import pytest
from sqlalchemy import select

from backend.app.api.clone import import_payload
from backend.app.models import CloneImport, GenerationJob, BeanGrant, BeanLedger, QuotaLedger
from backend.app.services.amazon_parser import extract_amazon
from backend.app.services.clone_jobs import run_import
from backend.app.services.clone_links import LinkError
from backend.app.services.parser_metrics import parser_metrics
from backend.unit_tests.test_clone import db

OLD='B00PIZ8FOA'
CURRENT='B072MPKF5X'
URL='https://www.amazon.com/dp/'+OLD
FIXTURE=Path(__file__).parent/'fixtures/amazon-asin-alias.html'


def page(canonical=CURRENT,form=CURRENT,gallery=True):
    link=f'<link rel="canonical" href="https://www.amazon.com/dp/{canonical}">' if canonical else ''
    state='''<script>{"colorImages":{"initial":[{"asin":"B072MPKF5X","hiRes":"https://m.media-amazon.com/images/I/current.jpg"},{"asin":"B000000002","hiRes":"https://m.media-amazon.com/images/I/WRONG.jpg"}]}}</script>''' if gallery else ''
    return f'<html><head>{link}</head><body><input id="ASIN" value="{form}">{state}<div id="aplus"><img src="https://m.media-amazon.com/images/I/APLUS.jpg"></div><div class="recommendations"><img src="https://m.media-amazon.com/images/I/RECOMMEND.jpg"></div></body></html>'


def test_saved_real_alias_page_normalizes_and_extracts_two_images():
    result=extract_amazon(FIXTURE.read_text(encoding='utf-8'),URL)
    assert result.requested_asin==OLD and result.page_asin==CURRENT
    assert result.gallery_recognized and not result.reasons and len(result.images)==2
    assert [i['identity'] for i in result.images]==['/images/I/71Lj+LJGm6L.jpg','/images/I/21sx09haiPL.jpg']
    assert all(image['asin']==CURRENT and image['region']=='gallery' for image in result.images)
    assert result.warnings[0]['code']=='ASIN_NORMALIZED'
    assert result.resolved_url.endswith('/dp/'+CURRENT)


def test_browser_feature_detection_classes_do_not_exclude_entire_document():
    source=FIXTURE.read_text(encoding='utf-8').replace('<html>','<html class="a-js a-audio a-video a-canvas">').replace('<body>','<body class="a-video">')
    result=extract_amazon(source,URL)
    assert len(result.images)==2 and not result.reasons


def test_mapping_uses_only_current_product_gallery():
    result=extract_amazon(page(),URL)
    assert [i['identity'] for i in result.images]==['/images/I/current.jpg']
    assert result.warnings and result.identity_resolution['basis']==['canonical_asin','product_form_asin','current_product_gallery']


@pytest.mark.parametrize('source',[
    page(canonical=None),page(canonical='B000000002'),page(gallery=False),
    page().replace('www.amazon.com/dp/','www.amazon.de/dp/'),
    page().replace('www.amazon.com/dp/','amazon.com.evil.test/dp/'),
    page().replace('https://www.amazon.com/dp/','javascript://www.amazon.com/dp/'),
    page().replace('https://www.amazon.com/dp/','https://user@www.amazon.com/dp/'),
    page().replace('</head>','<link rel="canonical" href="https://www.amazon.com/dp/B000000002"></head>'),
    page().replace('</body>','<input id="ASIN" value="B000000002"></body>'),
    page().replace('"asin":"B072MPKF5X"','"asin":"B000000002"'),
])
def test_ambiguous_or_untrusted_mapping_stays_blocked(source):
    result=extract_amazon(source,URL)
    assert not result.images and not result.warnings and result.reasons==['ASIN_MISMATCH']


def test_unchanged_identity_needs_no_mapping_warning():
    result=extract_amazon(page(canonical=None),f'https://www.amazon.com/dp/{CURRENT}')
    assert len(result.images)==1 and not result.warnings and not result.reasons


@pytest.mark.parametrize('mode',['static','redirect','browser'])
def test_import_persists_mapping_and_returns_warning_without_generation(db,monkeypatch,mode):
    factory,settings,owner=db
    source=FIXTURE.read_bytes()
    rendered=[]
    async def fetch(url,**kwargs):
        if kwargs.get('page'):
            final='https://www.amazon.com/dp/'+CURRENT if mode=='redirect' else url
            body=b'<html><input id="ASIN" value="B00PIZ8FOA"></html>' if mode=='browser' else source
            return body,final,'text/html'
        data=BytesIO();Image.new('RGB',(512,512) if '71Lj' in url else (350,235),'red' if '71Lj' in url else 'blue').save(data,'PNG')
        return data.getvalue(),url,'image/png'
    async def render(url):rendered.append(url);return source.decode('utf-8')
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    monkeypatch.setattr('backend.app.services.clone_jobs.rendered_html',render)
    with factory() as session:
        task=CloneImport(user_id=owner,source_url=URL,platform='amazon')
        session.add(task);session.commit();ident=task.id
    asyncio.run(run_import(ident,factory,settings))
    with factory() as session:
        task=session.get(CloneImport,ident);payload=import_payload(task,session)
        assert task.status=='succeeded' and not task.error_code
        assert payload['source_url']==URL and payload['resolved_url'].endswith('/dp/'+CURRENT)
        assert payload['warnings'][0]['code']=='ASIN_NORMALIZED' and len(payload['assets'])==2
        low_warning=next(w for w in payload['warnings'] if w['code']=='LOW_RESOLUTION')
        assert low_warning['asset_ids']==[payload['assets'][1]['id']]
        assert json.loads(task.metadata_json)['identity_resolution']['page_asin']==CURRENT
        assert not session.scalar(select(GenerationJob))
        assert parser_metrics(session)['counts']['available']==1
        assert 'ASIN_MISMATCH' not in parser_metrics(session)['failures']
    assert bool(rendered)==(mode=='browser')


def test_old_import_payload_has_compatible_defaults(db):
    factory,_,owner=db
    with factory() as session:
        task=CloneImport(user_id=owner,source_url=URL,platform='amazon')
        session.add(task);session.flush();payload=import_payload(task,session)
        assert payload['warnings']==[] and payload['resolved_url'] is None


@pytest.mark.parametrize('status',[404,410])
def test_unavailable_import_does_not_generate_or_charge(db,monkeypatch,status):
    factory,settings,owner=db
    message='该商品链接暂不可用，请检查链接，或在浏览器打开商品后复制最新地址。'
    async def fetch(*args,**kwargs):raise LinkError(message,'NOT_FOUND')
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    with factory() as session:
        before={g.id:g.remaining_beans for g in session.scalars(select(BeanGrant)).all()}
        ledger_count=len(session.scalars(select(BeanLedger)).all())
        quota_count=len(session.scalars(select(QuotaLedger)).all())
        task=CloneImport(user_id=owner,source_url=URL,platform='amazon')
        session.add(task);session.commit();ident=task.id
    asyncio.run(run_import(ident,factory,settings))
    with factory() as session:
        payload=import_payload(session.get(CloneImport,ident),session)
        assert payload['status']=='failed' and payload['error_code']=='NOT_FOUND'
        assert payload['error']==message and payload['assets']==[]
        assert not session.scalar(select(GenerationJob))
        assert before=={g.id:g.remaining_beans for g in session.scalars(select(BeanGrant)).all()}
        assert len(session.scalars(select(BeanLedger)).all())==ledger_count
        assert len(session.scalars(select(QuotaLedger)).all())==quota_count


@pytest.mark.parametrize('size,retained',[((350,235),True),((300,200),True),((350,90),False),((150,150),False),((240,240),False)])
def test_low_resolution_originals_keep_warning_but_tiny_images_stay_filtered(db,monkeypatch,size,retained):
    factory,settings,owner=db
    async def fetch(url,**kwargs):
        if kwargs.get('page'):return FIXTURE.read_bytes(),url,'text/html'
        data=BytesIO();Image.new('RGB',(512,512) if '71Lj' in url else size,'red' if '71Lj' in url else 'blue').save(data,'PNG')
        return data.getvalue(),url,'image/png'
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    with factory() as session:
        task=CloneImport(user_id=owner,source_url=URL,platform='amazon');session.add(task);session.commit();ident=task.id
    asyncio.run(run_import(ident,factory,settings))
    with factory() as session:
        payload=import_payload(session.get(CloneImport,ident),session)
        assert len(payload['assets'])==(2 if retained else 1)
        assert any(w['code']=='LOW_RESOLUTION' for w in payload['warnings'])==retained
