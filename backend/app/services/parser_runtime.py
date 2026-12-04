from __future__ import annotations
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
import json
from hashlib import sha256
import time
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import UploadFile
from PIL import Image, ImageOps
from sqlalchemy import select, func
from starlette.datastructures import Headers
import httpx
from backend.app.models import CloneImport, ParserAttempt, ParserSiteConfig, utcnow
from backend.app.services.amazon_parser import AmazonResult, extract_amazon, asin_from_url, VERSION
from backend.app.services.amazon_browser import access_state, active_browser_state
from backend.app.services.parser_access import coordinator, cached_import, ProcessingBudget
from backend.app.services.clone_links import LinkError
from backend.app.services.storage import store_upload
from backend.app.services.amazon_sites import AMAZON_SITES
from backend.app.services.parser_sites import SITES as REGISTERED_SITES, site_for, same_site as same_country, versions_for, product_id, allowed_page_redirect
from backend.app.services.product_parser import ProductResult

VERSIONS = set().union(*(versions_for(key) for key in REGISTERED_SITES))
SITES = {key:value.label for key,value in REGISTERED_SITES.items()}


@dataclass
class Config:
    enabled: bool = False
    adapter_version: str = VERSION
    concurrency: int = 3
    timeout_seconds: int = 60


def config_for(session, site):
    from backend.app.services.parser_sites import PAUSED_SITES
    default=REGISTERED_SITES.get(site)
    config = session.get(ParserSiteConfig, site) or Config(adapter_version=default.version if default else 'unavailable')
    if site in PAUSED_SITES:
        return Config(enabled=False, adapter_version=config.adapter_version,
                      concurrency=config.concurrency, timeout_seconds=config.timeout_seconds)
    return config


def validate_site(session,url,platform,*,diagnostic=False):
    site=site_for(url,platform);config=config_for(session,site)
    if site=='amazon_other':raise LinkError('该站点解析暂未开放或已暂停','SITE_DISABLED')
    if site not in REGISTERED_SITES:raise LinkError('无法确认商品国家站或站点未实现','SITE_UNCONFIRMED')
    if not config.enabled and not diagnostic:raise LinkError('该站点解析暂未开放或已暂停','SITE_DISABLED')
    if config.adapter_version not in versions_for(site):raise LinkError('站点适配器版本不匹配','ADAPTER_UNAVAILABLE')
    return site,config


async def run_amazon_import(ident,factory,settings,fetch,render,*,force_refresh=False):
    with factory() as session:
        task=session.get(CloneImport,ident)
        if not task:return
        site=site_for(task.source_url,task.platform)
        key=(site,task.user_id,product_id(task.source_url) or task.source_url)
    # Keep the lock through the final DB commit, not only the HTTP requests.
    async with coordinator(factory,site).singleflight(key):
        from backend.app.services.parser_network import network_settings
        with network_settings(settings):await _run_amazon_import(ident,factory,settings,fetch,render,force_refresh=force_refresh)


