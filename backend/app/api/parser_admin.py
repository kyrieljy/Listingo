import json
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Request, Query
from pydantic import BaseModel, Field, SecretStr
from alembic.util import CommandError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from backend.app.database import get_session
from backend.app.models import CloneImport, ParserSiteConfig, ParserAttempt, ParserQualityReport, User, utcnow
from backend.app.services.parser_quality import quality_report_payload, quality_result
from backend.app.services.auth import require_admin
from backend.app.services.parser_runtime import SITES, VERSIONS, config_for, site_for
from backend.app.services.clone_links import extract_link, platform_for_url, LinkError
from backend.app.services.clone_jobs import run_imports
from backend.app.services.parser_metrics import parser_metrics
from backend.app.api.clone import import_payload
from backend.app.api.clone import queue_retry
from backend.app.services.amazon_sites import AMAZON_SITES
from backend.app.services.parser_sites import ADMIN_TRIAL_SITES, SITES as REGISTERED_SITES, versions_for
from backend.app.core.storage.base import StorageUnavailableError

def verification_for(site, *, version=None):
    from pathlib import Path
    path=Path(__file__).resolve().parents[1]/'services/product_release.json'
    names=('algorithm','regression','network','stability','quality','server')
    try:report=json.loads(path.read_text(encoding='utf-8')).get('sites',{}).get(site,{})
    except (OSError,ValueError):report={}
    if report.get('version') not in versions_for(site) or (version and report.get('version') != version):report={}
    return {name:report.get(name,'pending') for name in names}


router=APIRouter(prefix='/api/v1/admin/link-parsers',tags=['parser-admin'],dependencies=[Depends(require_admin)])


@router.get('/clone-readiness')
def clone_readiness_status(request: Request, session: Session = Depends(get_session)):
    from backend.app.main import ensure_database_ready
    from backend.app.services.clone_creation import clone_readiness

    state = request.app.state
    try:
        ensure_database_ready(state.engine)
        database = True
    except (RuntimeError, SQLAlchemyError, CommandError):
        database = False
    redis = state.settings.storage_backend == 'redis'
    try:
        if redis:
            state.runtime_state.storage.ping()
    except StorageUnavailableError:
        redis = False
    scheduler = state.generation_queue_scheduler
    background_tasks = state.background_tasks
    runtime = dict(
        database=database,
        redis=redis,
        worker_owner=state.settings.background_workers_enabled,
        workers_running=scheduler.workers_running and bool(background_tasks) and all(
            not task.done() for task in background_tasks
        ),
    )
    if not database:
        return dict(visual={'ready': False}, routes={}, prompts={}, resolutions={}, workflow=None, runtime=runtime)
    return {**clone_readiness(session), 'runtime': runtime}


class SiteUpdate(BaseModel):
    enabled:bool
    adapter_version:str='amazon-us-v1'
    concurrency:int=Field(default=3,ge=1,le=3)
    timeout_seconds:int=Field(default=60,ge=15,le=120)


class Diagnose(BaseModel):
    link:str=Field(min_length=1,max_length=4000)


class SupplierKey(BaseModel):
    key: SecretStr


class AccountPolicy(BaseModel):
    concurrency:int=Field(ge=1,le=3)
    requests_per_minute:int=Field(ge=1,le=600)
    daily_budget_microdollars:int=Field(ge=0,le=2_000_000_000)
    warning_microdollars:int=Field(default=0,ge=0,le=2_000_000_000)
    pricing:dict[str,int]=Field(default_factory=dict)


@router.get('/everyinfra')
def everyinfra_status(session:Session=Depends(get_session)):
    from backend.app.models import OneBoundAccount
    from backend.app.services.everyinfra import ACCOUNT_ID
    from backend.app.services.everyinfra_catalog import DETAILS
    account=session.get(OneBoundAccount,ACCOUNT_ID)
    return dict(configured=account is not None, concurrency=account.concurrency if account else 1,
                requests_per_minute=account.requests_per_minute if account else 60,
                daily_budget_microdollars=account.daily_budget_mills if account else 0,
                warning_microdollars=account.warning_mills if account else 0,
                balance_microdollars=account.balance_mills if account else None,
                pricing=json.loads(account.pricing_json) if account else {},
                catalog={platform:dict(action=detail.action,microdollars=detail.microdollars) for platform,detail in DETAILS.items()})


