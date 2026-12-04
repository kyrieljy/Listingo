from __future__ import annotations
import json
from sqlalchemy import select
from backend.app.models import Asset, CloneImport, GenerationItem, GenerationJob, PromptVersion
from backend.app.schemas import AssetOut
from backend.app.services.clone_contract import CloneCreate
from backend.app.services.runtime_cache import active_prompt_version_id, active_workflow_version_id
from backend.app.services.job_creation import _ensure_text_safe, TaskCreationError, _ensure_provider_reference_capacity
from backend.app.services.provider_routing import cached_provider_by_code, route_provider_codes
from backend.app.services.jobs import _enabled_provider, _enabled_provider_by_code


def clone_readiness(session):
    prompts = {code:active_prompt_version_id(session,code) for code in
               ("clone-style","clone-faithful","content-safety-review")}
    from backend.app.services.clone_jobs import template_resolution
    resolutions = {}
    for key in ("clone-style", "clone-faithful"):
        version = session.get(PromptVersion, prompts[key]) if prompts[key] else None
        if version:
            resolutions[key] = template_resolution(version.content)
    workflow = active_workflow_version_id(session,"product-suite-v1")
    try:
        llm = _enabled_provider(session,"llm","default")
        settings = json.loads(llm.config_json or "{}")
        visual = {"code": llm.code, "model": llm.model_name, "ready": settings.get("supports_vision") is True}
        if settings.get("supports_vision") is False:
            visual["reason"] = "该配置不支持图片输入"
        elif settings.get("supports_vision") is not True:
            visual["reason"] = "模型图片输入能力待实测"
    except RuntimeError as exc:
        visual = {"ready": False, "reason": str(exc)}
    routes = {}
    for name in ("clone","clone_quality"):
        try:
            candidates = []
            for code in route_provider_codes(session,name):
                provider = cached_provider_by_code(session,code)
                if not provider:
                    continue
                config = json.loads(provider.config_json or "{}")
                reason = None
                if not provider.enabled or not provider.encrypted_api_key:
                    reason = "模型未启用或缺少 API Key"
                elif not provider.model_name.startswith("gpt-image-2.6-") or not code.endswith("-edit"):
                    reason = "模型不属于 Image 2.6 编辑路线"
                candidates.append(dict(code=code, model=provider.model_name, ready=reason is None,
                    reason=reason, max_reference_images=config.get("max_reference_images")))
            routes[name] = candidates
        except RuntimeError:
            routes[name] = []
    return dict(prompts=prompts, workflow=workflow, visual=visual, routes=routes, resolutions=resolutions)


def create_clone_job_record(session, payload: CloneCreate, *, user_id: str, admin_test: bool = False):
    imports = [session.get(CloneImport, ident) for ident in payload.import_ids]
    if any(task is None or task.user_id != user_id or task.status not in {"succeeded", "partial_failed"} for task in imports):
        raise TaskCreationError(422, "请选择已解析成功的参考链接")
    available = {ident for task in imports for ident in json.loads(task.asset_ids_json)}
    if not admin_test and not set(payload.reference_asset_ids).issubset(available): raise TaskCreationError(422, "参考图片与解析记录不匹配")
    ids = payload.reference_asset_ids + payload.product_asset_ids
    owned = session.scalars(select(Asset).where(Asset.id.in_(ids), Asset.user_id == user_id)).all()
    if len(owned) != len(set(ids)): raise TaskCreationError(422, "图片不存在或无权访问")
    selected_assets = [next(a for a in owned if a.id == ident) for ident in payload.reference_asset_ids]
    if len({a.sha256 for a in selected_assets}) != len(selected_assets):
        raise TaskCreationError(422, "参考图片内容重复，请去重后提交")
    prompt_id = active_prompt_version_id(session, "clone-" + payload.clone_mode)
    workflow_id = active_workflow_version_id(session, "product-suite-v1")
    safety_id = active_prompt_version_id(session, "content-safety-review")
    if not prompt_id or not workflow_id or not safety_id: raise TaskCreationError(409, "复刻提示词或工作流尚未初始化")
    _ensure_text_safe(payload.model_dump())
    try:
        provider=_enabled_provider(session, "llm", "default")
        if json.loads(provider.config_json or "{}").get("supports_vision") is False:
            raise RuntimeError("LLM does not accept images")
    except RuntimeError as exc:
        raise TaskCreationError(409, "爆款复刻的参考图分析暂不可用，请联系管理员在模型配置的 LLM 链路启用支持图片输入的模型并配置 API Key。") from exc
    try:
        codes = route_provider_codes(session, "clone_quality" if payload.model_preference == "quality" else "clone")
        for code in codes:
            image_provider=_enabled_provider_by_code(session,code)
            if not image_provider.enabled or not image_provider.model_name.startswith("gpt-image-2.6-") or not code.endswith("-edit"):
                raise RuntimeError("爆款复刻需要启用支持参考图的 Image 2.6 编辑模型")
        _ensure_provider_reference_capacity(session, codes, 1 + len(payload.product_asset_ids))
    except RuntimeError as exc:
        raise TaskCreationError(409, str(exc)) from exc
    params = {**payload.model_dump(), "business_type": "clone", "source_urls": [task.source_url for task in imports],
        "reference_assets": [AssetOut.model_validate(next(a for a in owned if a.id == asset_id)).model_dump(mode="json") for asset_id in payload.reference_asset_ids],
        "reference_sources": {ident: [task.source_url for task in imports if ident in json.loads(task.asset_ids_json)] for ident in payload.reference_asset_ids},
        "_prompt_versions": {"content-safety-review": safety_id,
                             "edit-rewrite": active_prompt_version_id(session, "edit-rewrite")}}
    job = GenerationJob(user_id=user_id, dry_run=False, count=len(payload.reference_asset_ids), params_json=json.dumps(params, ensure_ascii=False),
        asset_ids_json=json.dumps(ids), prompt_version_id=prompt_id, workflow_version_id=workflow_id)
    session.add(job)
    session.flush()
    for index in range(1, job.count + 1):
        session.add(GenerationItem(job_id=job.id, index=index, image_type="爆款复刻", prompt_text=""))
    session.flush()
    return job
