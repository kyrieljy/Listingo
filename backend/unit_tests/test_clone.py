"""Isolated tests; do not require a running PostgreSQL server or paid models."""
import asyncio
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api import clone
from backend.app.config import Settings
from backend.app.database import get_session
from backend.app.models import Base, User, Asset, CloneImport, ExecutionLog, GenerationJob, GenerationItem, GenerationVersion, ParserSiteConfig, Prompt, PromptVersion, Provider
from backend.app.seed import seed_database
from backend.app.services.auth import get_current_user
from backend.app.services.clone_links import LinkError, extract_link, platform_for_url, extract_images, fetch_public, public_ip
from backend.app.services.clone_jobs import template_resolution, clone_provider, run_import, run_clone_job
from backend.app.services.provider_routing import ProviderSnapshot


def accept_clone_import_consent(client, *, remember=False):
    version = client.get('/api/v1/clone/import-consent').json()['version']
    response = client.put('/api/v1/clone/import-consent', json={'version': version, 'remember': remember})
    assert response.status_code == 200, response.text
    return version


@pytest.fixture
def db(tmp_path):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    settings = Settings(data_dir=tmp_path, database_url='postgresql://localhost/unused', storage_backend='memory', testing=True, _env_file=None)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    settings.results_dir.mkdir(parents=True, exist_ok=True)
    with factory() as session:
        from backend.app.services.amazon_sites import AMAZON_SITES
        seed_database(session)
        # Tests exercise approved site flows explicitly.
        session.add_all(
            ParserSiteConfig(site=site.key, enabled=True, adapter_version=site.version)
            for site in AMAZON_SITES.values()
        )
        session.commit()
        user = session.scalar(select(User))
        user_id = user.id
    yield factory, settings, user_id
    engine.dispose()


def test_domain_and_share_links():
    for url, platform in [('https://www.amazon.co.uk/dp/B012345678', 'amazon'), ('https://share.temu.com/abc', 'temu'), ('https://e.tb.cn/h.x', 'taobao'), ('https://detail.1688.com/offer/123.html', '1688')]:
        assert platform_for_url(extract_link('分享 ' + url + ' 看看')) == platform
    for url in ['https://amazon.com.evil.com', 'https://eviltemu.com', 'https://example.com/?next=taobao.com']:
        with pytest.raises(LinkError, match='暂不支持'): platform_for_url(url)
    for value in ['hello', 'https://a.com https://b.com', 'https://user:pass@amazon.com', 'http://amazon.com:22']:
        with pytest.raises(ValueError): extract_link(value)


@pytest.mark.parametrize('platform,source', [
    ('amazon', '<script>var x={"colorImages":{"initial":[{"hiRes":"https://img.test/a.jpg"}]},"recommendations":{"images":["https://img.test/wrong.jpg"]}};</script>'),
    ('temu', '<script type="application/json">{"goods":{"gallery":[{"url":"https://img.test/a.jpg"}]},"reviews":{"image":"https://img.test/wrong.jpg"}}</script>'),
    ('taobao', '<script type="application/ld+json">{"@type":"Product","image":["https://img.test/a.jpg"]}</script>'),
    ('1688', '<script type="application/json">{"images":[{"original":"https://img.test/a.jpg"}]}</script>'),
])
def test_product_gallery_extraction(platform, source):
    title, images = extract_images('<title>商品 A</title>' + source, 'https://example.com')
    assert title == '商品 A'
    assert images == ['https://img.test/a.jpg']


def test_resolution_and_sizes():
    assert template_resolution('do not write size or quality') == '2K'
    assert template_resolution('分辨率：4K') == '4K'
    p = ProviderSnapshot('id', 'molink-image-26-flare-edit', 'x', 'image', 'media_image', 'https://example.com', 'gpt-image-2.6-flare', True, False, False, 'encrypted', '{}')
    effective = clone_provider(p, '3:4', '2K')
    assert json.loads(effective.config_json)['size'] == '1536x2048'
    assert json.loads(p.config_json) == {}
    assert clone.CloneCreate(import_id='x', reference_asset_ids=['a']).model_preference == 'speed'
    with pytest.raises(ValueError): clone.CloneCreate(import_id='x', reference_asset_ids=['a'], output_language='无文字', extra_requirements='保持文字不变')
    with pytest.raises(ValueError): clone.CloneCreate(import_id='x', reference_asset_ids=['a', 'a'])