@router.put('/everyinfra')
def everyinfra_config(payload:SupplierKey,request:Request,session:Session=Depends(get_session)):
    from backend.app.models import OneBoundAccount
    from backend.app.services.everyinfra import ACCOUNT_ID, TOKEN
    key=payload.key.get_secret_value().strip()
    if not TOKEN.fullmatch(key):
        raise HTTPException(422,"请填写有效的 API Key")
    account=session.get(OneBoundAccount,ACCOUNT_ID)
    encrypted=request.app.state.cipher.encrypt(key)
    if account:
        account.credentials=encrypted
        account.balance_mills=None
    else:
        session.add(OneBoundAccount(id=ACCOUNT_ID,credentials=encrypted,daily_budget_mills=0 if request.app.state.settings.production else 250000))
    session.commit()
    return {"configured":True}


@router.put('/everyinfra/policy')
def save_policy(payload:AccountPolicy,session:Session=Depends(get_session)):
    from backend.app.models import OneBoundAccount
    from backend.app.services.everyinfra import ACCOUNT_ID
    from backend.app.services.everyinfra_catalog import DETAILS
    row=session.get(OneBoundAccount,ACCOUNT_ID)
    if not row:raise HTTPException(409,'请先保存 API Key')
    if any(k not in DETAILS or not 0<v<=2_000_000_000 for k,v in payload.pricing.items()):
        raise HTTPException(422,'接口报价无效')
    row.pricing_json=json.dumps(payload.pricing)
    row.concurrency=payload.concurrency
    row.requests_per_minute=payload.requests_per_minute
    row.daily_budget_mills=payload.daily_budget_microdollars
    row.warning_mills=payload.warning_microdollars
    session.commit()
    return {'ok':True}


@router.post('/everyinfra/test')
async def test_connection(request:Request,session:Session=Depends(get_session)):
    from backend.app.models import OneBoundAccount
    from backend.app.services.everyinfra import ACCOUNT_ID,account_status
    account=session.get(OneBoundAccount,ACCOUNT_ID)
    if not account:raise HTTPException(409,'请先保存 API Key')
    try:
        info=await account_status(request.app.state.cipher.decrypt(account.credentials))
    except LinkError as exc:
        raise HTTPException(502,dict(code=exc.code,message=str(exc))) from None
    account.balance_mills=info['balance_microdollars']
    session.commit()
    return info


class ConfirmCost(BaseModel):
    amount_units:int=Field(ge=0,le=100000000)


@router.put('/calls/{ident}/cost')
def confirm_cost(ident:str,payload:ConfirmCost,session:Session=Depends(get_session)):
    from backend.app.models import OneBoundCall
    call=session.get(OneBoundCall,ident)
    if not call:raise HTTPException(404,'调用记录不存在')
    call.confirmed_mills=payload.amount_units
    if call.status=='unknown' or call.status=='reserved' and not call.remote_job_id:
        call.status='confirmed' if payload.amount_units else 'free'
    session.commit()
    return {'ok':True}


@router.post('/everyinfra/diagnose', status_code=201)
def everyinfra_diagnose(payload:Diagnose,request:Request,background:BackgroundTasks,user:User=Depends(require_admin),session:Session=Depends(get_session)):
    from backend.app.models import OneBoundAccount
    from backend.app.services.everyinfra import ACCOUNT_ID
    from backend.app.services.everyinfra_catalog import DETAILS
    from backend.app.services.parser_sites import product_id
    try:
        url=extract_link(payload.link)
        platform=platform_for_url(url)
    except ValueError:
        raise HTTPException(422,'无法识别商品链接') from None
    if platform not in DETAILS or not product_id(url) or site_for(url,platform) not in REGISTERED_SITES:
        raise HTTPException(422,'请填写已知站点的商品直链')
    if not session.get(OneBoundAccount,ACCOUNT_ID):
        raise HTTPException(409,'请先保存 EveryInfra API Key')
    task=CloneImport(user_id=user.id,source_url=url,platform=platform,origin='admin',entry='everyinfra_test')
    session.add(task)
    session.commit()
    background.add_task(run_imports,[task.id],request.app.state.session_factory,request.app.state.settings,force_refresh=True)
    return {'id':task.id}


