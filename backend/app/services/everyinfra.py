"""EveryInfra product details and restart-safe paid submissions."""
import asyncio
import json
import re
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select

from backend.app.models import CloneImport, OneBoundAccount, OneBoundCall, utcnow
from backend.app.security import ApiKeyCipher
from backend.app.services.clone_links import LinkError, platform_for_url
from backend.app.services.everyinfra_catalog import DETAILS, NO_GALLERY_RECEIPT, STOREFRONTS, WALMART_MAIN_DETAIL
from backend.app.services.parser_sites import china_variant_requested, product_id, shopee_listing_ids, site_for
from backend.app.services.product_parser import ProductResult

BASE_URL = "https://api.everyinfra.com"
ACCOUNT_ID = 3
WAIT_SECONDS = 180
QUEUE_SECONDS = 360
TOKEN = re.compile(r"[A-Za-z0-9._-]{16,512}")
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}")
CDNS = {"amazon": ("media-amazon.com", "ssl-images-amazon.com"),
        "temu": ("kwcdn.com",)}
CURRENCIES = {"us": "USD", "uk": "GBP", "de": "EUR", "jp": "JPY", "br": "BRL"}
SERVICE_ERROR = "EVERYINFRA_SERVICE_ERROR"
EMPTY_ERROR = "EVERYINFRA_NO_PRODUCT"


def unbilled_service_failure(session, task, metadata):
    if task.status != "failed":
        return None
    response = next((stage for stage in reversed(metadata.get("stages", []))
                     if stage.get("stage") == "everyinfra_response"), {})
    eligible_codes = {SERVICE_ERROR, EMPTY_ERROR}
    legacy_empty = task.error_code == "PRODUCT_MISMATCH" and response.get("empty_result") is True
    if not response.get("call_id") or not (
        task.error_code in eligible_codes and response.get("result_code") == task.error_code or legacy_empty
    ):
        return None
    calls = list(session.scalars(select(OneBoundCall).where(OneBoundCall.import_id == task.id)))
    if any(call.status != "free" or call.confirmed_mills != 0 for call in calls):
        return None
    return next((call for call in calls if call.id == response["call_id"]
                 and call.account_id == ACCOUNT_ID and not call.gallery_json), None)


def money(value):
    try:
        amount = Decimal(str(value))
        return int(round(amount * 1_000_000)) if amount.is_finite() and 0 <= amount <= 2000 else None
    except (ValueError, InvalidOperation):
        return None