@pytest.mark.parametrize('count', [0, 1, 2, 3])
def test_multiple_product_contract(count):
    payload = clone.CloneCreate(import_ids=['x','y'], reference_asset_ids=[str(i) for i in range(20)], product_asset_ids=[f'p{i}' for i in range(count)])
    assert len(payload.product_asset_ids) == count
    assert len(payload.reference_asset_ids) == 20
    with pytest.raises(ValueError): clone.CloneCreate(import_ids=['x'], reference_asset_ids=['a'], product_asset_ids=['p1','p2','p3','p4'])
    old = clone.CloneCreate(import_id='old', reference_asset_ids=['a'], product_asset_id='p')
    assert old.import_ids == ['old'] and old.product_asset_ids == ['p']


def test_multi_link_split():
    from backend.app.services.clone_links import extract_links
    assert len(extract_links('https://amazon.com/dp/B012345678,https://temu.com/g-1.html；\nhttps://detail.1688.com/offer/1.html')) == 3
    assert extract_links('https://item.taobao.com/item.htm?id=1&x=a,b') == ['https://item.taobao.com/item.htm?id=1&x=a,b']


def test_clone_history_lists_only_user_uploaded_assets(db, monkeypatch):
    from backend.app.api import public

    factory, settings, owner = db
    image = BytesIO()
    Image.new('RGB', (260, 260)).save(image, 'PNG')
    with factory.begin() as session:
        session.add(Asset(user_id=owner, original_name='amazon-gallery', mime_type='image/png',
                          file_path='parsed.png', url='/parsed.png', width=260, height=260,
                          byte_size=100, sha256='parsed'))

    def session_dep():
        with factory() as session:
            yield session

    def user_dep():
        with factory() as session:
            return session.get(User, owner)

    monkeypatch.setattr(public, 'prewarm_uploaded_asset_ocr', lambda *args: None)
    app = FastAPI()
    app.include_router(public.router)
    app.include_router(clone.router)
    app.state.settings = settings
    app.dependency_overrides[get_session] = session_dep
    app.dependency_overrides[get_current_user] = user_dep
    with TestClient(app) as client:
        assert client.get('/api/v1/clone/assets').json() == []
        uploaded = client.post('/api/v1/assets', files={'file': ('product.png', image.getvalue(), 'image/png')})
        assert uploaded.status_code == 201, uploaded.text
        assert [asset['id'] for asset in client.get('/api/v1/clone/assets').json()] == [uploaded.json()['id']]


@pytest.mark.parametrize('entry', ['single', 'batch'])
def test_bulk_import_limits_each_task_to_100_links(db, monkeypatch, entry):
    factory, settings, owner = db
    submitted = []

    async def run(ids, factory, settings, *, force_refresh=False):
        submitted.extend(ids)

    def session_dep():
        with factory() as session:
            yield session

    def user_dep():
        with factory() as session:
            return session.get(User, owner)

    monkeypatch.setattr('backend.app.services.clone_jobs.run_imports', run)
    app = FastAPI()
    app.include_router(clone.router)
    app.state.session_factory = factory
    app.state.settings = settings
    app.dependency_overrides[get_session] = session_dep
    app.dependency_overrides[get_current_user] = user_dep
    links = [f'https://www.amazon.com/dp/B{i:09d}' for i in range(101)]

    with TestClient(app) as client:
        payload = {'links': '\n'.join(links), 'entry': entry}
        assert client.post('/api/v1/clone/imports/bulk', json=payload).status_code == 409
        version = accept_clone_import_consent(client)
        response = client.post('/api/v1/clone/imports/bulk', json={**payload, 'consent_version': version})
        assert response.status_code == 422
        assert '最多解析 100 条链接' in response.json()['detail']
        assert submitted == []
        with factory() as session:
            assert session.scalar(select(CloneImport.id)) is None

        response = client.post('/api/v1/clone/imports/bulk', json={
            'links': '\n'.join(links[:100]), 'entry': entry, 'consent_version': version,
        })
        assert response.status_code == 201, response.text
        assert submitted == [task['id'] for task in response.json()]
        assert len(submitted) == 100