@router.get('/sites')
def sites(session:Session=Depends(get_session)):
    rows=[]
    for key,label in SITES.items():
        config=config_for(session,key)
        scope = '当前商品主图、副图，不含详情／评价／推荐'
        if config.enabled and key in ADMIN_TRIAL_SITES:
            scope = '管理员试用 · 完整套图待核验，可能只返回部分图片'
        if config.enabled and key == 'walmart_us':
            scope += '。图库与主图接口分开计费，最多调用两次。'
        rows.append(dict(site=key,label=label,enabled=config.enabled,adapter_version=config.adapter_version,concurrency=config.concurrency,timeout_seconds=config.timeout_seconds,acceptance=quality_result(session,key,config.adapter_version)['status'],versions=sorted(versions_for(key)),scope=scope,platform=REGISTERED_SITES[key].platform,country=REGISTERED_SITES[key].country,verification=verification_for(key)))
    return rows


@router.put('/sites/{site}')
def update_site(site: str, payload: SiteUpdate, request: Request, session: Session = Depends(get_session)):
    if site not in REGISTERED_SITES or payload.adapter_version not in versions_for(site):raise HTTPException(422,'该站点或适配器版本尚未实现')
    from backend.app.services.parser_sites import PAUSED_SITES
    if payload.enabled and site in PAUSED_SITES:
        raise HTTPException(409, '该站点已暂停开放')
    from backend.app.services.everyinfra_catalog import DETAILS
    if payload.enabled and request.app.state.settings.production:
        evidence = verification_for(site, version=payload.adapter_version)
        accepted = quality_result(session, site, payload.adapter_version)['status'] == '已验收'
        if not all(value == 'passed' for value in evidence.values()) or not accepted:
            raise HTTPException(409, '该站点尚未通过目标服务器和人工图库验收，可使用管理员诊断')
    if payload.enabled and site not in AMAZON_SITES and (
        REGISTERED_SITES[site].platform not in DETAILS
        or (site not in ADMIN_TRIAL_SITES and verification_for(site)['network'] != 'passed')
    ):
        raise HTTPException(409, '该站点尚未通过管理员联网验收，可使用管理员诊断')
    config=session.get(ParserSiteConfig,site)
    if not config:config=ParserSiteConfig(site=site);session.add(config)
    for key,value in payload.model_dump().items():setattr(config,key,value)
    session.commit();return {'ok':True}


@router.post('/diagnose',status_code=201)
def diagnose(payload:Diagnose,request:Request,background:BackgroundTasks,user:User=Depends(require_admin),session:Session=Depends(get_session)):
    try:url=extract_link(payload.link);platform=platform_for_url(url)
    except ValueError as exc:raise HTTPException(422,str(exc))
    site=site_for(url,platform)
    if site not in REGISTERED_SITES:raise HTTPException(422,'无法确认国家站或站点未实现')
    task=CloneImport(user_id=user.id,source_url=url,platform=platform,origin='admin',entry='diagnostic',adapter_version=config_for(session,site).adapter_version)
    session.add(task);session.commit();background.add_task(run_imports,[task.id],request.app.state.session_factory,request.app.state.settings,force_refresh=True)
    return {'id':task.id}


@router.get('/records')
def records(platform:str|None=None,site:str|None=None,asin:str|None=None,version:str|None=None,status:str|None=None,error_code:str|None=None,page:int=Query(1,ge=1),product_id:str|None=None,session:Session=Depends(get_session)):
    query=select(CloneImport)
    for column,value in [(CloneImport.platform,platform),(CloneImport.asin,asin),(CloneImport.adapter_version,version),(CloneImport.status,status),(CloneImport.error_code,error_code)]:
        if value:query=query.where(column==value)
    if product_id:query=query.where(CloneImport.product_id==product_id)
    if site in AMAZON_SITES:query=query.where(CloneImport.platform=='amazon',CloneImport.adapter_version.in_(versions_for(site)))
    elif site:
        query=query.where(CloneImport.site==site)
    rows=session.scalars(query.order_by(CloneImport.created_at.desc()).offset((page-1)*50).limit(51)).all()
    return dict(items=[dict(id=t.id,platform=t.platform,site=t.site or site_for(t.source_url,t.platform),product_id=t.product_id or t.asin,asin=t.asin,status=t.status,origin=t.origin,entry=t.entry,adapter_version=t.adapter_version,error_code=t.error_code,created_at=t.created_at,image_count=len(json.loads(t.asset_ids_json))) for t in rows[:50]],has_more=len(rows)>50)


