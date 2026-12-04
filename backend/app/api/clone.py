from __future__ import annotations

import json
import re
from datetime import timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from typing import Literal
from urllib.parse import urlsplit
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import get_session
from backend.app.models import Asset, CloneImport, GenerationItem, GenerationJob, User, utcnow
from backend.app.schemas import AssetOut, GenerationJobOut
from backend.app.services.auth import get_current_user
from backend.app.services.clone_links import LinkError, extract_link, platform_for_url
from backend.app.services.everyinfra import unbilled_service_failure
from backend.app.services.clone_jobs import run_imports
from backend.app.services.runtime_cache import active_prompt_version_id, active_workflow_version_id
from backend.app.services.job_creation import _ensure_text_safe, TaskCreationError, _ensure_provider_reference_capacity
from backend.app.services.provider_routing import route_provider_codes
from backend.app.services.jobs import _enabled_provider
from backend.app.services.subscriptions import BEANS_PER_IMAGE, reserve_beans
from backend.app.core.storage.base import StorageUnavailableError
from backend.app.api.public import load_job, serialize_job, visible_job_payload, _fail_closed_compensate, cancel_generation_job, retry_failed, ensure_job_owner

def require_clone_admin(user:User=Depends(get_current_user)):
    if user.role!="admin":
        raise HTTPException(403,"即将上线")
    return user


router = APIRouter(prefix="/api/v1/clone", tags=["clone"], dependencies=[Depends(require_clone_admin)])


CONSENT_VERSION = "2026-12-03-v1"

class ImportConsentInput(BaseModel):
    version: str
    remember: bool = False