def test_image26_multipart_four_ordered_inputs(db):
    import base64
    import httpx
    from backend.app.models import Provider
    from backend.app.services.providers import ProviderClient
    factory, settings, _ = db
    content=BytesIO();Image.new('RGB',(128,128),'blue').save(content,'PNG')
    paths=[]
    for index in range(4):
        path=settings.uploads_dir/f'ordered-{index}.png';path.write_bytes(content.getvalue());paths.append(str(path))
    with factory() as session:
        provider=ProviderSnapshot.from_provider(session.scalar(select(Provider).where(Provider.code=='molink-image-26-flare-edit')))
    provider=clone_provider(provider,'1:1','2K')
    recorded=[]
    def transport(request):
        if request.method == 'GET': return httpx.Response(200,json={'data':[{'id':'gpt-image-2.6-flare'}]})
        recorded.append(request.content)
        assert request.url.path.endswith('/images/edits')
        return httpx.Response(200,json={'data':[{'b64_json':base64.b64encode(content.getvalue()).decode()}]})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
            result=await ProviderClient(http).generate_image(provider,'test-key','Edit Image 1 using Image 2, Image 3 and Image 4.',paths,'1:1')
            assert result==content.getvalue()
    asyncio.run(run())
    assert recorded[0].count(b'name="image";')==4
    positions=[recorded[0].index(f'ordered-{index}.png'.encode()) for index in range(4)]
    assert positions==sorted(positions)


@pytest.mark.parametrize(("route_key", "preference"), [("clone", "speed"), ("clone_quality", "quality")])
def test_clone_admin_route_config_is_used_at_runtime(db, route_key, preference):
    from fastapi import HTTPException
    from backend.app.api.admin import update_provider_route_chain
    from backend.app.models import Provider
    from backend.app.schemas import ProviderRouteChainUpdate
    from backend.app.services.provider_catalog import MOLINK_IMAGE_CODES
    from backend.app.services.provider_routing import route_provider_codes

    factory, _, _ = db
    edit_code = MOLINK_IMAGE_CODES[preference, "edit"]
    generate_code = MOLINK_IMAGE_CODES[preference, "generate"]
    with factory() as session:
        with pytest.raises(HTTPException) as error:
            update_provider_route_chain(route_key, ProviderRouteChainUpdate(provider_codes=[generate_code]), session)
        assert error.value.status_code == 422

        provider = session.scalar(select(Provider).where(Provider.code == edit_code))
        provider.enabled = True
        provider.encrypted_api_key = "test-placeholder"
        saved = update_provider_route_chain(route_key, ProviderRouteChainUpdate(provider_codes=[edit_code]), session)
        assert saved["provider_codes"] == [edit_code]
        assert route_provider_codes(session, route_key) == [edit_code]


def test_product_batch_100_items_and_exact_image_count(db, monkeypatch):
    from backend.app.services import clone_creation
    from backend.app.services.batch_jobs import create_batch_job_record, estimate_batch_image_count
    from backend.app.schemas import BatchJobCreate
    factory, settings, user_id = db
    from types import SimpleNamespace
    monkeypatch.setattr(clone_creation, '_enabled_provider', lambda *a: SimpleNamespace(config_json='{"supports_vision": true}'))
    monkeypatch.setattr(clone_creation, '_enabled_provider_by_code', lambda *a: SimpleNamespace(model_name='gpt-image-2.6-test', enabled=True))
    monkeypatch.setattr(clone_creation, 'route_provider_codes', lambda *a: ['test-edit'])
    monkeypatch.setattr(clone_creation, '_ensure_provider_reference_capacity', lambda *a: None)
    with factory() as session:
        assets=[]
        for i in range(16):
            asset=Asset(user_id=user_id,original_name='a',mime_type='image/png',file_path=f'/a{i}.png',url=f'/a{i}.png',width=512,height=512,byte_size=100,sha256=str(i))
            session.add(asset);session.flush();assets.append(asset.id)
        imports=[]
        for part in [assets[:7],assets[7:13]]:
            task=CloneImport(user_id=user_id,source_url='https://amazon.com/dp/B012345678',platform='amazon',status='succeeded',asset_ids_json=json.dumps(part))
            session.add(task);session.flush();imports.append(task.id)
        item=dict(clone_params=dict(import_ids=imports,reference_asset_ids=assets[:13],product_asset_ids=assets[13:]))
        payload=BatchJobCreate(business_type='clone',items=[item]*100)
        assert estimate_batch_image_count(payload)==1300
        batch=create_batch_job_record(session,payload,settings,user_id=user_id)
        assert len(batch.items)==100
        assert all(session.get(GenerationJob,i.generation_job_id).count==13 for i in batch.items)
        with pytest.raises(ValueError): BatchJobCreate(business_type='clone',items=[item]*101)