@router.get('/records/{ident}')
def record(ident:str,session:Session=Depends(get_session)):
    task=session.get(CloneImport,ident)
    if not task:raise HTTPException(404,'解析记录不存在')
    attempts=session.scalars(select(ParserAttempt).where(ParserAttempt.import_id==ident).order_by(ParserAttempt.number)).all()
    from backend.app.models import OneBoundCall
    calls=session.scalars(select(OneBoundCall).where(OneBoundCall.import_id==ident)).all()
    return {**import_payload(task,session),'calls':[dict(id=c.id,status=c.status,provider='EveryInfra' if c.account_id==3 else '万邦',currency='USD' if c.account_id==3 else 'CNY',action=c.provider_action,units_per_currency=1000000 if c.account_id==3 else 1000,estimated_mills=c.estimated_mills,confirmed_amount=c.confirmed_mills,remote_job_id=c.remote_job_id,remote_request_id=c.remote_request_id) for c in calls],'origin':task.origin,'entry':task.entry,'asin':task.asin,'adapter_version':task.adapter_version,'metadata':json.loads(task.metadata_json),'attempts':[dict(number=a.number,status=a.status,image_count=a.image_count,error_code=a.error_code,duration_ms=a.duration_ms,queue_ms=a.queue_ms,stages=json.loads(a.stages_json),result=json.loads(a.result_json)) for a in attempts]}


@router.get('/metrics')
def metrics(start:datetime|None=None,end:datetime|None=None,site:str|None=None,version:str|None=None,entry:str|None=None,include_tests:bool=False,platform:str|None=None,session:Session=Depends(get_session)):
    if start and end and start>=end:raise HTTPException(422,'结束时间必须晚于开始时间')
    return parser_metrics(session,start=start,end=end,site=site,version=version,entry=entry,include_tests=include_tests,platform=platform)


@router.post('/records/{ident}/retry')
def retry_record(ident:str,request:Request,background:BackgroundTasks,session:Session=Depends(get_session)):
    task=session.get(CloneImport,ident)
    if not task:raise HTTPException(404,'解析记录不存在')
    return queue_retry(task,session,request,background,force_refresh=True)


class QualityUpload(BaseModel):
    site:str='amazon_us'
    adapter_version:str
    sample_count:int=Field(ge=0)
    categories:int=Field(ge=0)
    golden_total:int=Field(ge=0)
    golden_passed:int=Field(ge=0)
    runs:int=Field(ge=0)
    successful_runs:int=Field(ge=0)
    dates:list[str]
    precision:float=Field(ge=0,le=1)
    gallery_recall:float=Field(ge=0,le=1)
    wrong_product_images:int=Field(ge=0)
    p95_ms:float=Field(ge=0)
    human_reviewed:bool
    linux_chromium:bool=False
    all_samples_three_runs_two_dates:bool=False


@router.post('/quality')
def upload_quality(payload:QualityUpload,user:User=Depends(require_admin),session:Session=Depends(get_session)):
    if payload.adapter_version not in versions_for(payload.site):raise HTTPException(422,'未知或与国家站不匹配的适配器版本')
    try:dates={datetime.fromisoformat(value).date() for value in payload.dates}
    except ValueError:raise HTTPException(422,'报告日期格式不正确')
    if payload.successful_runs>payload.runs or payload.golden_passed>payload.golden_total:raise HTTPException(422,'报告计数不一致')
    passed=payload.human_reviewed and payload.linux_chromium and payload.all_samples_three_runs_two_dates and payload.sample_count>=30 and payload.categories>=5 and payload.golden_total>=30 and payload.golden_passed==payload.golden_total and payload.runs>=90 and len(dates)>=2 and payload.successful_runs/payload.runs>=.95 and payload.precision>=.99 and payload.gallery_recall==1 and payload.wrong_product_images==0 and payload.p95_ms<=60000
    if session.get_bind().dialect.name == "postgresql":
        session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(
            f"parser-quality:{payload.site}:{payload.adapter_version}", 0))))
    previous = session.scalar(select(func.max(ParserQualityReport.created_at)).where(
        ParserQualityReport.site == payload.site, ParserQualityReport.adapter_version == payload.adapter_version))
    created_at = utcnow()
    if previous is not None:
        previous = previous if previous.tzinfo else previous.replace(tzinfo=timezone.utc)
        created_at = max(created_at, previous + timedelta(microseconds=1))
    row = ParserQualityReport(site=payload.site, adapter_version=payload.adapter_version,
        reviewed_by=user.id, passed=passed, report_json=payload.model_dump_json(), created_at=created_at)
    session.add(row)
    session.commit()
    return quality_report_payload(row)
