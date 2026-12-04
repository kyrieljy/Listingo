from datetime import datetime, timedelta, timezone
import json
import math
from sqlalchemy import select
from backend.app.models import CloneImport, ParserAttempt, GenerationJob


def percentile(values, fraction):
    if not values:return None
    values=sorted(values);return round(values[max(0,math.ceil(len(values)*fraction)-1)],2)


def parser_metrics(session, *, start=None, end=None, version=None, entry=None, include_tests=False, site=None, platform=None):
    end=end or datetime.now(timezone.utc);start=start or end-timedelta(days=7)
    query=select(CloneImport).where(CloneImport.created_at>=start,CloneImport.created_at<end)
    if not include_tests:query=query.where(CloneImport.origin=='user')
    if platform:query=query.where(CloneImport.platform==platform)
    if version:query=query.where(CloneImport.adapter_version==version)
    if entry:query=query.where(CloneImport.entry==entry)
    if site:
        from backend.app.services.parser_sites import SITES
        registered=SITES.get(site)
        if registered:query=query.where(CloneImport.platform==registered.platform)
    tasks=session.scalars(query).all();ids=[t.id for t in tasks]
    if site:
        from backend.app.services.parser_runtime import site_for
        tasks=[t for t in tasks if (t.site or site_for(t.source_url,t.platform))==site];ids=[t.id for t in tasks]
    attempts=session.scalars(select(ParserAttempt).where(ParserAttempt.import_id.in_(ids)).order_by(ParserAttempt.number)).all() if ids else []
    by_task={}
    for attempt in attempts:by_task.setdefault(attempt.import_id,[]).append(attempt)
    closed=[t for t in tasks if t.completed_at and t.status in {'succeeded','partial_failed','failed'}]
    available=[t for t in closed if json.loads(t.asset_ids_json)]
    first_cohort=[t for t in closed if not version or by_task.get(t.id) and by_task[t.id][0].adapter_version==version]
    first=sum(bool(by_task.get(t.id)) and by_task[t.id][0].image_count>0 for t in first_cohort)
    failed={};durations=[];queues=[];end_to_end=[];stage_values={};browser=0;cache_hits=0;download_candidates=download_failed=0
    for t in closed:
        if t.error_code:failed[t.error_code]=failed.get(t.error_code,0)+1
        rows=by_task.get(t.id,[])
        if not rows:continue
        latest=rows[-1];durations.append(latest.duration_ms);queues.append(latest.queue_ms)
        end_to_end.append(latest.duration_ms+latest.queue_ms)
        stages=json.loads(latest.stages_json)
        browser+=any(s['stage']=='browser' for s in stages)
        cache_hits+=any(s['stage']=='cache' for s in stages)
        for s in stages:
            if 'duration_ms' in s:stage_values.setdefault(s['stage'],[]).append(s['duration_ms'])
            if s['stage']=='download':download_candidates+=s.get('candidate_count',0);download_failed+=s.get('failed_count',0)
    n=len(closed)
    ratio=lambda value:round(value/n*100,2) if n else None
    cutoff=datetime.now(timezone.utc)-timedelta(minutes=15)
    recent=[t for t in closed if (t.completed_at.replace(tzinfo=timezone.utc) if t.completed_at.tzinfo is None else t.completed_at)>=cutoff]
    alerts=[]
    if len(recent)>=20 and sum(bool(json.loads(t.asset_ids_json)) for t in recent)/len(recent)<.8:
        alerts.append('最近15分钟解析可用率低于80%（至少20条已结束请求）')
    ordered=sorted(closed,key=lambda t:t.completed_at.replace(tzinfo=timezone.utc) if t.completed_at.tzinfo is None else t.completed_at,reverse=True)
    if len(ordered)>=5 and all(t.error_code=='STRUCTURE_UNRECOGNIZED' for t in ordered[:5]):alerts.append('连续5次结构识别失败')
    parsed_ids={t.id for t in tasks if json.loads(t.asset_ids_json)}
    jobs=session.scalars(select(GenerationJob).where(GenerationJob.created_at>=start,GenerationJob.created_at<end)).all()
    submitted=set();selected=0;generated_users=set()
    for job in jobs:
        params=json.loads(job.params_json)
        if params.get('business_type')!='clone':continue
        linked=set(params.get('import_ids') or [params.get('import_id')]) & parsed_ids
        if linked:submitted|=linked;selected+=len(params.get('reference_asset_ids',[]));generated_users.add(job.user_id)
    from backend.app.services.parser_quality import quality_result
    from backend.app.models import OneBoundAccount, OneBoundCall
    for account in session.scalars(select(OneBoundAccount)).all():
        if account.balance_mills is not None and account.balance_mills<=account.warning_mills:
            if account.id==3:alerts.append('EveryInfra 账户余额达到预警阈值')
    billing=select(OneBoundCall).join(CloneImport,CloneImport.id==OneBoundCall.import_id).where(OneBoundCall.created_at>=start,OneBoundCall.created_at<end)
    if platform:billing=billing.where(CloneImport.platform==platform)
    if site:billing=billing.where(OneBoundCall.site==site)
    if version:billing=billing.where(CloneImport.adapter_version==version)
    if entry:billing=billing.where(CloneImport.entry==entry)
    calls=session.scalars(billing).all()
    current=[c for c in calls if c.account_id==3]
    legacy=[c for c in calls if c.account_id!=3]
    costs=dict(calls=len(calls),everyinfra_calls=len(current),
               estimated_usd=sum(c.estimated_mills for c in current if c.status!='free')/1000000,
               confirmed_usd=sum(c.confirmed_mills or 0 for c in current if c.status=='confirmed')/1000000,
               estimated_yuan=sum(c.estimated_mills for c in legacy if c.status!='free')/1000,
               confirmed_yuan=sum(c.confirmed_mills or 0 for c in legacy)/1000,unreconciled=sum(c.confirmed_mills is None or c.status in {'reserved','pending'} for c in calls))
    called_ids={c.import_id for c in calls}
    amazon_live=[t for t in closed if t.platform=='amazon' and not json.loads(t.metadata_json).get('cache_source_import_id')]
    costs['amazon_fallback_rate']=round(100*sum(t.id in called_ids for t in amazon_live)/len(amazon_live),2) if amazon_live else None
    costs['api_returned_gallery']=sum(json.loads(c.gallery_json or '{}').get('gallery_recognized') is True
                                      for c in current)
    costs['everyinfra_gallery_rate']=round(100*costs['api_returned_gallery']/len(current),2) if current else None
    costs['web_success_rate']=round(100*sum(t.id not in called_ids and bool(json.loads(t.asset_ids_json)) for t in amazon_live)/len(amazon_live),2) if amazon_live else None
    complete_ids = {task.id for task in closed if task.status == "succeeded" and task.id in parsed_ids}
    complete_paid = {call.import_id for call in current if call.import_id in complete_ids}
    cohort_calls = [call for call in current if call.import_id in ids]
    costs["cost_per_usable_usd"] = round(sum(call.estimated_mills for call in cohort_calls
        if call.status != "free") / 1_000_000 / len(complete_paid), 6) if complete_paid else None
    costs["confirmed_cost_per_complete_usd"] = round(sum(call.confirmed_mills or 0 for call in cohort_calls if call.status == "confirmed")
        / 1_000_000 / len(complete_paid), 6) if complete_paid else None
    return dict(window=dict(start=start.isoformat(),end=end.isoformat()),counts=dict(accepted=len(tasks),closed=n,queued=sum(t.status=='queued' for t in tasks),running=sum(t.status=='running' for t in tasks),complete=sum(t.status=='succeeded' for t in closed),failed=sum(t.status=='failed' for t in closed),first_closed=len(first_cohort),available=len(available),first_available=first,partial=sum(t.status=='partial_failed' for t in closed),cache_hits=cache_hits),
        first_usable_rate=round(first/len(first_cohort)*100,2) if first_cohort else None,final_usable_rate=ratio(len(available)),partial_rate=ratio(sum(t.status=='partial_failed' for t in closed)),
        duration_ms=dict(p50=percentile(durations,.5),p95=percentile(durations,.95)),queue_ms=dict(p50=percentile(queues,.5),p95=percentile(queues,.95)),
        end_to_end_ms=dict(p50=percentile(end_to_end,.5),p95=percentile(end_to_end,.95)),
        stages={k:dict(p50=percentile(v,.5),p95=percentile(v,.95)) for k,v in stage_values.items()},browser_fallback_rate=ratio(browser),cache_hit_rate=ratio(cache_hits),download_failure_rate=round(download_failed/download_candidates*100,2) if download_candidates else None,
        failures=failed,alerts=alerts,costs=costs,quality=quality_result(session,site or 'amazon_us',version),
        funnel=dict(requests=len(tasks),usable=len(parsed_ids),selected_links=sum(t.selected_at is not None for t in tasks),submitted_links=len(submitted),users=len({t.user_id for t in tasks}),generated_users=len(generated_users),selected_images=selected),
        definitions=dict(denominator='已受理且已结束的逻辑请求；含失效商品及访问受限；排除格式校验拒绝、运行中、管理员测试和探测',first='每个逻辑请求第一次尝试是否获得有效商品图，重试不改写首次结果',final='同一逻辑请求最终是否获得有效商品图，部分结果另计，不能等同图库完整'))