def test_private_dns_rejected(monkeypatch):
    async def lookup(*args, **kwargs): return [(None, None, None, None, ('127.0.0.1', 80))]
    async def run():
        monkeypatch.setattr(asyncio.get_running_loop(), 'getaddrinfo', lookup)
        with pytest.raises(LinkError): await public_ip('internal.test', 80)
    asyncio.run(run())


def test_redirect_to_unsupported_site_is_rejected_before_second_fetch(monkeypatch):
    import httpx
    from contextlib import asynccontextmanager
    requests = []
    class Response:
        is_redirect = True
        headers = {'location': 'https://example.com/blocked'}
    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        @asynccontextmanager
        async def stream(self, method, url, **kwargs):
            requests.append((str(url), kwargs))
            yield Response()
    async def ip(*args): return '8.8.8.8'
    monkeypatch.setattr('backend.app.services.clone_links.public_ip', ip)
    monkeypatch.setattr(httpx, 'AsyncClient', Client)
    with pytest.raises(LinkError, match='暂不支持'):
        asyncio.run(fetch_public('https://a.co/shared', page=True))
    assert len(requests) == 1
    assert requests[0][1]['headers']['Host'] == 'a.co'
    assert requests[0][1]['extensions']['sni_hostname'] == 'a.co'


def test_import_stores_owned_deduplicated_images(db, monkeypatch):
    factory, settings, user_id = db
    image = BytesIO(); Image.new('RGB', (512, 512), 'red').save(image, 'PNG')
    async def fetch(url, **kwargs):
        if 'www.amazon.com' in url:
            return b'<script>{"colorImages":{"initial":[{"hiRes":"https://m.media-amazon.com/images/I/a.jpg"},{"hiRes":"https://m.media-amazon.com/images/I/b.jpg"}]}}</script>', url, 'text/html'
        return image.getvalue(), url, 'image/png'
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public', fetch)
    with factory() as session:
        task = CloneImport(user_id=user_id, source_url='https://www.amazon.com/dp/B012345678', platform='amazon')
        session.add(task); session.commit(); task_id = task.id
    asyncio.run(run_import(task_id, factory, settings))
    with factory() as session:
        task = session.get(CloneImport, task_id)
        assert task.status == 'succeeded'
        ids = json.loads(task.asset_ids_json)
        assert len(ids) == 1
        assert session.get(Asset, ids[0]).user_id == user_id


@pytest.mark.parametrize('code', ['ACCESS_BLOCKED', 'NOT_FOUND', 'UNSUPPORTED_SITE'])
def test_failed_import_records_reason_without_creating_generation(db, monkeypatch, code):
    factory, settings, user_id = db
    async def fetch(*args, **kwargs): raise LinkError('blocked', code)
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public', fetch)
    monkeypatch.setattr('backend.app.services.clone_jobs.rendered_html', fetch)
    with factory() as session:
        task = CloneImport(user_id=user_id, source_url='https://www.amazon.com/dp/B012345678', platform='amazon')
        session.add(task); session.commit(); task_id = task.id
    asyncio.run(run_import(task_id, factory, settings))
    with factory() as session:
        task = session.get(CloneImport, task_id)
        assert task.status == 'failed' and task.error_code == code
        assert not session.scalar(select(GenerationJob))


