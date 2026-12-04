import asyncio
import json
from pathlib import Path
import pytest
from backend.app.models import CloneImport, OneBoundAccount, OneBoundCall
from backend.app.security import ApiKeyCipher
from backend.app.services.clone_jobs import run_import
from backend.app.services.clone_links import LinkError
from backend.app.services.parser_sites import product_id
from backend.unit_tests.test_clone import db
from backend.unit_tests.test_parser_access import URL, create, install_fetch


@pytest.mark.parametrize('blocked', [False,True])
def test_amazon_routes_and_spend(db,monkeypatch,blocked):
    factory,settings,owner=db
    settings.parser_page_interval_seconds=0
    with factory() as session:
        session.add(OneBoundAccount(id=3,credentials=ApiKeyCipher(settings.secret_key_path).encrypt("test-key"),
                                    pricing_json='{"amazon":1389}',daily_budget_mills=1389))
        session.commit()
    install_fetch(monkeypatch)
    from backend.app.services.clone_jobs import fetch_public
    async def fetch(url,**kwargs):
        if blocked and kwargs.get('page'):raise LinkError('login','LOGIN_REQUIRED')
        return await fetch_public(url,**kwargs)
    monkeypatch.setattr('backend.app.services.clone_jobs.fetch_public',fetch)
    async def reply(key,path,payload, **headers):
        assert payload['params']['url']==URL
        assert headers.get('idempotency_key')
        return 200,dict(results=dict(asin=product_id(URL),url=URL,images=['https://m.media-amazon.com/images/I/main.jpg']),billing=dict(charged=True,charged_usd=.001389))
    monkeypatch.setattr('backend.app.services.everyinfra.api',reply)
    ident=create(factory,owner)
    asyncio.run(run_import(ident,factory,settings))
    with factory() as session:
        task=session.get(CloneImport,ident)
        assert task.status=='succeeded' and json.loads(task.asset_ids_json),task.error
        assert session.query(OneBoundCall).count()==int(blocked)
        if blocked:assert session.query(OneBoundCall).one().estimated_mills==1389


@pytest.mark.parametrize('entry', ['single','batch'])
def test_local_admin_can_preview_and_select_supplier_images(db,monkeypatch,entry):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.app.api.clone import router
    from backend.app.database import get_session
    from backend.app.models import Asset, User
    from backend.app.services.auth import get_current_user
    from backend.unit_tests.test_product_sites import mock_supplier, URLS

    factory,settings,owner=db
    app=FastAPI()
    app.include_router(router)
    app.state.settings=settings
    app.state.session_factory=factory
    def session_dep():
        with factory() as session:
            yield session
    with factory() as session:
        admin=session.get(User,owner)
        assert admin.role=='admin'
    app.dependency_overrides[get_session]=session_dep
    app.dependency_overrides[get_current_user]=lambda:admin
    url=URLS['taobao_cn']
    fetches=install_fetch(monkeypatch)
    mock_supplier(factory,settings,monkeypatch,url)
    from backend.app.models import ParserSiteConfig
    from backend.app.services.parser_sites import SITES
    with factory.begin() as session:
        session.add(ParserSiteConfig(site="taobao_cn",enabled=True,adapter_version=SITES["taobao_cn"].version))
    with TestClient(app) as client:
        assert 'taobao' in client.get('/api/v1/clone/sites').json()
        from backend.unit_tests.test_clone import accept_clone_import_consent
        consent_version = accept_clone_import_consent(client)
        created=client.post('/api/v1/clone/imports/bulk',json=dict(links=f'{url}\n{url}',entry=entry,consent_version=consent_version))
        assert created.status_code==201,created.text
        assert len(created.json()) == 1
        ident=created.json()[0]['id']
        row=client.get('/api/v1/clone/imports/'+ident).json()
        assert row['status']=='succeeded' and len(row['assets'])==1,row
        reference = row['assets'][0]
        preview = client.get(reference['url'])
        assert preview.status_code == 200
        assert preview.headers['content-type'] == 'image/webp'
        selected=client.post('/api/v1/clone/imports/selection',json=dict(import_ids=[ident],selected_ids=[reference['id']]))
        assert selected.is_success,selected.text
        app.dependency_overrides[get_current_user] = lambda: User(id='another-admin', role='admin')
        assert client.get(reference['url']).status_code == 404
    assert fetches==['image']
    with factory() as session:
        asset = session.get(Asset, reference['id'])
        assert asset.url == reference['url']
        assert not Path(asset.file_path).is_relative_to(settings.uploads_dir)
        assert session.get(CloneImport,ident).selected_count==1
        assert session.query(OneBoundCall).count()==1