async def api(key, path, payload=None, *, idempotency_key=None):
    headers = {"Authorization": f"Bearer {key}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    try:
        async with httpx.AsyncClient(base_url=BASE_URL, follow_redirects=False, timeout=75 if payload is not None else 15) as client:
            async with client.stream("POST" if payload is not None else "GET", path, headers=headers, json=payload) as response:
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 4_000_000:
                        raise ValueError("response too large")
                body = json.loads(data)
                if not isinstance(body, dict):
                    raise ValueError("invalid response")
                return response.status_code, body
    except (httpx.HTTPError, ValueError):
        raise LinkError("EveryInfra 响应未确认，请先对账", "EVERYINFRA_UNKNOWN") from None


async def account_status(key):
    code, row = await api(key, "/api/v1/account")
    if code != 200:
        raise LinkError("EveryInfra 账户查询失败", f"EVERYINFRA_HTTP_{code}")
    return {"balance_microdollars": money((row.get("balance") or {}).get("total_usd")),
            "requests_per_minute": (row.get("rate_limit") or {}).get("requests_per_minute")}


def recorded_charge(billing):
    return 0 if billing.get("charged") is False else money(billing.get("charged_usd"))


def record_billing(session, call, billing):
    charge = recorded_charge(billing)
    if charge is not None:
        call.confirmed_mills = charge
    balance = money(billing.get("balance_after_usd"))
    if balance is not None:
        session.get(OneBoundAccount, ACCOUNT_ID).balance_mills = balance


def media_url(entry):
    if isinstance(entry, dict):
        entry = entry.get("image_url") or entry.get("url") or entry.get("image")
    if not isinstance(entry, str):
        return None
    return "https:" + entry if entry.startswith("//") else entry


def trusted_image_path(image, allowed):
    if not image:
        return None
    try:
        parts = urlsplit(image)
        host = parts.hostname or ""
        if parts.scheme != "https" or parts.username or parts.password or parts.port not in (None, 443):
            return None
    except (TypeError, ValueError):
        return None
    if any(host == domain or host.endswith("." + domain) for domain in allowed):
        return parts.path
    return None


def option_label(option):
    name = str(option.get("name") or "").strip()
    properties = option.get("properties")
    parts = []
    if isinstance(properties, dict):
        parts = [f"{key} {value}" for key, value in properties.items() if isinstance(value, (str, int))
                 and str(value).strip() and str(value) not in name]
    return " · ".join(filter(None, [name, *parts]))[:220]


def alibaba_sku_label(sku):
    options = sku.get("options")
    if isinstance(options, dict):
        color = options.get("颜色")
        if isinstance(color, str) and color.strip():
            return f"颜色：{color.strip()}"[:220]
        return option_label({"name": sku.get("name"), "properties": options})
    return option_label(sku)


def gallery(payload, url, detail=None):
    platform = platform_for_url(url)
    detail = detail or DETAILS[platform]
    expected = product_id(url)
    item = payload.get("results")
    if isinstance(item, list):
        item = item[0] if len(item) == 1 else None
    if not isinstance(item, dict) or not item:
        raise LinkError("EveryInfra 未返回商品", EMPTY_ERROR)
    final = item.get("url") or item.get("product_url") or item.get("detail_url")
    result = ProductResult(title=str(item.get("title") or item.get("name") or "")[:255], requested_asin=expected,
                           page_asin=expected, resolved_url=url)
    if final:
        try:
            final_parts = urlsplit(final)
            if final_parts.scheme != "https" or final_parts.username or final_parts.password or final_parts.port not in (None, 443):
                raise ValueError
            found_platform = platform_for_url(final)
            found_id = product_id(final)
            if found_platform != platform and {found_platform, platform} != {"taobao", "tmall"}:
                raise ValueError
        except (TypeError, ValueError):
            raise LinkError("供应商链接与请求平台不匹配", "PRODUCT_MISMATCH") from None
        if found_id != expected:
            raise LinkError("返回链接与请求商品编号不一致", "PRODUCT_MISMATCH")
        result.resolved_url = final
        if found_platform != platform:
            result.identity_resolution = {"type": "same_id_storefront_mapping", "input": url, "returned": final}
    returned = next((item[field] for field in detail.identity_fields if item.get(field) is not None), None)
    if returned is not None and str(returned).upper() != expected:
        raise LinkError("返回商品编号与请求不一致", "PRODUCT_MISMATCH")
    if returned is None and not final:
        raise LinkError("返回商品编号无法核对", "PRODUCT_MISMATCH")
    site = site_for(url)
    country = site.rsplit("_", 1)[-1]
    if platform == "shopee":
        shop, _ = shopee_listing_ids(url)
        if (item.get("shop_id") is not None and str(item["shop_id"]) != shop) or (
            final and (site_for(final) != site or shopee_listing_ids(final)[0] != shop)
        ):
            raise LinkError("Shopee 返回的商城或店铺与请求不一致", "PRODUCT_MISMATCH")
        if not final and str(item.get("country") or "").lower() != country:
            result.reasons.append("REGION_UNVERIFIED")
    if platform == "ebay" and final and site_for(final) != site:
        result.reasons.append("REGION_UNVERIFIED")
    if platform in {"amazon","temu"}:
        currency = item.get("currency")
        currency = {"$":"USD","£":"GBP","€":"EUR","¥":"JPY","￥":"JPY","R$":"BRL"}.get(currency,currency)
        if (currency and currency != CURRENCIES.get(country)) or not final or site_for(final) != site:
            result.reasons.append("REGION_UNVERIFIED")
    if platform != "temu" and china_variant_requested(url):
        raise LinkError("供应商未证明当前规格图库", "VARIANT_UNCONFIRMED")

    allowed = CDNS.get(platform, STOREFRONTS.get(platform, (None, None, None, None, ("alicdn.com",)))[4])
    spec_images = set()
    for field in ("skus", "options", "variants", "variations"):
        options = item.get(field)
        for option in options if isinstance(options, list) else []:
            if isinstance(option, dict):
                path = trusted_image_path(media_url(option.get("image_url") or option.get("imageUrl") or option.get("image")), allowed)
                if path:
                    spec_images.add(path)
    main = media_url(item.get("image_url")) if platform in {"walmart", "temu"} else None
    main_path = trusted_image_path(main, allowed)
    rows = item.get(detail.gallery_field)
    seen = {}

    def append(image, source_field, label=None):
        key = trusted_image_path(image, allowed) if platform == "1688" else image
        entry = seen.get(key)
        if entry is None:
            entry = dict(url=image, region="gallery", product_id=expected,
                         order=len(result.images) + 1, identity=image, source_field=source_field)
            seen[key] = entry
            result.images.append(entry)
        if label:
            labels = entry.setdefault("variant_labels", [])
            if label not in labels:
                labels.append(label)

    for entry in rows if isinstance(rows, list) else []:
        image = media_url(entry)
        if isinstance(entry, dict):
            media_type = str(entry.get("type") or entry.get("media_type") or "").lower()
            if entry.get("is_video") or entry.get("isVideo") or "video" in media_type:
                continue
            if entry.get("sku_id") or entry.get("variant_id"):
                result.reasons.append("VARIANT_GALLERY_UNVERIFIED")
                continue
        path = trusted_image_path(image, allowed)
        if not path:
            result.reasons.append("GALLERY_IMAGE_REJECTED")
            continue
        if path in spec_images and platform != "1688":
            result.reasons.append("VARIANT_GALLERY_UNVERIFIED")
            if platform != "temu" or path != main_path:
                continue
        append(image, detail.gallery_field)

    result.gallery_recognized = bool(result.images)
    if not result.images and main_path and (platform == "temu" or main_path not in spec_images):
        append(main, "image_url")
        result.reasons.append("MAIN_IMAGE_ONLY")
    if platform == "temu":
        options = item.get("options")
        for index, option in enumerate(options if isinstance(options, list) else [], start=1):
            if not isinstance(option, dict):
                continue
            label = option_label(option) or f"规格 {index}"
            if label not in result.variant_options:
                result.variant_options.append(label)
            image = media_url(option.get("image_url") or option.get("imageUrl") or option.get("image"))
            if trusted_image_path(image, allowed):
                append(image, "options", label)
        if result.images and all(image["source_field"] == "options" for image in result.images):
            result.reasons.append("OPTIONS_ONLY")
        if result.variant_options:
            result.warnings.append(dict(code="TEMU_OPTIONS", message="已列出接口返回的规格及配图。可按规格筛选，规格专属图需手动勾选。"))
    if platform == "1688":
        skus = item.get("skus")
        for sku in skus if isinstance(skus, list) else []:
            if not isinstance(sku, dict) or not sku.get("id"):
                continue
            label = alibaba_sku_label(sku)
            image = media_url(sku.get("image_url"))
            if not label or not image:
                continue
            if not trusted_image_path(image, allowed):
                result.reasons.append("GALLERY_IMAGE_REJECTED")
                continue
            if label not in result.variant_options:
                result.variant_options.append(label)
            append(image, "skus", label)
        if result.images and not result.gallery_recognized:
            result.reasons.append("OPTIONS_ONLY")
    if not result.images and not result.variant_options:
        raise LinkError("未返回可核对主副图", "EVERYINFRA_NO_GALLERY")
    if "MAIN_IMAGE_ONLY" in result.reasons:
        result.warnings.append(dict(code="MAIN_IMAGE_ONLY", message="仅取得经核实的商品主图，接口未提供可用副图。"))
    if platform == "temu":
        if "VARIANT_GALLERY_UNVERIFIED" in result.reasons:
            result.warnings.append(dict(code="VARIANT_GALLERY_UNVERIFIED", message="规格配图按供应商标签展示，每个规格的完整套图仍待核验。"))
        if "REGION_UNVERIFIED" in result.reasons:
            result.warnings.append(dict(code="REGION_UNVERIFIED", message="供应商未明确确认返回图库所属的国家站。"))
    result.reasons = list(dict.fromkeys(result.reasons))
    return result


def reserve(factory, settings, import_id, platform, site, diagnostic, detail):
    with factory.begin() as session:
        task = session.scalar(select(CloneImport).where(CloneImport.id==import_id).with_for_update())
        if not task or task.status != "running":
            raise LinkError("解析已取消", "CANCELLED")
        from backend.app.services.parser_runtime import config_for
        if not diagnostic and not config_for(session, site).enabled:
            raise LinkError("该站点已暂停", "SITE_DISABLED")
        account = session.scalar(select(OneBoundAccount).where(OneBoundAccount.id==ACCOUNT_ID).with_for_update())
        if not account:
            raise LinkError("请配置 EveryInfra API Key", "EVERYINFRA_NOT_CONFIGURED")
        key = ApiKeyCipher(settings.secret_key_path).decrypt(account.credentials)
        records = select(OneBoundCall).where(OneBoundCall.account_id==ACCOUNT_ID)
        task_calls = records.where(OneBoundCall.import_id == import_id)
        if platform == "walmart":
            task_calls = task_calls.where(OneBoundCall.provider_action == detail.action)
        previous = session.scalar(task_calls.order_by(OneBoundCall.created_at.desc()).limit(1))
        if previous:
            if previous.gallery_json:
                return previous.id, key, previous.remote_job_id, previous.gallery_json
            if previous.remote_job_id and previous.status in {"reserved", "pending"}:
                now = utcnow()
                active = session.scalar(select(func.count()).select_from(records.where(
                    OneBoundCall.id != previous.id,
                    OneBoundCall.status == "reserved",
                    OneBoundCall.reserved_at >= now - timedelta(seconds=WAIT_SECONDS + 60),
                ).subquery()))
                if active >= account.concurrency:
                    return None
                previous.status = "reserved"
                previous.reserved_at = now
                return previous.id, key, previous.remote_job_id, None
            approval = json.loads(task.metadata_json).get("service_retry") or {}
            approved_retry = previous.status == "free" and previous.confirmed_mills == 0 and approval.get("call_id") == previous.id
            if previous.status != "free" or ((previous.remote_job_id or approval) and not approved_retry):
                raise LinkError("上一次调用需要先对账", "EVERYINFRA_UNKNOWN")
            if approved_retry and utcnow() < datetime.fromisoformat(approval["not_before"]):
                return None
        now = utcnow()
        recent = session.scalar(select(func.count()).select_from(records.where(OneBoundCall.created_at>=now-timedelta(minutes=1)).subquery()))
        active = session.scalar(select(func.count()).select_from(records.where(OneBoundCall.status=="reserved", OneBoundCall.reserved_at>=now-timedelta(seconds=WAIT_SECONDS+60)).subquery()))
        if recent >= account.requests_per_minute or active >= account.concurrency:
            return None
        price = json.loads(account.pricing_json).get(platform, detail.microdollars)
        day = now.astimezone(timezone(timedelta(hours=8))).replace(hour=0,minute=0,second=0,microsecond=0)
        spent = session.scalar(select(func.sum(func.coalesce(OneBoundCall.confirmed_mills,OneBoundCall.estimated_mills))).where(
            OneBoundCall.account_id==ACCOUNT_ID,OneBoundCall.created_at>=day,OneBoundCall.status!="free")) or 0
        if not account.daily_budget_mills or spent + price > account.daily_budget_mills:
            raise LinkError("EveryInfra 日预算不足", "EVERYINFRA_BUDGET")
        if account.balance_mills is not None and account.balance_mills < price:
            raise LinkError("EveryInfra 余额不足", "EVERYINFRA_BALANCE")
        call = OneBoundCall(import_id=import_id,account_id=ACCOUNT_ID,site=site,estimated_mills=price,provider_action=detail.action)
        session.add(call)
        session.flush()
        return call.id,key,None,None


async def import_gallery(factory, settings, url, import_id, diagnostic, budget, stage):
    platform=platform_for_url(url)
    expected=product_id(url)
    if not expected or platform not in DETAILS:
        raise LinkError("未识别商品链接", "NOT_PRODUCT")
    if platform != "temu" and china_variant_requested(url):
        raise LinkError("供应商未证明当前规格图库", "VARIANT_UNCONFIRMED")
    try:
        return await import_detail(factory, settings, url, import_id, diagnostic, budget, stage, platform, expected, DETAILS[platform])
    except LinkError as exc:
        if platform != "walmart" or exc.code != "EVERYINFRA_NO_GALLERY":
            raise
        stage("walmart_main_fallback", reason=exc.code)
        return await import_detail(factory, settings, url, import_id, diagnostic, budget, stage, platform, expected, WALMART_MAIN_DETAIL)


async def import_detail(factory, settings, url, import_id, diagnostic, budget, stage, platform, expected, detail):
    deadline=asyncio.get_running_loop().time()+QUEUE_SECONDS
    while True:
        reservation=reserve(factory,settings,import_id,platform,site_for(url),diagnostic,detail)
        if reservation:
            break
        if asyncio.get_running_loop().time()>deadline:
            raise LinkError("EveryInfra 队列繁忙", "EVERYINFRA_BUSY")
        with budget.queue():
            await asyncio.sleep(.5)
    call_id,key,job_id,saved=reservation
    if saved:
        stage("everyinfra_response_reuse", call_id=call_id, action=detail.action)
        cached = json.loads(saved)
        if cached.get("error_code") == "EVERYINFRA_NO_GALLERY":
            raise LinkError("未返回可核对主副图", cached["error_code"])
        return ProductResult(**cached)
    try:
        return await fetch_gallery(factory, key, call_id, job_id, platform, expected, url, import_id, stage, detail)
    finally:
        with factory.begin() as session:
            call = session.get(OneBoundCall, call_id)
            if call and call.status == "reserved":
                call.status = "pending" if call.remote_job_id else "unknown"


async def fetch_gallery(factory, key, call_id, job_id, platform, expected, url, import_id, stage, detail):
    stage("everyinfra", status="started", call_id=call_id, action=detail.action)
    value={"item_id":expected,"urls":[expected]}.get(detail.parameter,url)
    if not job_id:
        params = {detail.parameter: value}
        if platform == "shopee":
            params["country"] = site_for(url).split("_", 1)[1]
        data = dict(platform=detail.platform, action=detail.action, params=params)
        if detail.asynchronous:
            data["mode"]="async"
        status,body=await api(key,"/api/v1/social",data,idempotency_key=call_id)
        remote=body.get("job_id")
        if remote is not None and IDENTIFIER.fullmatch(str(remote)):
            job_id=str(remote)
            with factory.begin() as session:
                call = session.get(OneBoundCall, call_id)
                call.remote_job_id = job_id
                submitted_request = body.get("request_id") or body.get("id")
                if isinstance(submitted_request, str) and submitted_request.startswith("req_") and IDENTIFIER.fullmatch(submitted_request):
                    call.remote_request_id = submitted_request
                record_billing(session, call, body.get("billing") or {})
    if job_id:
        deadline=asyncio.get_running_loop().time()+WAIT_SECONDS
        while True:
            with factory() as session:
                if session.get(CloneImport,import_id).status!="running":
                    raise LinkError("解析已取消", "CANCELLED")
            if asyncio.get_running_loop().time()>deadline:
                raise LinkError("EveryInfra 任务仍在处理，可继续查询", "EVERYINFRA_PENDING")
            try:
                status,body=await api(key,f"/api/v1/jobs/{job_id}")
                if body.get("status") in {"succeeded","failed","cancelled","completed"} or status in {401,403,404}:
                    break
            except LinkError:
                pass
            await asyncio.sleep(3)
    result_payload=body.get("result")
    if not isinstance(result_payload,dict):
        result_payload=body
    billing = result_payload.get("billing") or body.get("billing") or {}
    provider_error = body.get("error") or result_payload.get("error")
    provider_error = provider_error if isinstance(provider_error, dict) else {}
    provider_retry_after = provider_error.get("retry_after")
    retry_after = min(180, provider_retry_after) if type(provider_retry_after) is int and provider_retry_after > 0 else 0
    if body.get("refund_state") == "refunded" or (
        not job_id and recorded_charge(billing) is None and status in {401, 402, 403, 422, 429}
    ):
        billing = {**billing, "charged": False}
    items = result_payload.get("results")
    item = items[0] if isinstance(items, list) and len(items) == 1 else items
    empty_result = items is None or items == {} or items == [] or isinstance(items, list) and len(items) == 1 and items[0] in (None, {})
    gallery_field = detail.gallery_field
    supplied_gallery = item.get(gallery_field) if isinstance(item, dict) else None
    result = None
    error = None
    if status >= 400 or body.get("status") in {"failed", "cancelled"}:
        service_error = body.get("status") != "cancelled" and provider_error.get("retryable") is not False and (
            provider_error.get("fault") == "service" or (provider_error.get("fault") is None and 500 <= status < 600)
        )
        error = LinkError("EveryInfra 服务暂时异常", SERVICE_ERROR) if service_error else LinkError("EveryInfra 返回失败", f"EVERYINFRA_HTTP_{status}")
    else:
        try:
            result = gallery(result_payload, url, detail)
        except LinkError as exc:
            error = exc
    with factory.begin() as session:
        call = session.get(OneBoundCall, call_id)
        request_id = result_payload.get("request_id") or result_payload.get("id")
        if request_id is not None and IDENTIFIER.fullmatch(str(request_id)):
            call.remote_request_id = str(request_id)
        if (recorded_charge(billing) is None and provider_error.get("charged") is False
                and call.confirmed_mills in {None, 0} and body.get("billing_state") != "charged"
                and body.get("refund_state") in {None, "not_applicable"}):
            billing = {**billing, "charged": False}
        record_billing(session, call, billing)
        billed = call.confirmed_mills
        call.status = "free" if billed == 0 else "confirmed" if billed is not None else "unknown"
        if result is not None:
            call.gallery_json = json.dumps(asdict(result), ensure_ascii=False)
        elif platform == "walmart" and error and error.code == "EVERYINFRA_NO_GALLERY":
            call.gallery_json = NO_GALLERY_RECEIPT
    stage("everyinfra_response", status="failed" if error else "succeeded",
          http_status=status, provider_status=body.get("status"), action=detail.action, gallery_field=gallery_field,
          call_id=call_id, retry_after=retry_after,
          empty_result=empty_result,
          supplied_gallery_count=len(supplied_gallery) if isinstance(supplied_gallery, list) else int(bool(supplied_gallery) and gallery_field == "image_url"),
          result_code=error.code if error else None, charged_microdollars=billed)
    if error:
        raise error
    return result