def test_unsupported_site_creates_no_task(db):
    factory, settings, user_id = db
    app = FastAPI(); app.include_router(clone.router)
    def session_dep():
        with factory() as session: yield session
    def user_dep():
        with factory() as session: return session.get(User, user_id)
    app.dependency_overrides[get_session] = session_dep
    app.dependency_overrides[get_current_user] = user_dep
    with TestClient(app) as client:
        accept_clone_import_consent(client, remember=True)
        response = client.post('/api/v1/clone/imports', json={'link':'https://amazon.com.evil.com/item'})
        assert response.status_code == 422
        assert response.json()['detail']['code'] == 'UNSUPPORTED_SITE'
    with factory() as session: assert not session.scalar(select(CloneImport))


def test_generation_uses_each_reference_then_product_and_retries_only_failed(db, monkeypatch):
    factory, settings, user_id = db
    from backend.app.services import jobs, provider_routing
    paths_seen, calls = [], []
    with factory() as session:
        analyzer = session.scalar(select(Provider).where(Provider.capability=='llm'))
    monkeypatch.setattr(jobs, '_enabled_provider', lambda *args: analyzer)
    monkeypatch.setattr(provider_routing, 'route_provider_codes', lambda *args: ['molink-image-26-flare-edit'])
    async def llm(*args, **kwargs):
        paths_seen.append(kwargs['image_paths']); return 'Task: Edit Image 1. Keep unchanged: product.', analyzer
    monkeypatch.setattr(jobs, '_call_llm_with_fallback', llm)
    async def generate(item_id, factory, settings, cipher, client, codes, paths, ratio, params):
        calls.append((paths, ratio, params['_clone_resolution']))
        with factory() as session:
            item = session.get(GenerationItem, item_id); item.status = 'succeeded'; session.commit()
    monkeypatch.setattr(jobs, '_run_live_item', generate)
    monkeypatch.setattr(jobs, 'sync_generation_quota', lambda *args: None)
    with factory() as session:
        refs = []
        for index in range(5):
            asset = Asset(user_id=user_id, original_name='a', mime_type='image/png', file_path=f'image-{index}.png', url='/x', width=300, height=400, byte_size=10, sha256=str(index))
            session.add(asset); session.flush(); refs.append(asset.id)
        template = session.scalar(select(Prompt).where(Prompt.code=='clone-faithful'))
        from backend.app.models import Workflow
        workflow = session.scalar(select(Workflow).where(Workflow.code=='product-suite-v1'))
        params = dict(business_type='clone', reference_asset_ids=refs[:2], product_asset_id=refs[2], model_preference='speed', aspect_ratio='reference', output_language='保持原文', selling_points='', extra_requirements='')
        job = GenerationJob(user_id=user_id, dry_run=False, params_json=json.dumps(params), asset_ids_json=json.dumps(refs), count=2, prompt_version_id=template.active_version_id, workflow_version_id=workflow.active_version_id)
        session.add(job); session.flush(); job_id = job.id
        session.add_all([GenerationItem(job_id=job_id, index=i+1, image_type='爆款复刻', prompt_text='') for i in range(2)])
        session.commit()
    asyncio.run(run_clone_job(job_id, factory, settings, None))
    assert paths_seen == [['image-0.png', 'image-2.png'], ['image-1.png', 'image-2.png']]
    assert all(ratio == '3:4' and res == '2K' for _, ratio, res in calls)
    with factory() as session:
        job = session.get(GenerationJob, job_id); assert job.status == 'succeeded'
        traces = session.scalars(select(ExecutionLog).where(ExecutionLog.job_id==job_id)).all()
        assert len(traces) == 2 and all(trace.provider_id == analyzer.id for trace in traces)
        assert all(json.loads(trace.request_summary)['prompt_version_id'] == job.prompt_version_id for trace in traces)
        job.items[1].status = 'failed'; session.commit()
    calls.clear()
    asyncio.run(run_clone_job(job_id, factory, settings, None, retry=True))
    assert len(calls) == 1 and calls[0][0][0] == 'image-1.png'
    with factory() as session:
        job = session.get(GenerationJob, job_id)
        params = json.loads(job.params_json); params['product_asset_ids'] = refs[2:]
        job.params_json = json.dumps(params)
        job.items[1].status, job.items[1].prompt_text = 'failed', ''
        session.commit()
    paths_seen.clear(); calls.clear()
    asyncio.run(run_clone_job(job_id, factory, settings, None, retry=True))
    assert paths_seen == [['image-1.png','image-2.png','image-3.png','image-4.png']]
    assert calls[0][0] == paths_seen[0]
    # No product image: the reference is the only image in both stages.
    with factory() as session:
        job = session.get(GenerationJob, job_id)
        params = json.loads(job.params_json); params['product_asset_id'] = None; params['product_asset_ids'] = []
        job.params_json = json.dumps(params)
        job.items[1].status, job.items[1].prompt_text = 'failed', ''
        session.commit()
    paths_seen.clear(); calls.clear()
    asyncio.run(run_clone_job(job_id, factory, settings, None, retry=True))
    assert paths_seen == [['image-1.png']]
    assert calls[0][0] == ['image-1.png']
    # Cancellation before dispatch preserves completed results and skips queued work.
    with factory() as session:
        job = session.get(GenerationJob, job_id)
        job.status, job.items[1].status = 'cancelling', 'queued'
        session.commit()
    calls.clear()
    asyncio.run(run_clone_job(job_id, factory, settings, None))
    with factory() as session:
        job = session.get(GenerationJob, job_id)
        assert job.status == 'partial_cancelled'
        assert job.items[0].status == 'succeeded' and job.items[1].status == 'cancelled'
    assert not calls