def test_uncertain_submit_releases_account_slot_without_retrying(db, monkeypatch):
    from backend.app.services import everyinfra
    from backend.app.services.parser_access import ProcessingBudget

    factory, settings, owner = db
    with factory.begin() as session:
        session.add(OneBoundAccount(id=3, credentials=ApiKeyCipher(settings.secret_key_path).encrypt("test-key"),
                                    concurrency=1, daily_budget_mills=10000))
    first, second = create(factory, owner), create(factory, owner)
    with factory.begin() as session:
        for ident in (first, second):
            session.get(CloneImport, ident).status = "running"

    posted = []

    async def reply(key, path, payload, **headers):
        posted.append(path)
        if len(posted) == 1:
            raise LinkError("submission outcome unknown", "EVERYINFRA_UNKNOWN")
        return 200, dict(results=dict(asin=product_id(URL), url=URL,
                                      images=["https://m.media-amazon.com/images/I/main.jpg"]),
                         billing=dict(charged=True, charged_usd="0.001389"))

    monkeypatch.setattr(everyinfra, "api", reply)

    async def run():
        for _ in range(2):
            with pytest.raises(LinkError, match="unknown|对账"):
                await everyinfra.import_gallery(factory, settings, URL, first, True, ProcessingBudget(), lambda *a, **k: None)
        result = await everyinfra.import_gallery(factory, settings, URL, second, True, ProcessingBudget(), lambda *a, **k: None)
        assert len(result.images) == 1

    asyncio.run(run())
    assert posted == ["/api/v1/social", "/api/v1/social"]
    with factory() as session:
        assert {row.status for row in session.query(OneBoundCall)} == {"unknown", "confirmed"}


def test_async_retry_resumes_poll_without_resubmission(db, monkeypatch):
    from backend.app.services import everyinfra
    from backend.app.services.parser_access import ProcessingBudget

    factory, settings, owner = db
    url = "https://detail.1688.com/offer/915539170209.html"
    with factory.begin() as session:
        session.add(OneBoundAccount(id=3, credentials=ApiKeyCipher(settings.secret_key_path).encrypt("test-key"),
                                    concurrency=1, daily_budget_mills=10000))
        task = CloneImport(user_id=owner, platform="1688", source_url=url, status="running")
        session.add(task)
        session.flush()
        ident = task.id
    paths = []

    async def reply(key, path, payload=None, **headers):
        paths.append((path, payload))
        if payload is not None:
            assert payload["mode"] == "async"
            return 202, {"job_id": "supplier-job-1", "billing": {"charged": True, "charged_usd": "0.002444"}}
        if len(paths) == 2:
            raise asyncio.CancelledError
        return 200, {"status": "succeeded", "result": {"results": {"id": "915539170209", "url": url,
            "images": ["https://cbu01.alicdn.com/example.jpg"]}}}

    monkeypatch.setattr(everyinfra, "api", reply)

    async def run():
        with pytest.raises(asyncio.CancelledError):
            await everyinfra.import_gallery(factory, settings, url, ident, True, ProcessingBudget(), lambda *a, **k: None)
        restored = await everyinfra.import_gallery(factory, settings, url, ident, True, ProcessingBudget(), lambda *a, **k: None)
        assert restored.page_asin == "915539170209"

    asyncio.run(run())
    assert [path for path, _ in paths] == ["/api/v1/social", "/api/v1/jobs/supplier-job-1", "/api/v1/jobs/supplier-job-1"]
    with factory() as session:
        row = session.query(OneBoundCall).one()
        assert row.status == "confirmed" and row.confirmed_mills == 2444


