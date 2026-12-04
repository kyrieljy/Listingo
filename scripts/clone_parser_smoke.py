"""Real-network smoke checks using the production importer and a disposable database.

Run from the repository root: python scripts/clone_parser_smoke.py --cases ... --output ...
Never reads deployment credentials, opens production databases, or invokes image models.
"""
from __future__ import annotations

import argparse
import asyncio
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import hashlib
from pathlib import Path
import shutil
import platform
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine, select

from backend.app.config import Settings
from backend.app.models import Asset, Base, CloneImport, User, ParserAttempt, ParserSiteConfig
from backend.app.services import clone_jobs
from backend.app.services.clone_links import LinkError, extract_link, platform_for_url


async def run(cases: list[dict], output: Path, browser_channel: str | None = None, allow_cache: bool = False, candidate_sites: bool = False, use_system_proxy: bool = False) -> dict:
    service_root=Path(__file__).resolve().parents[1]/'backend/app/services'
    fingerprint=hashlib.sha256(b'\0'.join((service_root/name).read_bytes() for name in ['amazon_sites.py','amazon_browser.py','amazon_native_browser.py','amazon_parser.py','parser_access.py','parser_runtime.py','parser_network.py','clone_links.py','parser_sites.py','product_parser.py','everyinfra.py','everyinfra_catalog.py','temu_access.py','temu_region.py','clone_jobs.py','../models.py','../api/clone.py','../api/parser_admin.py'])).hexdigest()
    output.mkdir(parents=True, exist_ok=True)
    trace: dict[str, list] = {case['id']: [] for case in cases}
    current = ContextVar('case_id')
    original_fetch, original_render = clone_jobs.fetch_public, clone_jobs.rendered_html

    async def fetch(url, **kwargs):
        event = {'stage': 'page' if kwargs.get('page') else 'image', 'host': urlsplit(url).hostname}
        trace[current.get()].append(event)
        try:
            result = await original_fetch(url, **kwargs)
            event.update(bytes=len(result[0]), final_host=urlsplit(result[1]).hostname)
            if kwargs.get('page'):
                target=output/'pages'/f'{current.get()}.html'
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(result[0])
            return result
        except Exception as exc:
            event.update(exception=type(exc).__name__, message=str(exc)[:300])
            raise

    async def render(url):
        event = {'stage': 'browser'}
        trace[current.get()].append(event)
        try:
            document=await original_render(url,browser_channel=browser_channel)
            target=output/'browser-pages'/f'{current.get()}.html'
            target.parent.mkdir(parents=True,exist_ok=True);target.write_text(document,encoding='utf-8')
            final=getattr(document,'url',url)
            event.update(final_host=urlsplit(final).hostname,final_path=urlsplit(final).path,steps=getattr(document,'access_steps',[]))
            return document
        except Exception as exc:
            event.update(exception=type(exc).__name__, message=str(exc)[:300])
            body=getattr(exc,'parser_body',None)
            if body:
                target=output/'browser-error-pages'/f'{current.get()}.html'
                target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(body)
            if 'Executable doesn\'t exist' in str(exc) or isinstance(exc, ImportError):
                raise LinkError('本机 Chromium 或 Playwright 未安装，动态解析未执行', 'ENVIRONMENT_BLOCKED') from exc
            raise

    with tempfile.TemporaryDirectory(prefix='listingo-clone-smoke-') as directory:
        root = Path(directory)
        engine = create_engine(f'sqlite:///{(root / "test.sqlite").as_posix()}')
        Base.metadata.create_all(engine)
        factory = sessionmaker(engine, expire_on_commit=False)
        from backend.app.services.parser_network import system_proxy_url
        proxy=system_proxy_url() if use_system_proxy else None
        if use_system_proxy and not proxy:raise ValueError('No configured Windows HTTP(S) egress found')
        settings = Settings(data_dir=root, database_url='postgresql://localhost/unused', storage_backend='memory', testing=True, parser_cache_ttl_seconds=600 if allow_cache else 0, parser_http_proxy_url=proxy, _env_file=None)
        settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        with factory() as session:
            if candidate_sites:
                from backend.app.services.parser_sites import SITES as AMAZON_SITES
                for key,site in AMAZON_SITES.items():
                    session.add(ParserSiteConfig(site=key,enabled=True,adapter_version=site.version,concurrency=3,timeout_seconds=60))
            owner = User(phone='smoke', username='smoke', display_name='Parser smoke', uid='smoke')
            session.add(owner); session.commit(); owner_id = owner.id
        slots = asyncio.Semaphore(3)

        async def probe(case):
            async with slots:
                current.set(case['id'])
                start = time.monotonic()
                result = {'id': case['id'], 'platform': case['platform'], 'url': case['url'], 'source': case.get('source'), 'verdict': 'INVALID_CASE'}
                try:
                    url = extract_link(case['url'])
                    platform = platform_for_url(url)
                    if platform != case['platform']: raise ValueError('平台与测试数据不一致')
                    with factory() as session:
                        task = CloneImport(user_id=owner_id, source_url=url, platform=platform, origin="probe", entry="diagnostic")
                        session.add(task); session.commit(); ident = task.id
                    try: await asyncio.wait_for(clone_jobs.run_import(ident, factory, settings), timeout=150)
                    except asyncio.TimeoutError:
                        result.update(verdict='TIMEOUT', error='整条链路超过150秒')
                    with factory() as session:
                        task = session.get(CloneImport, ident)
                        attempt=session.scalar(select(ParserAttempt).where(ParserAttempt.import_id==ident).order_by(ParserAttempt.number.desc()).limit(1))
                        result.update(processing_seconds=round(attempt.duration_ms/1000,3) if attempt else None,queue_seconds=round(attempt.queue_ms/1000,3) if attempt else None)
                        images = []
                        for asset_id in json.loads(task.asset_ids_json):
                            asset = session.get(Asset, asset_id)
                            target = output / 'images' / case['id'] / Path(asset.file_path).name
                            target.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(asset.file_path, target)
                            images.append(dict(width=asset.width, height=asset.height, sha256=asset.sha256, file=str(target.resolve())))
                        result.update(status=task.status, error_code=task.error_code, error=task.error, title=task.title, images=images, image_count=len(images), asin=task.asin,site=task.site,product_id=task.product_id, adapter_version=task.adapter_version, parser_metadata=json.loads(task.metadata_json))
                        if result['verdict'] != 'TIMEOUT':
                            if images:
                                oracle = case.get('required_sha256')
                                expected = case.get('expected_sha256')
                                hashes = {image['sha256'] for image in images}
                                if not oracle and not expected: result['verdict'] = 'EXTRACTED_UNREVIEWED'
                                else:
                                    valid = set(oracle or []).issubset(hashes) and not hashes.intersection(case.get('forbidden_sha256', []))
                                    if expected: valid = valid and hashes == set(expected)
                                    result['verdict'] = ('PASS' if expected else 'PARTIAL_ORACLE_PASS') if valid and task.status == 'succeeded' else 'FAIL_ORACLE'
                            else: result['verdict'] = task.error_code or 'NOT_EXTRACTED'
                except Exception as exc:
                    result.update(error=f'{type(exc).__name__}: {exc}')
                events = trace[case['id']]
                if not result.get('image_count') and any(e.get('exception', '').endswith(('ConnectError', 'ConnectTimeout', 'ReadTimeout')) for e in events):
                    result['verdict'] = 'NETWORK_ERROR'
                elif not result.get('image_count') and any(e.get('stage') == 'browser' and e.get('exception') == 'TimeoutError' for e in events):
                    result['verdict'] = 'RENDER_TIMEOUT'
                result.update(elapsed_seconds=round(time.monotonic()-start, 2), trace=events)
                print(f"{case['id']}: {result['verdict']}; images={result.get('image_count', 0)}", flush=True)
                return result

        try:
            with patch.object(clone_jobs, 'fetch_public', fetch), patch.object(clone_jobs, 'rendered_html', render):
                results = await asyncio.gather(*(probe(case) for case in cases))
        finally: engine.dispose()
    return dict(created_at=datetime.now(timezone.utc).isoformat(), implementation_sha256=fingerprint, kind='real-network-cache-check' if allow_cache else 'real-network-production-importer', cache_enabled=allow_cache, os=platform.system(), browser_channel=browser_channel or 'bundled-chromium',
        model_calls=0, production_database_used=False, candidate_sites_enabled_in_disposable_database=candidate_sites, network_profile='configured-system-egress' if use_system_proxy else 'direct', cases=results,
        acceptance_passed=all(case['verdict']=='PASS' for case in results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--browser-channel', choices=['msedge', 'chrome'], default=None, help='Optional installed Chromium-family engine for local diagnostics; uses a fresh isolated context.')
    parser.add_argument('--allow-cache',action='store_true',help='Test cache reuse explicitly; cache hits are not fresh-network stability evidence.')
    parser.add_argument('--candidate-sites',action='store_true',help='Enable registered candidate countries only in the disposable test database, never the application database.')
    parser.add_argument('--system-proxy',action='store_true',help='Use the existing fixed Windows network egress with pinned IP, hostname TLS and encrypted DNS; no new proxy service.')
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding='utf-8-sig'))
    if not cases or len({c['id'] for c in cases}) != len(cases): parser.error('测试用例不能为空且id必须唯一')
    report = asyncio.run(run(cases, args.output, args.browser_channel,args.allow_cache,args.candidate_sites,args.system_proxy))
    report_path = args.output / 'report.json'
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(str(report_path.resolve()), flush=True)
    return 0 if report['acceptance_passed'] else 2


if __name__ == '__main__': raise SystemExit(main())