def test_clone_item_uses_plain_edit_instruction_and_effective_size(db, monkeypatch):
    from backend.app.models import Provider, Workflow
    from backend.app.services import jobs
    factory, settings, user_id = db
    image = BytesIO(); Image.new('RGB', (300, 400), 'green').save(image, 'PNG')
    with factory() as session:
        provider = session.scalar(select(Provider).where(Provider.code=='molink-image-26-flare-edit'))
        provider.encrypted_api_key = 'encrypted'
        snapshot = ProviderSnapshot.from_provider(provider)
        prompt = session.scalar(select(Prompt).where(Prompt.code=='clone-style'))
        safety = session.scalar(select(Prompt).where(Prompt.code=='content-safety-review'))
        workflow = session.scalar(select(Workflow).where(Workflow.code=='product-suite-v1'))
        params = {'business_type':'clone', '_clone_resolution':'2K', '_prompt_versions':{'content-safety-review':safety.active_version_id}}
        job = GenerationJob(user_id=user_id, dry_run=False, params_json=json.dumps(params), asset_ids_json='[]', count=1, prompt_version_id=prompt.active_version_id, workflow_version_id=workflow.active_version_id)
        session.add(job); session.flush()
        item = GenerationItem(job_id=job.id, index=1, image_type='爆款复刻', prompt_text='Task: Edit Image 1 and keep Image 2 product.')
        session.add(item); session.commit(); item_id = item.id
    monkeypatch.setattr(jobs, 'cached_provider_by_code', lambda *args: snapshot)
    monkeypatch.setattr(jobs, 'provider_display_names_by_code', lambda *args: {})
    monkeypatch.setattr(jobs, '_enabled_provider', lambda *args: snapshot)
    review = SimpleNamespace(model_dump=lambda: {})
    async def safety(*args, **kwargs): return review, snapshot
    monkeypatch.setattr(jobs, 'run_content_safety_review', safety)
    monkeypatch.setattr(jobs, 'ensure_content_safe', lambda *args: None)
    recorded = []
    class Client:
        async def generate_image(self, provider, key, prompt, paths, ratio, **kwargs):
            recorded.append((json.loads(provider.config_json)['size'], prompt, paths))
            return image.getvalue()
    cipher = SimpleNamespace(decrypt=lambda x: 'test')
    asyncio.run(jobs._run_live_item(item_id, factory, settings, cipher, Client(), [snapshot.code], ['reference.png','product.png'], '3:4', params))
    assert recorded == [('1536x2048', 'Task: Edit Image 1 and keep Image 2 product.', ['reference.png','product.png'])]
    with factory() as session:
        item = session.get(GenerationItem, item_id)
        assert item.status == 'succeeded', item.error
        assert json.loads(item.versions[0].metadata_json)['requested_size']['size'] == '1536x2048'