@pytest.mark.parametrize("failure", ["refunded", "unknown", "invalid_product", "empty_refunded", "empty_unknown"])
def test_manual_retry_requires_a_settled_service_failure(db, monkeypatch, failure):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.app.api.clone import router
    from backend.app.database import get_session
    from backend.app.models import ParserSiteConfig, User
    from backend.app.services import everyinfra
    from backend.app.services.auth import get_current_user
    from backend.app.services.parser_sites import SITES

    factory, settings, owner = db
    site = "tmall_cn"
    url = "https://detail.tmall.com/item.htm?id=1007609262839"
    with factory.begin() as session:
        session.add(OneBoundAccount(id=3, credentials=ApiKeyCipher(settings.secret_key_path).encrypt("test-key"),
                                    daily_budget_mills=9000))
        session.add(ParserSiteConfig(site=site, enabled=True, adapter_version=SITES[site].version))
        admin = session.get(User, owner)
    install_fetch(monkeypatch)
    sent = []

    async def reply(key, path, payload=None, *, idempotency_key=None):
        if payload is not None:
            sent.append(idempotency_key)
            return 202, {"job_id": f"supplier-job-{len(sent)}"}
        if path.endswith("-2"):
            return 200, {"status": "succeeded", "result": {"results": {
                "id": "1007609262839", "url": url, "images": ["https://img.alicdn.com/example.jpg"]},
                "billing": {"charged": True, "charged_usd": "0.0045"}}}
        if failure.startswith("empty_"):
            return 200, {"status": "succeeded", "results": {},
                         **({"refund_state": "refunded"} if failure == "empty_refunded" else {})}
        error = {"fault": "user", "retryable": False, "charged": False} if failure == "invalid_product" else {"fault": "service", "retryable": True}
        return 200, {"status": "failed", "error": error, **({"refund_state": "refunded"} if failure == "refunded" else {})}

    monkeypatch.setattr(everyinfra, "api", reply)
    app = FastAPI()
    app.include_router(router)
    app.state.session_factory = factory
    app.state.settings = settings

    def session_dep():
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = session_dep
    app.dependency_overrides[get_current_user] = lambda: admin
    with TestClient(app) as client:
        version = client.get("/api/v1/clone/import-consent").json()["version"]
        client.put("/api/v1/clone/import-consent", json={"version": version, "remember": True})
        ident = client.post("/api/v1/clone/imports/bulk", json={"links": url, "entry": "batch"}).json()[0]["id"]
        path = f"/api/v1/clone/imports/{ident}"
        task = client.get(path).json()
        assert task["status"] == "failed", task
        assert task["can_retry_unbilled"] is (failure in {"refunded", "empty_refunded"})
        retry = client.post(path + "/retry-unbilled")
        if failure in {"refunded", "empty_refunded"}:
            assert retry.status_code == 200, retry.text
            assert client.get(path).json()["status"] == "succeeded"
            assert len(sent) == len(set(sent)) == 2
        else:
            assert retry.status_code == 409, retry.text
            assert len(sent) == 1
        assert client.post(path + "/retry-unbilled").status_code == 409


def test_walmart_main_fallback_does_not_repeat_paid_requests(db, monkeypatch):
    from backend.app.services import everyinfra
    from backend.app.services.parser_access import ProcessingBudget

    factory, settings, owner = db
    url = "https://www.walmart.com/ip/770564602"
    calls = []
    main = "https://i5.walmartimages.com/seo/product.jpg"

    with factory.begin() as session:
        session.add(OneBoundAccount(id=3, credentials=ApiKeyCipher(settings.secret_key_path).encrypt("test-key"),
                                    daily_budget_mills=2778))
        task = CloneImport(user_id=owner, source_url=url, platform="walmart", site="walmart_us", status="running")
        session.add(task)
        session.flush()
        ident = task.id

    async def reply(key, path, payload, *, idempotency_key):
        action = payload["action"]
        calls.append((action, idempotency_key))
        item = {"item_id": "770564602", "url": url}
        if action == "product_detail":
            item["image_url"] = main
        return 200, {"results": item, "billing": {"charged_usd": "0.001389"}}

    monkeypatch.setattr(everyinfra, "api", reply)

    async def run():
        for _ in range(2):
            result = await everyinfra.import_gallery(factory, settings, url, ident, True, ProcessingBudget(), lambda *a, **kw: None)
            assert result.reasons == ["MAIN_IMAGE_ONLY"]
            assert [image["url"] for image in result.images] == [main]

    asyncio.run(run())
    assert [action for action, _ in calls] == ["profile", "product_detail"]
    assert len({key for _, key in calls}) == 2
    with factory() as session:
        assert sum(call.confirmed_mills for call in session.query(OneBoundCall)) == 2778