@router.get("/import-consent")
def import_consent(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    from backend.app.models import CloneImportConsent
    row = session.get(CloneImportConsent, user.id)
    return {"version": CONSENT_VERSION, "remember": bool(row and row.version == CONSENT_VERSION and row.remember)}

@router.put("/import-consent")
def accept_import_consent(payload: ImportConsentInput, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    from backend.app.models import CloneImportConsent
    if payload.version != CONSENT_VERSION:
        raise HTTPException(409, "使用说明已更新，请重新确认")
    row = session.get(CloneImportConsent, user.id)
    if row is None:
        row = CloneImportConsent(user_id=user.id)
        session.add(row)
    row.version, row.remember, row.accepted_at = CONSENT_VERSION, payload.remember, utcnow()
    session.commit()
    return {"version": CONSENT_VERSION, "remember": row.remember}

def ensure_import_consent(session, user, version):
    from backend.app.models import CloneImportConsent
    row = session.get(CloneImportConsent, user.id)
    if not row or row.version != CONSENT_VERSION or (not row.remember and version != CONSENT_VERSION):
        raise HTTPException(409, "请先确认参考链接使用说明")

@router.get("/reference-preview/{asset_id}")
def reference_preview(asset_id: str, request: Request, original: bool = False, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    from pathlib import Path
    from io import BytesIO
    from PIL import Image, ImageOps
    from fastapi.responses import Response
    asset = session.get(Asset, asset_id)
    if not asset or asset.user_id != user.id:
        raise HTTPException(404, "参考图片不存在")
    references = session.scalars(select(CloneImport.asset_ids_json).where(
        CloneImport.user_id == user.id,
        CloneImport.asset_ids_json.contains(json.dumps(asset_id), autoescape=True),
    ))
    if not any(asset_id in json.loads(ids) for ids in references):
        raise HTTPException(404, "参考图片不存在")
    if original:
        from fastapi.responses import FileResponse
        if not Path(asset.file_path).is_file():
            raise HTTPException(404, "参考图片不存在")
        return FileResponse(asset.file_path, media_type=asset.mime_type,
                            headers={"Cache-Control": "private, max-age=600"})
    cache = request.app.state.settings.data_dir / "reference-previews"
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / f"{asset.id}-{asset.sha256[:16]}-200-v1.webp"
    try:
        if target.exists():
            data = target.read_bytes()
        else:
            with Image.open(asset.file_path) as original:
                image = ImageOps.exif_transpose(original).convert("RGBA")
                image.thumbnail((200, 200), Image.Resampling.LANCZOS)
                buffer = BytesIO()
                image.save(buffer, format="WEBP", quality=65, method=6)
                data = buffer.getvalue()
            temporary = target.with_suffix(f".{__import__('uuid').uuid4().hex}.tmp")
            temporary.write_bytes(data)
            temporary.replace(target)
    except (OSError, ValueError):
        raise HTTPException(503, "预览暂不可用") from None
    return Response(data, media_type="image/webp", headers={"Cache-Control": "private, max-age=600"})



def validate_import_input(session, url, platform):
    from backend.app.services.parser_runtime import validate_site
    from backend.app.services.parser_sites import product_id

    site, config = validate_site(session, url, platform)
    shortlink_hosts = {"m.tb.cn", "e.tb.cn", "s.click.taobao.com", "a.co", "amzn.to"}
    if not product_id(url, platform) and urlsplit(url).hostname not in shortlink_hosts:
        raise LinkError("链接未指向已知商品", "NOT_PRODUCT")
    return site, config


class ImportCreate(BaseModel):
    link: str = Field(min_length=1, max_length=4000)
    consent_version: str | None = None


class MultiImportCreate(BaseModel):
    links: str = Field(min_length=1, max_length=200000)
    entry: Literal['single','batch','prompt_test'] = 'single'
    force_refresh: bool = False
    consent_version: str | None = None


@router.post("/imports/bulk", status_code=201)
def create_multi_import(payload: MultiImportCreate, request: Request, background: BackgroundTasks, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    ensure_import_consent(session, user, payload.consent_version)
    from backend.app.services.clone_links import extract_links
    from backend.app.services.clone_jobs import run_imports
    from uuid import uuid4
    try:
        links = list(dict.fromkeys(extract_links(payload.links)))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    session.scalar(select(User).where(User.id == user.id).with_for_update())
    active = session.scalars(select(CloneImport).where(CloneImport.user_id == user.id,
        CloneImport.status.in_(["queued", "running"]))).all()
    reusable = {task.source_url: task for task in active if task.entry == payload.entry and task.origin == ("admin" if payload.entry == "prompt_test" else "user")}
    if len(active) + len(set(links) - reusable.keys()) > 1000:
        raise HTTPException(409, "等待解析的链接过多，请等待当前解析完成")
    result, tasks = [], []
    for url in links:
        try:
            platform = platform_for_url(url)
            site, config = validate_import_input(session, url, platform)
        except LinkError as exc:
            result.append(dict(id=str(uuid4()), status="failed", source_url=url, title="", assets=[], error=str(exc), error_code=exc.code))
            continue
        if url in reusable:
            result.append(import_payload(reusable[url], session))
            continue
        task = CloneImport(user_id=user.id, source_url=url, platform=platform, site=site,
                           entry=payload.entry, origin='admin' if payload.entry == 'prompt_test' else 'user', adapter_version=config.adapter_version)
        task.metadata_json=json.dumps({'force_refresh':payload.force_refresh})
        session.add(task); session.flush()
        tasks.append(task.id)
        result.append(import_payload(task, session))
    session.commit()
    background.add_task(run_imports, tasks, request.app.state.session_factory, request.app.state.settings, force_refresh=payload.force_refresh)
    return result


from backend.app.services.clone_contract import CloneCreate


def import_payload(task, session):
    ids = json.loads(task.asset_ids_json)
    metadata = json.loads(task.metadata_json)
    assets = {a.id: a for a in session.scalars(select(Asset).where(Asset.id.in_(ids))).all()} if ids else {}
    image_info = {image["asset_id"]: image for image in metadata.get("images", []) if "asset_id" in image}
    serialized = []
    for ident in ids:
        if ident not in assets:
            continue
        asset = AssetOut.model_validate(assets[ident]).model_dump()
        asset["url"] = f"/api/v1/clone/reference-preview/{ident}"
        image = image_info.get(ident, {})
        if image.get("variant_labels"):
            asset["variant_labels"] = image["variant_labels"]
            asset["variant_only"] = image.get("source_field") in {"options", "skus"}
        serialized.append(asset)
    return dict(id=task.id, status=task.status, source_url=task.source_url, title=task.title,
        site=task.site,product_id=task.product_id or task.asin,error=task.error, error_code=task.error_code, resolved_url=metadata.get('resolved_url'),warnings=metadata.get('warnings',[]),variant_options=metadata.get("variant_options"),assets=serialized,
        can_retry_unbilled=unbilled_service_failure(session, task, metadata) is not None)


def owned_import(session, task_id, user):
    task = session.get(CloneImport, task_id)
    if not task or task.user_id != user.id: raise HTTPException(404, "解析任务不存在")
    return task


@router.get("/sites")
def supported_sites(request:Request,user:User=Depends(get_current_user),session:Session=Depends(get_session)):
    from backend.app.services.parser_sites import SITES
    from backend.app.services.parser_runtime import config_for
    result={}
    for key,site in SITES.items():
        if config_for(session,key).enabled:
            result.setdefault(site.platform,[]).extend(site.domains)
    return {key:sorted(set(domains)) for key,domains in result.items()}



@router.post("/imports", status_code=201)
def create_import(payload: ImportCreate, request: Request, background: BackgroundTasks, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    ensure_import_consent(session, user, payload.consent_version)
    try:
        url = extract_link(payload.link)
        platform = platform_for_url(url)
        site, config = validate_import_input(session, url, platform)
    except (LinkError, ValueError) as exc:
        raise HTTPException(422, dict(code=getattr(exc, "code", "INVALID_URL"), message=str(exc)))
    session.scalar(select(User).where(User.id == user.id).with_for_update())
    active = session.scalar(select(CloneImport).where(CloneImport.user_id == user.id, CloneImport.status.in_(["queued", "running"])))
    if active: raise HTTPException(409, "已有商品链接正在解析，请稍候")
    task = CloneImport(user_id=user.id, source_url=url, platform=platform, site=site,
                       adapter_version=config.adapter_version)
    session.add(task)
    session.commit()
    background.add_task(run_imports, [task.id], request.app.state.session_factory, request.app.state.settings)
    return import_payload(task, session)


@router.get("/imports/{task_id}")
def get_import(task_id: str, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return import_payload(owned_import(session, task_id, user), session)


@router.post('/imports/{task_id}/cancel')
def cancel_import(task_id:str,user:User=Depends(get_current_user),session:Session=Depends(get_session)):
    task=session.scalar(select(CloneImport).where(CloneImport.id==task_id,CloneImport.user_id==user.id).with_for_update())
    if task is None:raise HTTPException(404,"解析任务不存在")
    if task.status in ('queued','running'):
        task.status='cancelled';task.completed_at=utcnow();session.commit()
    return import_payload(task,session)


def queue_retry(task,session,request,background,force_refresh=False,*,require_unbilled=False):
    from backend.app.services.parser_runtime import validate_site
    from backend.app.services.clone_jobs import run_imports
    fresh=session.scalar(select(CloneImport).where(CloneImport.id==task.id).with_for_update().execution_options(populate_existing=True))
    if fresh.status in {'queued','running'}:raise HTTPException(409,'解析正在进行，请勿重复重试')
    metadata = json.loads(fresh.metadata_json)
    metadata.pop('service_retry', None)
    if require_unbilled:
        call = unbilled_service_failure(session, fresh, metadata)
        if call is None:
            raise HTTPException(409, '这条记录当前不符合免扣费故障重试条件')
        response = next(stage for stage in reversed(metadata['stages']) if stage.get('stage') == 'everyinfra_response')
        completed = fresh.completed_at or utcnow()
        if completed.tzinfo is None:
            completed = completed.replace(tzinfo=timezone.utc)
        metadata['service_retry'] = {'call_id': call.id, 'not_before': (completed + timedelta(seconds=response.get('retry_after', 0))).isoformat()}
    try:validate_site(session,fresh.source_url,fresh.platform,diagnostic=fresh.entry=='everyinfra_test' or (fresh.entry=='diagnostic' and fresh.platform!='amazon'))
    except LinkError as exc:raise HTTPException(409,dict(code=exc.code,message=str(exc)))
    fresh.status='queued';fresh.completed_at=None;fresh.error=fresh.error_code=None
    fresh.metadata_json=json.dumps({**metadata,'force_refresh':force_refresh})
    session.commit();background.add_task(run_imports,[fresh.id],request.app.state.session_factory,request.app.state.settings,force_refresh=force_refresh)
    return import_payload(fresh,session)


class Selection(BaseModel):
    import_ids:list[str]=Field(max_length=1000)
    selected_ids:list[str]=Field(default_factory=list)


@router.post('/imports/selection')
def selection(payload:Selection,user:User=Depends(get_current_user),session:Session=Depends(get_session)):
    tasks=[owned_import(session,ident,user) for ident in payload.import_ids]
    allowed={ident for task in tasks for ident in json.loads(task.asset_ids_json)}
    if not set(payload.selected_ids).issubset(allowed):raise HTTPException(422,'参考图片与解析记录不匹配')
    for task in tasks:
        count=len(set(json.loads(task.asset_ids_json)) & set(payload.selected_ids))
        task.selected_count=count
        if count and not task.selected_at:task.selected_at=utcnow()
    session.commit();return {'ok':True}


@router.post('/imports/{task_id}/retry')
def retry_import(task_id:str,request:Request,background:BackgroundTasks,force_refresh:bool=False,user:User=Depends(get_current_user),session:Session=Depends(get_session)):
    return queue_retry(owned_import(session,task_id,user),session,request,background,force_refresh=force_refresh)


@router.post('/imports/{task_id}/retry-unbilled')
def retry_unbilled_import(task_id:str,request:Request,background:BackgroundTasks,user:User=Depends(get_current_user),session:Session=Depends(get_session)):
    return queue_retry(owned_import(session,task_id,user),session,request,background,force_refresh=True,require_unbilled=True)


@router.get("/assets", response_model=list[AssetOut])
def historical_assets(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return session.scalars(select(Asset).where(Asset.user_id == user.id, Asset.is_user_upload.is_(True))
                           .order_by(Asset.created_at.desc()).limit(60)).all()


@router.post("/jobs", response_model=GenerationJobOut, status_code=201)
async def create_clone(payload: CloneCreate, request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    from backend.app.services.clone_creation import create_clone_job_record
    from backend.app.services.sensitive_preflight import ensure_sensitive_information_safe, SensitiveInformationBlocked
    try:
        await ensure_sensitive_information_safe(session, request.app.state.runtime_state, request.app.state.settings,
            [payload.selling_points, payload.extra_requirements], asset_ids=payload.reference_asset_ids + payload.product_asset_ids, user_id=user.id)
        job = create_clone_job_record(session, payload, user_id=user.id)
    except TaskCreationError as exc:
        session.rollback()
        raise HTTPException(exc.status_code, str(exc))
    except SensitiveInformationBlocked:
        raise HTTPException(422, "包含敏感信息")
    if user.role != "admin":
        reserve_beans(session, user, amount=job.count * BEANS_PER_IMAGE, ref_type="generation_job", ref_id=job.id, description="爆款复刻")
    session.commit()
    try: request.app.state.generation_queue_scheduler.enqueue("generation", job.id)
    except StorageUnavailableError:
        _fail_closed_compensate(request.app.state.session_factory, job.id, GenerationJob, "generation_job")
        raise HTTPException(503, "后台队列暂不可用，请稍后重试")
    return visible_job_payload(serialize_job(load_job(session, job.id)), user)


def owned_clone(session, job_id, user):
    job = load_job(session, job_id)
    ensure_job_owner(user, job)
    if json.loads(job.params_json).get("business_type") != "clone": raise HTTPException(404, "复刻任务不存在")
    return job


@router.get("/jobs", response_model=list[GenerationJobOut])
def list_clones(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    from backend.app.models import BatchItem
    child_ids = select(BatchItem.generation_job_id).where(BatchItem.generation_job_id.is_not(None))
    jobs = session.scalars(select(GenerationJob).where(GenerationJob.user_id == user.id, ~GenerationJob.id.in_(child_ids)).order_by(GenerationJob.created_at.desc())).all()
    return visible_job_payload([serialize_job(job) for job in jobs if json.loads(job.params_json).get("business_type") == "clone"], user)


@router.get("/jobs/{job_id}", response_model=GenerationJobOut)
def get_clone(job_id: str, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return visible_job_payload(serialize_job(owned_clone(session, job_id, user)), user)


@router.post("/jobs/{job_id}/cancel", response_model=GenerationJobOut)
def cancel_clone(job_id: str, request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    job = owned_clone(session, job_id, user)
    job = session.scalar(select(GenerationJob).where(GenerationJob.id == job.id).with_for_update())
    request.app.state.generation_queue_scheduler.remove("generation", job.id)
    if job.status == "running":
        job.status = "cancelling"
        session.commit()
        return visible_job_payload(serialize_job(job), user)
    return visible_job_payload(serialize_job(cancel_generation_job(session, job)), user)


@router.post("/jobs/{job_id}/retry-failed", response_model=GenerationJobOut)
async def retry_clone(job_id: str, request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    job = owned_clone(session, job_id, user)
    session.scalar(select(GenerationJob).where(GenerationJob.id == job_id).with_for_update().execution_options(populate_existing=True))
    if job.status not in {"failed", "partial_failed"}: raise HTTPException(409, "请等待任务完成后重试失败图片")
    return await retry_failed(job_id, request, user, session)