@pytest.mark.parametrize('instruction', ['', '换成浅色背景'])
def test_clone_result_edit_supports_legacy_plain_prompt_and_reference_ratio(db, monkeypatch, instruction):
    from backend.app.models import Workflow
    from backend.app.services import jobs

    factory, settings, owner = db
    sample = BytesIO()
    Image.new('RGB', (300, 400), 'green').save(sample, 'PNG')
    original_prompt = 'Task: Keep the product in Image 2.'
    calls = []
    with factory() as session:
        prompt = session.scalar(select(Prompt).where(Prompt.code == 'clone-faithful'))
        safety = session.scalar(select(Prompt).where(Prompt.code == 'content-safety-review'))
        workflow = session.scalar(select(Workflow).where(Workflow.code == 'product-suite-v1'))
        provider = session.scalar(select(Provider).where(Provider.code == 'molink-image-26-flare-edit'))
        provider.encrypted_api_key = 'encrypted'
        snapshot = ProviderSnapshot.from_provider(provider)
        assets = []
        for name in ('unrelated', 'reference', 'product'):
            asset = Asset(user_id=owner, original_name=name, mime_type='image/png', file_path=f'{name}.png',
                          url=f'/{name}.png', width=300, height=400, byte_size=100, sha256=name)
            session.add(asset)
            assets.append(asset)
        session.flush()
        unrelated, reference, product = assets
        params = {'business_type': 'clone', 'model_preference': 'speed', 'aspect_ratio': 'reference',
                  'reference_asset_ids': [unrelated.id, reference.id], 'product_asset_ids': [product.id],
                  '_prompt_versions': {'content-safety-review': safety.active_version_id}}
        job = GenerationJob(user_id=owner, status='succeeded', count=2, params_json=json.dumps(params),
                            asset_ids_json=json.dumps([unrelated.id, reference.id, product.id]),
                            prompt_version_id=prompt.active_version_id, workflow_version_id=workflow.active_version_id)
        session.add(job)
        session.flush()
        item = GenerationItem(job_id=job.id, index=2, status='succeeded', image_type='爆款复刻', prompt_text=original_prompt)
        session.add(item)
        session.flush()
        version = GenerationVersion(item_id=item.id, version_no=1, instruction='', file_path='current.png', url='/current.png')
        session.add(version)
        session.flush()
        item.current_version_id = version.id
        session.commit()

        class Client:
            async def generate_image(self, provider, key, prompt, paths, ratio, **kwargs):
                calls.append(('regenerate', prompt, paths, ratio))
                return sample.getvalue()

            async def edit_image(self, provider, key, prompt, paths, ratio, **kwargs):
                calls.append(('edit', prompt, paths, ratio))
                return sample.getvalue()

        async def rewrite(client, default, fallback, cipher, system, user, **kwargs):
            assert json.loads(user)['original_prompt'] == original_prompt
            return '{"prompt":"Lighter background"}', snapshot

        async def safety_review(*args, **kwargs):
            return SimpleNamespace(model_dump=lambda: {}), snapshot

        monkeypatch.setattr(jobs, 'ProviderClient', Client)
        monkeypatch.setattr(jobs, 'cached_provider_by_code', lambda *args: snapshot)
        monkeypatch.setattr(jobs, '_enabled_provider', lambda *args: snapshot)
        monkeypatch.setattr(jobs, 'provider_display_names_by_code', lambda *args: {})
        monkeypatch.setattr(jobs, 'route_provider_codes', lambda *args: [snapshot.code])
        monkeypatch.setattr(jobs, '_call_llm_with_fallback', rewrite)
        monkeypatch.setattr(jobs, 'run_content_safety_review', safety_review)
        monkeypatch.setattr(jobs, 'ensure_content_safe', lambda *args: None)
        cipher = SimpleNamespace(decrypt=lambda value: 'test')
        edited = asyncio.run(jobs.create_live_child_version(session, item, instruction, settings, cipher))
        assert edited.parent_version_id == version.id and item.current_version_id == edited.id
        if instruction:
            assert calls == [('edit', 'Lighter background', ['current.png', 'reference.png', 'product.png'], '3:4')]
        else:
            assert calls == [('regenerate', original_prompt, ['reference.png', 'product.png'], '3:4')]


