from contextlib import asynccontextmanager
import asyncio
import logging
import os
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from backend.app.config import Settings
from backend.app.core.rate_limit import SINGLE_PROCESS_WARNING, create_rate_limiter
from backend.app.core.runtime import (
    RuntimeStateService,
    RuntimeTTLs,
    configure_default_runtime,
    reset_default_runtime,
)
from backend.app.core.storage.base import RateLimitStorage, StorageUnavailableError
from backend.app.database import build_engine, build_session_factory
from backend.app.middleware.ip_block import IPBlockMiddleware
from backend.app.seed import seed_database
from backend.app.security import ApiKeyCipher
from backend.app.api.auth import router as auth_router
from backend.app.api.public import router as public_router
from backend.app.api.clone import router as clone_router
from backend.app.api.parser_admin import router as parser_admin_router
from backend.app.api.admin import router as admin_router
from backend.app.api.payments import router as payments_router
from backend.app.api.wechat_login import WechatCallbackLogMiddleware, router as wechat_login_router, validate_wechat_login
from backend.app.services.wechat_pay import PaymentError, WechatPayClient, reconcile_loop
from backend.app.services.generation_queue_service import UnifiedGenerationQueueScheduler
from backend.app.services.provider_routing import invalidate_provider_cache
from backend.app.services.runtime_cache import (
    invalidate_prompt_cache,
    invalidate_subscription_cache,
    invalidate_workflow_cache,
)
from backend.app.services.workspace_recovery import recover_interrupted_workspace_jobs, repair_monitoring_fixture_history
from backend.app.services.image_text_edit import new_ocr_prewarm_state, schedule_ocr_prewarm
from backend.app.services.sensitive_words import ensure_sensitive_word_snapshot


logger = logging.getLogger(__name__)
ALEMBIC_CONFIG_PATH = Path(__file__).resolve().parents[2] / "backend" / "alembic.ini"


def _validate_single_worker(settings: Settings) -> None:
    if settings.storage_backend != "memory":
        return
    raw_concurrency = os.getenv("WEB_CONCURRENCY")
    if raw_concurrency is None or not raw_concurrency.strip():
        return
    try:
        concurrency = int(raw_concurrency)
    except ValueError as exc:
        raise RuntimeError(f"WEB_CONCURRENCY must be an integer, got {raw_concurrency!r}") from exc
    if concurrency < 1:
        raise RuntimeError("WEB_CONCURRENCY must be at least 1")
    if concurrency > 1 and not settings.testing:
        raise RuntimeError(
            "WEB_CONCURRENCY > 1 is incompatible with memory rate limiting. "
            "Use one worker and one instance, or configure a distributed storage backend."
        )


async def _wait_for_storage(storage: RateLimitStorage, timeout_seconds: float) -> None:
    deadline = monotonic() + timeout_seconds
    last_error: StorageUnavailableError | None = None
    while monotonic() < deadline:
        try:
            storage.ping()
            return
        except StorageUnavailableError as exc:
            last_error = exc
            await asyncio.sleep(min(0.25, max(0.01, deadline - monotonic())))
    raise RuntimeError(f"Redis is unavailable after {timeout_seconds:g}s") from last_error