async def _run_amazon_import(ident,factory,settings,fetch,render,*,force_refresh=False):
    variant_options = None
    stages=[];started=time.monotonic();attempt_id=None;result=None;images=[];partial=[];image_metadata=[];low_resolution_ids=[];cached_from=None;cache_fetched_at=None
    with factory() as session:
        initial=session.get(CloneImport,ident)
        site=site_for(initial.source_url,initial.platform) if initial else 'amazon_us'
    amazon=site in AMAZON_SITES
    identify=asin_from_url if amazon else product_id
    access=coordinator(factory,site)
    budget=ProcessingBudget(started)
    def stage(name,status='succeeded',**data):
        elapsed=round((time.monotonic()-started)*1000,2)
        previous=stages[-1]['elapsed_ms'] if stages else 0
        stages.append(dict(stage=name,status=status,elapsed_ms=elapsed,duration_ms=max(0,elapsed-previous),**data))
    try:
        with factory() as session:
            task=session.scalar(select(CloneImport).where(CloneImport.id==ident).with_for_update())
            if not task or task.status!='queued':return
            diagnostic=task.origin in {'admin','probe'}
            everyinfra_trial = task.entry == 'everyinfra_test' and task.origin == 'admin'
            _,config=validate_site(session,task.source_url,task.platform,diagnostic=task.entry in {'diagnostic','everyinfra_test'} or task.origin=='probe')
            version=config.adapter_version;timeout=config.timeout_seconds
            task.status='running';task.started_at=utcnow();task.completed_at=None;task.error=task.error_code=None;task.adapter_version=version
            task.site=site;task.product_id=identify(task.source_url)
            if amazon:task.asin=task.product_id
            count=session.scalar(select(func.max(ParserAttempt.number)).where(ParserAttempt.import_id==ident)) or 0
            created=task.created_at
            if created.tzinfo is None:created=created.replace(tzinfo=timezone.utc)
            attempt=ParserAttempt(import_id=ident,number=count+1,adapter_version=version,queue_ms=max(0,(utcnow()-created).total_seconds()*1000) if count==0 else 0)
            session.add(attempt);session.flush();attempt_id=attempt.id;url=task.source_url;owner=task.user_id;session.commit()

        def check_final(final):
            nonlocal site,version,access
            if same_country(url,final):return
            from backend.app.services.clone_links import platform_for_url
            original_platform=platform_for_url(url);final_platform=platform_for_url(final)
            if not amazon and {original_platform,final_platform}<={'taobao','tmall'} and allowed_page_redirect(url,final):
                requested=product_id(url);current=product_id(final)
                if not current or requested and requested!=current:raise LinkError('跳转商品编号不一致','PRODUCT_MISMATCH')
                with factory() as session:
                    final_site,final_config=validate_site(session,final,final_platform,diagnostic=diagnostic)
                site=final_site;version=final_config.adapter_version;access=coordinator(factory,site)
                stage('site_resolution',site=site,adapter_version=version)
                return
            raise LinkError('跳转到其他国家或不支持的站点','UNSUPPORTED_SITE')

        async def bounded_fetch(url,**kwargs):
            for number in range(2):
                try:return await fetch(url,**kwargs)
                except (httpx.RequestError,httpx.HTTPStatusError) as exc:
                    if isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code<500:raise
                    if number:raise
                    stage('network_retry',status='retry',reason=type(exc).__name__)

        async def browser_page(target):
            with budget.queue():await access.browser_gate.acquire()
            stage('browser_queue')
            try:
                with budget.queue():await access.wait_turn(settings.parser_page_interval_seconds)
                stage('pacing');stage('browser',status='started')
                token=active_browser_state.set(access.session(owner))
                try:doc=await render(target)
                except ImportError as exc:raise LinkError('动态解析运行时未安装','BROWSER_UNAVAILABLE') from exc
                except Exception as exc:
                    if isinstance(exc,LinkError):raise
                    code='BROWSER_UNAVAILABLE' if "Executable doesn't exist" in str(exc) else 'RENDER_TIMEOUT' if type(exc).__name__=='TimeoutError' else 'RENDER_FAILED'
                    raise LinkError('浏览器商品页解析未完成',code) from exc
                finally:active_browser_state.reset(token)
            finally:access.browser_gate.release()
            resolved=getattr(doc,'url',target)
            state=access_state(doc,resolved)
            if state!='open':raise LinkError('商品站点仍要求登录或访问验证，请稍后重试','LOGIN_REQUIRED' if state=='login' else 'VERIFICATION_REQUIRED')
            check_final(resolved)
            stage('browser',steps=getattr(doc,'access_steps',[]))
            return doc,resolved

        async def network_pipeline():
            nonlocal result
            used_browser=False
            async def page_fetch():
                with budget.queue():await access.wait_turn(settings.parser_page_interval_seconds)
                stage('pacing')
                return await bounded_fetch(url,page=True)
            try:
                if REGISTERED_SITES[site].browser_first:
                    source,final=await browser_page(url);used_browser=True;body=source.encode('utf-8')
                else:body,final,_=await page_fetch()
            except (LinkError,httpx.HTTPStatusError) as exc:
                retry_browser=(isinstance(exc,LinkError) and exc.code=='ACCESS_BLOCKED') or (isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code>=500)
                if used_browser or not retry_browser:raise
                source,final=await browser_page(url);used_browser=True;body=source.encode('utf-8')
            check_final(final)
            source=body.decode('utf-8',errors='replace');stage('fetch',bytes=len(body))
            state=access_state(source,final)
            if state in {'continue','access_check_unknown','automatic_check'} and not used_browser:
                source,final=await browser_page(url);used_browser=True
            elif state!='open':
                raise LinkError('商品站点要求登录或验证，请稍后重试公开链接','LOGIN_REQUIRED' if state=='login' else 'VERIFICATION_REQUIRED')
            if not identify(final):raise LinkError('链接未指向商品详情页','NOT_PRODUCT')
            result=extract_amazon(source,final,requested_url=url)
            if result.reasons==['ASIN_MISMATCH']:raise LinkError('请求商品与页面商品不一致','ASIN_MISMATCH')
            if version=='amazon-us-legacy':
                result=extract_amazon(source,final,parse_state=False,requested_url=url)
                result.reasons.append('LEGACY_COMPLETENESS_UNVERIFIED')
            elif (not result.gallery_recognized or not result.images) and not used_browser:
                try:source,final=await browser_page(final)
                except ImportError as exc:raise LinkError('动态解析运行时未安装','BROWSER_UNAVAILABLE') from exc
                except Exception as exc:
                    if isinstance(exc,LinkError):raise
                    code='BROWSER_UNAVAILABLE' if "Executable doesn't exist" in str(exc) else 'RENDER_TIMEOUT' if type(exc).__name__=='TimeoutError' else 'RENDER_FAILED'
                    if not result.images:raise LinkError('动态商品页解析未完成',code) from exc
                    partial.append(code)
                else:
                    if access_state(source,final)!='open':raise LinkError('商品站点要求登录或验证','VERIFICATION_REQUIRED')
                    result=extract_amazon(source,final,requested_url=url)
                    if 'ASIN_MISMATCH' in result.reasons:raise LinkError('渲染后的页面商品与请求不一致','ASIN_MISMATCH')
                stage('browser',candidate_count=len(result.images))
            await download_gallery()

        async def download_gallery():
            stage('extract',gallery_count=sum(i['region']=='gallery' for i in result.images),detail_count=sum(i['region']=='detail' for i in result.images),rejected=result.rejected,reasons=result.reasons)
            partial.extend(result.reasons)
            if not result.images:raise LinkError('商品页结构暂未识别，未获取商品图库','STRUCTURE_UNRECOGNIZED')
            hashes={};failed=0
            async def image_bytes(image):
                async with access.image_gate:
                    return await bounded_fetch(image['url'],limit=settings.max_upload_bytes)
            for offset in range(0,len(result.images),3):
                batch=result.images[offset:offset+3]
                downloads=[asyncio.create_task(image_bytes(image)) for image in batch]
                try:
                    for image,pending in zip(batch,downloads):
                        try:
                            data,_,_=await pending
                            content_key = None
                            with Image.open(BytesIO(data)) as value:
                                w,h=value.size;mime=Image.MIME.get(value.format,'')
                                if site.startswith(("temu_", "1688_")) and 256 <= min(w, h) and w * h <= 16_000_000 and not getattr(value, "is_animated", False):
                                    with ImageOps.exif_transpose(value).convert("RGBA") as pixels:
                                        content_key = (pixels.size, sha256(pixels.tobytes()).digest())
                            low_resolution=w<256 or h<256
                            # Retain smaller original photos only from the verified initial gallery.
                            valid=not low_resolution or (amazon and result.gallery_recognized and min(w,h)>=100 and max(w,h)>=256 and w*h>=60000)
                            if not valid:
                                partial.append('BELOW_SIZE');stage('filter',reason='BELOW_SIZE',source=image['url'],region=image['region']);continue
                            asset = await store_upload(
                                UploadFile(
                                    filename=REGISTERED_SITES[site].platform + '-' + image['region'],
                                    file=BytesIO(data),
                                    headers=Headers({'content-type': mime}),
                                ),
                                settings,
                                minimum_side=100 if amazon and result.gallery_recognized else 256,
                                private_reference=True,
                            )
                            key = content_key or asset.sha256
                            if key in hashes:
                                previous = hashes[key]
                                labels = image.get("variant_labels", [])
                                if labels:
                                    previous["variant_labels"] = list(dict.fromkeys([*previous.get("variant_labels", []), *labels]))
                                Path(asset.file_path).unlink(missing_ok=True)
                                continue
                            asset.user_id=owner
                            with factory() as session:session.add(asset);session.commit()
                            record = {**image,'asset_id':asset.id,'sha256':asset.sha256,'width':w,'height':h,'low_resolution':low_resolution}
                            hashes[key] = record
                            images.append(asset.id);image_metadata.append(record)
                            if low_resolution:low_resolution_ids.append(asset.id)
                        except Exception as exc:
                            failed+=1;stage('download_error',status='failed',error_code=getattr(exc,'code',type(exc).__name__),source=image['url'])
                finally:
                    for pending in downloads:
                        if not pending.done():pending.cancel()
                    await asyncio.gather(*downloads,return_exceptions=True)
            stage('download',valid_count=len(images),failed_count=failed,candidate_count=len(result.images))
            if failed:partial.append('DOWNLOAD_INCOMPLETE')
            if not images:
                if not failed:raise LinkError('未取得符合尺寸要求的商品原图，请更换商品链接。','NO_USABLE_IMAGES')
                raise LinkError('没有成功下载的合格商品图','DOWNLOAD_FAILED')

        async def pipeline():
            nonlocal result,cached_from,cache_fetched_at,variant_options
            cached=None if force_refresh or everyinfra_trial else cached_import(factory,owner,url,ident,version,settings.parser_cache_ttl_seconds)
            if force_refresh:stage('force_refresh')
            if cached:
                meta=cached['metadata'];cached_from=cached['id'];cache_fetched_at=cached['fetched_at'];requested=identify(url)
                variant_options = meta.get('variant_options')
                warnings=[w for w in meta.get('warnings',[]) if w['code']!='LOW_RESOLUTION' and (w['code']!='ASIN_NORMALIZED' or requested!=cached['asin'])]
                result=(AmazonResult if amazon else ProductResult)(title=cached['title'],requested_asin=requested,page_asin=cached['asin'],canonical_url=meta.get('canonical_url'),resolved_url=meta.get('resolved_url'),warnings=warnings,identity_resolution=meta.get('identity_resolution',{}))
                if requested==cached['asin']:result.identity_resolution={}
                images.extend(cached['ids']);image_metadata.extend(meta.get('images',[]))
                low_resolution_ids.extend(i['asset_id'] for i in image_metadata if i.get('low_resolution'))
                stage('cache',source_import_id=cached_from,valid_count=len(images));return
            from backend.app.models import OneBoundAccount
            from backend.app.services.everyinfra import ACCOUNT_ID, import_gallery
            if amazon and not everyinfra_trial:
                stage('amazon_web',status='started')
                with factory() as session:
                    fallback = bool(identify(url) and session.get(OneBoundAccount,ACCOUNT_ID))
                if not fallback:
                    await network_pipeline()
                    return
                try:
                    await budget.run(network_pipeline(),timeout)
                    return
                except (LinkError,httpx.RequestError,httpx.HTTPStatusError,asyncio.TimeoutError) as exc:
                    code=getattr(exc,'code','NETWORK_TIMEOUT' if isinstance(exc,asyncio.TimeoutError) else 'NETWORK_ERROR')
                    recoverable={'NETWORK_ERROR','NETWORK_TIMEOUT','ACCESS_BLOCKED','LOGIN_REQUIRED','VERIFICATION_REQUIRED',
                                 'RATE_LIMITED','STRUCTURE_UNRECOGNIZED','DOWNLOAD_FAILED','NO_USABLE_IMAGES','BROWSER_UNAVAILABLE',
                                 'RENDER_TIMEOUT','RENDER_FAILED','ACCESS_CONFIRMATION_FAILED','SITE_COOLDOWN'}
                    if images or code not in recoverable:raise
                    stage('amazon_fallback',reason=code)
            if partial:partial.clear()
            provider_url=url
            if not identify(url):
                if not urlsplit(url).hostname in {'m.tb.cn','e.tb.cn','s.click.taobao.com','a.co','amzn.to'}:
                    raise LinkError('商品编号无法识别','NOT_PRODUCT')
                _,provider_url,_=await fetch(url,page=True,limit=65536,resolve_product=True)
                check_final(provider_url)
            result=await import_gallery(factory,settings,provider_url,ident,diagnostic,budget,stage)
            if site.startswith(('temu_', '1688_')):
                variant_options = result.variant_options
            stage('everyinfra_gallery', image_count=len(result.images), reasons=result.reasons)
            await download_gallery()

        await budget.run(pipeline(),timeout+200 if amazon else 200)
        status='partial_failed' if partial else 'succeeded';error_code='PARTIAL_IMPORT' if partial else None
        error='部分图片未完成解析或下载：'+', '.join(dict.fromkeys(partial)) if partial else None
    except Exception as exc:
        code=getattr(exc,'code',None)
        if code is None:
            code='NETWORK_TIMEOUT' if isinstance(exc,(asyncio.TimeoutError,httpx.TimeoutException)) else 'NETWORK_ERROR' if isinstance(exc,httpx.RequestError) else 'RATE_LIMITED' if isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code==429 else 'PARSE_FAILED'
        if code in {'VERIFICATION_REQUIRED','LOGIN_REQUIRED','RATE_LIMITED','ACCESS_BLOCKED','ACCESS_CONFIRMATION_FAILED','ACCESS_CHECK_UNCLASSIFIED','ACCESS_CHECK_FAILED'}:access.trip(settings.parser_cooldown_seconds)
        status='partial_failed' if images else 'failed';error_code=code;error=str(exc) if isinstance(exc,LinkError) else '商品链接解析失败：'+code
        stage('failure',status='failed',error_code=code,access_reason=getattr(exc,'access_reason',None),access_steps=getattr(exc,'access_steps',[]),market_evidence=getattr(exc,'market_evidence',None))
    with factory() as session:
        task=session.scalar(select(CloneImport).where(CloneImport.id==ident).with_for_update())
        if not task:return
        if task.status=='cancelled':return
        task.status=status;task.error_code=error_code;task.error=error;task.completed_at=utcnow();task.asset_ids_json=json.dumps(images)
        task.site=site
        if site in REGISTERED_SITES:task.platform=REGISTERED_SITES[site].platform
        if 'version' in locals():task.adapter_version=version
        if result:
            task.title=result.title;task.product_id=result.page_asin
            if amazon:task.asin=result.page_asin
        warnings=list(result.warnings) if result else []
        if low_resolution_ids:warnings.append(dict(code='LOW_RESOLUTION',message='已保留低分辨率原图，生成效果可能受影响。',asset_ids=low_resolution_ids))
        task.metadata_json=json.dumps(dict(site=site,images=image_metadata,variant_options=variant_options,reasons=partial,stages=stages,requested_asin=asin_from_url(task.source_url) if amazon else None,page_asin=result.page_asin if result and amazon else None,requested_product_id=identify(task.source_url),product_id=result.page_asin if result else None,selected_variant=(result.page_asin if amazon else getattr(result,'selected_variant',None)) if result else None,
            canonical_url=result.canonical_url if result else None,resolved_url=result.resolved_url if result else None,
            warnings=warnings,identity_resolution=result.identity_resolution if result else {},cache_source_import_id=cached_from,fetched_at=cache_fetched_at or task.completed_at.isoformat()),ensure_ascii=False)
        if attempt_id:
            attempt=session.get(ParserAttempt,attempt_id);attempt.adapter_version=task.adapter_version;attempt.status=status;attempt.error_code=error_code;attempt.image_count=len(images);attempt.duration_ms=budget.active_seconds()*1000;attempt.queue_ms+=budget.queued_seconds*1000;attempt.stages_json=json.dumps(stages,ensure_ascii=False);attempt.completed_at=task.completed_at;attempt.result_json=task.metadata_json
        session.commit()


def re_blocked(source):
    return access_state(source)!='open'