def test_single_clone_result_retry_uses_only_its_reference(db, monkeypatch):
    from backend.app.models import Workflow
    from backend.app.services import jobs

    factory, settings, owner = db
    with factory() as session:
        prompt = session.scalar(select(Prompt).where(Prompt.code == 'clone-faithful'))
        workflow = session.scalar(select(Workflow).where(Workflow.code == 'product-suite-v1'))
        refs = [Asset(user_id=owner, original_name=str(i), mime_type='image/png', file_path=f'ref{i}.png',
                      url=f'/ref{i}.png', width=320, height=240, byte_size=100, sha256=str(i)) for i in (1, 2)]
        session.add_all(refs)
        session.flush()
        params = {'business_type': 'clone', 'model_preference': 'speed', 'aspect_ratio': 'reference',
                  'reference_asset_ids': [ref.id for ref in refs], 'output_language': '保持原文',
                  'extra_requirements': '', 'selling_points': ''}
        job = GenerationJob(user_id=owner, status='failed', count=2, params_json=json.dumps(params),
                            asset_ids_json=json.dumps([ref.id for ref in refs]), prompt_version_id=prompt.active_version_id,
                            workflow_version_id=workflow.active_version_id)
        session.add(job)
        session.flush()
        items = [GenerationItem(job_id=job.id, index=i, status='failed', image_type='爆款复刻', prompt_text='Plain instruction') for i in (1, 2)]
        session.add_all(items)
        session.commit()
        job_id, ids = job.id, [item.id for item in items]

    calls = []

    async def render(item_id, sessions, settings, cipher, client, codes, paths, ratio, params):
        calls.append((item_id, paths, ratio))
        with sessions.begin() as session:
            session.get(GenerationItem, item_id).status = 'succeeded'

    monkeypatch.setattr(jobs, '_run_live_item', render)
    monkeypatch.setattr('backend.app.services.provider_routing.route_provider_codes', lambda *args: ['fixture-edit'])
    asyncio.run(run_clone_job(job_id, factory, settings, None, retry_item_id=ids[1]))
    assert calls == [(ids[1], ['ref2.png'], '4:3')]
    with factory() as session:
        assert session.get(GenerationJob, job_id).status == 'partial_failed'
        assert session.get(GenerationItem, ids[0]).status == 'failed'


@pytest.mark.parametrize('force_refresh',[False,True])
def test_link_retry_forwards_explicit_refresh_and_rejects_duplicate_queue(db,monkeypatch,force_refresh):
    factory,settings,owner=db;calls=[]
    async def run(ids,factory,settings,*,force_refresh=False):calls.append((ids,force_refresh))
    monkeypatch.setattr('backend.app.services.clone_jobs.run_imports',run)
    app=FastAPI();app.include_router(clone.router)
    app.state.session_factory=factory;app.state.settings=settings
    def session_dep():
        with factory() as session:yield session
    def user_dep():
        with factory() as session:return session.get(User,owner)
    app.dependency_overrides[get_session]=session_dep
    app.dependency_overrides[get_current_user]=user_dep
    with factory() as session:
        task=CloneImport(user_id=owner,source_url='https://www.amazon.com/dp/B000000001',platform='amazon',status='succeeded')
        session.add(task);session.commit();ident=task.id
    suffix='?force_refresh=true' if force_refresh else ''
    with TestClient(app) as client:
        response=client.post(f'/api/v1/clone/imports/{ident}/retry{suffix}')
        assert response.status_code==200,response.text
        assert response.json()['id']==ident and response.json()['status']=='queued'
        assert calls==[([ident],force_refresh)]
        assert client.post(f'/api/v1/clone/imports/{ident}/retry{suffix}').status_code==409
        assert len(calls)==1
        accept_clone_import_consent(client, remember=True)
        bulk=client.post('/api/v1/clone/imports/bulk',json={'links':'https://www.amazon.com/dp/B000000002','force_refresh':force_refresh})
        assert bulk.status_code==201,bulk.text
        assert calls[-1]==([bulk.json()[0]['id']],force_refresh)