def ensure_database_ready(engine: Engine) -> None:
    if engine.dialect.name != "postgresql":
        raise RuntimeError("Listingo requires PostgreSQL; configure LISTINGO_DATABASE_URL")

    with engine.begin() as connection:
        inspector = inspect(connection)
        if not inspector.has_table("alembic_version"):
            raise RuntimeError("Database schema is not initialized; run Alembic upgrade head first")
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()

    script = ScriptDirectory.from_config(Config(str(ALEMBIC_CONFIG_PATH)))
    heads = script.get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"Alembic has multiple heads: {', '.join(heads)}")
    if version != heads[0]:
        raise RuntimeError(f"Database schema is {version!r}; run Alembic upgrade head to reach {heads[0]!r}")


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings()
    validate_wechat_login(resolved)
    if resolved.production and (resolved.testing or not resolved.cookie_secure or resolved.debug_sms_code):
        raise RuntimeError("生产环境必须禁用 testing/调试验证码，并启用安全 Cookie")
    if resolved.production and resolved.bootstrap_admin_phone == "18928268686":
        raise RuntimeError("生产环境必须设置 LISTINGO_BOOTSTRAP_ADMIN_PHONE 为实际管理员手机号")
    _validate_single_worker(resolved)
    resolved.ensure_directories()
    rate_limiter = create_rate_limiter(resolved)
    runtime_state = RuntimeStateService(
        rate_limiter.storage,
        ttls=RuntimeTTLs(
            cache=resolved.redis_cache_ttl_seconds,
            cache_version=resolved.redis_cache_version_ttl_seconds,
            session=resolved.redis_session_cache_ttl_seconds,
            batch_status=resolved.redis_batch_status_ttl_seconds,
            lock=resolved.redis_lock_ttl_seconds,
            metric=resolved.redis_metric_ttl_seconds,
            ocr=resolved.redis_ocr_cache_ttl_seconds,
        ),
    )
    engine = build_engine(resolved)
    session_factory = build_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> None:
        run_workers = resolved.background_workers_enabled and not resolved.testing
        import_stop = asyncio.Event()
        import_workers = []
        import_recovery = None
        worker_owner = None
        application.state.background_tasks = ()
        try:
            if resolved.storage_backend == "redis":
                await _wait_for_storage(rate_limiter.storage, resolved.redis_startup_timeout_seconds)
                logger.info("Rate limiting is using Redis with prefix %s", resolved.redis_key_prefix)
            else:
                logger.warning("\033[1;31m%s\033[0m", SINGLE_PROCESS_WARNING)
            if not resolved.testing:
                rate_limiter.start()
            ensure_database_ready(engine)
            if run_workers and resolved.production:
                worker_owner = engine.connect()
                acquired = worker_owner.scalar(text("SELECT pg_try_advisory_lock(704903081201)"))
                worker_owner.commit()
                if not acquired:
                    raise RuntimeError("Listingo background workers already have an active owner")
            if resolved.background_workers_enabled:
                with session_factory() as session:
                    seed_database(session, admin_phone=resolved.bootstrap_admin_phone, production=resolved.production)
                    repair_monitoring_fixture_history(session)
                    recover_interrupted_workspace_jobs(session)
                try:
                    with session_factory() as session:
                        ensure_sensitive_word_snapshot(session, runtime_state)
                except Exception:
                    logger.warning("敏感词快照启动同步失败；检测将按 PostgreSQL fallback 执行", exc_info=True)
                invalidate_provider_cache(runtime_state)
                invalidate_prompt_cache(runtime_state)
                invalidate_workflow_cache(runtime_state)
                invalidate_subscription_cache(runtime_state)
            generation_queue_scheduler = UnifiedGenerationQueueScheduler(
                session_factory,
                resolved,
                application.state.cipher,
                runtime_state=runtime_state,
            )
            application.state.generation_queue_scheduler = generation_queue_scheduler
            if run_workers:
                await generation_queue_scheduler.start()
                from backend.app.services.clone_jobs import consume_import_queue, reconcile_import_queue
                import_recovery = asyncio.create_task(reconcile_import_queue(session_factory, runtime_state))
                import_workers = [
                    asyncio.create_task(consume_import_queue(session_factory, resolved, runtime_state, import_stop))
                    for _ in range(3)
                ]
            schedule_ocr_prewarm(resolved, application.state.ocr_prewarm)
            payment_stop = asyncio.Event()
            payment_task = None
            if resolved.wechat_pay_enabled:
                application.state.wechat_pay = WechatPayClient(resolved)
                if run_workers:
                    payment_task = asyncio.create_task(reconcile_loop(session_factory, application.state.wechat_pay, payment_stop))
            application.state.background_tasks = (
                *import_workers,
                *((import_recovery,) if import_recovery else ()),
                *((payment_task,) if payment_task else ()),
            )
            yield
        finally:
            import_stop.set()
            if import_recovery:
                import_recovery.cancel()
                await asyncio.gather(import_recovery, return_exceptions=True)
            if "payment_stop" in locals():
                payment_stop.set()
            drain = list(import_workers)
            if "payment_task" in locals() and payment_task:
                drain.append(payment_task)
            scheduler_stop = (
                asyncio.create_task(generation_queue_scheduler.stop())
                if run_workers and "generation_queue_scheduler" in locals() else None
            )
            if drain:
                _, pending = await asyncio.wait(drain, timeout=resolved.generation_queue_stop_timeout_seconds)
                for task in pending:
                    task.cancel()
                await asyncio.gather(*drain, return_exceptions=True)
            if scheduler_stop:
                await scheduler_stop
            if worker_owner is not None:
                # Invalidate the physical session so its advisory lock cannot stay in the pool.
                worker_owner.invalidate()
                worker_owner.close()
            reset_default_runtime(runtime_state)
            try:
                rate_limiter.close()
            except StorageUnavailableError:
                logger.warning("Rate-limit storage could not be closed cleanly")
            engine.dispose()

    application = FastAPI(title="Listingo API", version="0.1.0", lifespan=lifespan)
    application.state.settings = resolved
    application.state.wechat_pay = None
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.cipher = ApiKeyCipher(resolved.secret_key_path)
    application.state.rate_limiter = rate_limiter
    application.state.runtime_state = runtime_state
    application.state.ocr_prewarm = new_ocr_prewarm_state()
    configure_default_runtime(runtime_state)
    @application.exception_handler(PaymentError)
    async def payment_error_handler(_: Request, exc: PaymentError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": exc.message, "code": exc.code})
    @application.exception_handler(StorageUnavailableError)
    async def storage_unavailable_handler(_: Request, __: StorageUnavailableError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "防护存储暂不可用，请稍后再试"})
    # IP blocking must sit inside CORS so browsers still receive CORS headers on 403.
    application.add_middleware(IPBlockMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Never serve runtime DB files or the credential-encryption key under /files.
    for folder in ("uploads", "results", "exports"):
        application.mount(f"/files/{folder}", StaticFiles(directory=resolved.data_dir / folder), name=f"files-{folder}")
    application.include_router(auth_router)
    application.include_router(public_router)
    application.include_router(clone_router)
    application.include_router(parser_admin_router)
    application.include_router(admin_router)
    application.include_router(payments_router)
    application.include_router(wechat_login_router)
    application.add_middleware(WechatCallbackLogMiddleware)

    @application.get("/api/v1/site-info")
    def site_info():
        return {"icp_number": resolved.icp_number, "support_contact": resolved.support_contact}

    @application.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "mode": "dryrun-default"}

    return application


app = create_app()