def test_temu_lists_option_images_once_with_all_labels():
    from backend.app.services.everyinfra import gallery

    url = "https://www.temu.com/uk/example-g-1234.html"
    main = "https://img.kwcdn.com/product-main.jpg"
    other = "https://img.kwcdn.com/other-variant.jpg"
    shared = "https://img.kwcdn.com/shared.jpg"
    payload = {"results": {"product_id": "1234", "url": url, "currency": "USD", "image_url": main,
                           "images": [main, other, shared],
                           "options": [{"name": "透明款", "image_url": main},
                                       {"name": "蓝色款", "image_url": other},
                                       {"name": "红色款", "image_url": other},
                                       {"name": "黑色款"}]}}
    result = gallery(payload, url + "?sku_id=123")
    assert [image["url"] for image in result.images] == [main, shared, other]
    assert result.images[0]["variant_labels"] == ["透明款"]
    assert result.images[-1]["variant_labels"] == ["蓝色款", "红色款"]
    assert result.images[-1]["source_field"] == "options"
    assert result.variant_options == ["透明款", "蓝色款", "红色款", "黑色款"]
    assert {"REGION_UNVERIFIED", "VARIANT_GALLERY_UNVERIFIED"} <= set(result.reasons)


def test_1688_combines_gallery_with_color_images_but_not_description_images():
    from backend.app.services.everyinfra import gallery

    url = "https://detail.1688.com/offer/915539170209.html"
    cdn = "https://cbu01.alicdn.com/img/ibank/"
    sku = lambda ident, color, size, image: {
        "id": ident, "options": {"颜色": color, "容量": size}, "image_url": image,
    }
    response = {"results": {"id": "915539170209", "url": url,
        "images": [cdn + "main.jpg", cdn + "white.jpg"], "description_images": [cdn + "description.jpg"],
        "skus": [sku("1", "白色", "500ml", cdn + "white.jpg?size=original"),
                 sku("2", "红色", "500ml", cdn + "red.jpg"),
                 sku("3", "红色", "750ml", cdn + "red.jpg"),
                 sku("4", "红色", "1L", cdn + "red-large.jpg"),
                 sku("5", "蓝色", "1L", "https://unknown.test/blue.jpg")]}}

    result = gallery(response, url)
    assert [image["url"] for image in result.images] == [cdn + name for name in ("main.jpg", "white.jpg", "red.jpg", "red-large.jpg")]
    assert [image["source_field"] for image in result.images] == ["images", "images", "skus", "skus"]
    assert [image.get("variant_labels") for image in result.images] == [None, ["颜色：白色"], ["颜色：红色"], ["颜色：红色"]]
    assert result.variant_options == ["颜色：白色", "颜色：红色"]
    with pytest.raises(LinkError) as exc:
        gallery(response, url + "?skuId=1")
    assert exc.value.code == "VARIANT_UNCONFIRMED"
    assert result.reasons == ["GALLERY_IMAGE_REJECTED"]


def test_temu_import_merges_labels_across_different_files_with_equal_pixels(db, monkeypatch):
    from io import BytesIO
    from PIL import Image, PngImagePlugin
    from backend.app.api.clone import import_payload

    factory, settings, owner = db
    url = "https://www.temu.com/us/example-g-1234.html"
    a, b, c = [f"https://img.kwcdn.com/{key}.png" for key in ("a", "b", "c")]
    calls = []

    async def reply(key, path, payload, **headers):
        calls.append(payload["action"])
        return 200, {"results": {"product_id": "1234", "url": url, "currency": "USD",
                                  "options": [{"name": "A", "image_url": a}, {"name": "B", "image_url": b},
                                              {"name": "C", "image_url": c}]},
                     "billing": {"charged_usd": "0.002389"}}

    async def fetch(url, **kwargs):
        buffer = BytesIO()
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("Source", url)
        Image.new("RGB", (256, 256), "blue" if url == c else "red").save(buffer, "PNG", pnginfo=metadata)
        return buffer.getvalue(), url, "image/png"

    monkeypatch.setattr("backend.app.services.everyinfra.api", reply)
    monkeypatch.setattr("backend.app.services.clone_jobs.fetch_public", fetch)
    with factory.begin() as session:
        session.add(OneBoundAccount(id=3, credentials=ApiKeyCipher(settings.secret_key_path).encrypt("test-key"),
                                    daily_budget_mills=2389))
        task = CloneImport(user_id=owner, source_url=url, platform="temu", site="temu_us",
                           origin="admin", entry="everyinfra_test")
        session.add(task)
        session.flush()
        ident = task.id

    asyncio.run(run_import(ident, factory, settings))
    with factory() as session:
        row = import_payload(session.get(CloneImport, ident), session)
        assert row["variant_options"] == ["A", "B", "C"]
        assert [asset["variant_labels"] for asset in row["assets"]] == [["A", "B"], ["C"]]
        assert all(asset["variant_only"] for asset in row["assets"])
        assert calls == ["profile"] and session.query(OneBoundCall).count() == 1
