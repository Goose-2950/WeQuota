"""FastAPI 应用装配。

P2-5：路由按领域拆到 `wequota/routers/`，本模块只负责：
应用创建、鉴权与安全头中间件、生命周期、运行期对象装配、静态托管。
"""

from __future__ import annotations

import hmac
import logging
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .__init__ import __version__
from .account_profile import detect_profile
from .alerting import AlertDispatcher, AlertHub, build_dispatcher
from .collector import Collector
from .collector.mock import MockCollector
from .collector.wechat_cli import CliStatus, ensure_cli
from .config import AlertConfig, AppConfig, BackupConfig, CollectorConfig, load_alert_config, \
    load_app_config, load_backup_config, load_collector_config, \
    load_config, load_quota_config, load_whisper_config, MeteringConfig, QuotaConfig, WhisperConfig
from .metering import Meter
from .metering_pipeline import MeteringPipeline
from .quota import AlertEvent, QuotaEngine
from .routers import AppContext
from .routers import accounts as accounts_router
from .routers import alerts as alerts_router
from .routers import ingest as ingest_router
from .routers import quota as quota_router
from .routers import settings as settings_router
from .routers import stats as stats_router
from .routers import sync as sync_router
from .routers.accounts import MergeAccountsRequest      # noqa: F401  兼容旧导入
from .resources import webapp_dir as _webapp_dir
from .storage import Database
from .sync import SyncWorker
from .transcribe import WhisperTranscriber, build_transcriber

DEFAULT_DB_PATH = Path("data/wequota.db")
DEFAULT_ACCOUNT_ID = "wxid_demo"
WEBAPP_DIR = _webapp_dir()

FRONTEND_HINT = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>WeQuota</title>
<style>body{background:#0f1420;color:#e6ebf5;font-family:"PingFang SC","Microsoft YaHei",sans-serif;
display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
div{max-width:520px;line-height:1.9}code{background:#1e2536;padding:2px 6px;border-radius:4px}
a{color:#4c8dff}</style></head><body><div>
<h2>WeQuota 数据大屏未构建</h2>
<p>前端源码在 <code>web/</code>（Vue3 + Vite + ECharts），先构建一次：</p>
<p><code>cd web &amp;&amp; npm install &amp;&amp; npm run build</code></p>
<p>构建产物会输出到 <code>wequota/webapp/</code>，刷新本页即可看到大屏。<br/>
开发调试可用 <code>npm run dev</code>（Vite 热更新，已配置 /api 与 /ws 代理）。</p>
<p>后端 API 已可用，见 <a href="/docs">/docs</a>。</p>
</div></body></html>"""


def _bearer_token(header: str | None) -> str:
    """从 `Authorization: Bearer xxx` 里取出 token；格式不对返回空串。"""
    value = (header or "").strip()
    if value.lower().startswith("bearer "):
        return value[7:].strip()
    return ""


def _token_matches(provided: str | None, expected: str) -> bool:
    """常数时间比较，避免通过响应时间猜测 token。"""
    if not provided or not expected:
        return False
    return hmac.compare_digest(str(provided), str(expected))


DEFAULT_TICKET_TTL_S = 60


class WsTicketStore:
    """WebSocket 一次性短票据。

    浏览器 WebSocket API 无法自定义 `Authorization` 头，过去只能把长期 token
    放进 `?token=`，会进入访问日志/浏览器历史。这里改为：HTTP 侧用 Bearer 换一
    张几十秒有效的一次性票据，WS 连接成功后立即作废。
    """

    def __init__(self, ttl_s: float = DEFAULT_TICKET_TTL_S) -> None:
        self.ttl_s = float(ttl_s)
        self._items: dict[str, float] = {}
        self._lock = threading.Lock()

    def issue(self) -> str:
        ticket = secrets.token_urlsafe(24)
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            self._items[ticket] = now + self.ttl_s
        return ticket

    def consume(self, ticket: str | None) -> bool:
        if not ticket:
            return False
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            expires = self._items.pop(ticket, None)
        return expires is not None and expires >= now

    def _prune(self, now: float) -> None:
        for key in [k for k, exp in self._items.items() if exp < now]:
            self._items.pop(key, None)


log = logging.getLogger("wequota.app")


def create_app(
    db: Database | None = None,
    dispatcher: AlertDispatcher | None = None,
    hub: AlertHub | None = None,
    alert_config: AlertConfig | None = None,
    transcriber: WhisperTranscriber | None = None,
    whisper_config: WhisperConfig | None = None,
    collector: Collector | None = None,
    sync_worker: SyncWorker | None = None,
    account_id: str | None = None,
    collector_status: CliStatus | None = None,
    collector_config: CollectorConfig | None = None,
    quota_config: QuotaConfig | None = None,
    app_config: AppConfig | None = None,
    backup_config: BackupConfig | None = None,
    config_path: str | Path | None = None,
) -> FastAPI:
    """组装 FastAPI 应用。

    `config_path` 为空表示**纯默认配置**（测试/嵌入式调用），不读取工作目录的
    `config.json`；CLI 与 `uvicorn wequota.app:app` 会显式传入配置文件路径。
    """
    app_config = app_config or (load_app_config(config_path) if config_path else AppConfig())
    db = db or Database(DEFAULT_DB_PATH)
    db.init()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        """P2-11：停机时先停同步线程（等待当前轮次结束），再释放应用。

        启动仍由 CLI 的 `setup_collector()` 负责，避免与 `auto_start` 配置重复拉起；
        这里只补停机路径，让 Ctrl+C / 嵌入式关闭能优雅收敛。
        """
        try:
            yield
        finally:
            worker = getattr(application.state, "sync_worker", None)
            if worker is not None and worker.is_alive():
                worker.stop(timeout=5.0)
            log.info("同步线程已停止")

    app = FastAPI(title="WeQuota", version=__version__,
                  description="微信聊天 Token 限额工具", lifespan=lifespan)
    app.state.db = db
    app.state.default_account_id = account_id or DEFAULT_ACCOUNT_ID
    # 设置面板保存时回写的位置；留空表示「只改内存、不落盘」（测试或未指定时用）
    app.state.config_path = str(config_path) if config_path else ""
    auth_token = (app_config.auth_token or "").strip()
    cors_origins = [str(o).strip() for o in (app_config.cors_origins or []) if str(o).strip()]
    # 留空 = 仅同源（默认最安全）；需要跨域时显式配置 app.cors_origins
    app.add_middleware(
        CORSMiddleware, allow_origins=cors_origins, allow_methods=["*"], allow_headers=["*"]
    )

    tickets = WsTicketStore()

    @app.middleware("http")
    async def _auth_guard(request: Request, call_next):
        if (auth_token and request.method != "OPTIONS"
                and request.url.path.startswith("/api/")):
            # P1-1：只接受 Authorization 头。查询串里的 token 会进入访问日志、
            # 浏览器历史和代理日志，明确拒绝并提示改用 Bearer。
            if request.query_params.get("token"):
                log.warning("拒绝使用 ?token= 的 API 请求（已废弃）：%s", request.url.path)
                return JSONResponse(
                    {"detail": "访问令牌请放在 Authorization: Bearer <token> 头里，"
                               "不要使用 ?token= 查询参数"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
            provided = _bearer_token(request.headers.get("authorization"))
            if not _token_matches(provided, auth_token):
                return JSONResponse(
                    {"detail": "未授权：请提供访问令牌"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
        return await call_next(request)

    @app.middleware("http")
    async def _security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; "
            "connect-src 'self' ws: wss:; object-src 'none'; base-uri 'self'; "
            "frame-ancestors 'none'",
        )
        return response

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "service": "WeQuota", "version": __version__}

    @app.post("/api/ws-ticket")
    def issue_ws_ticket() -> dict[str, Any]:
        """换取 WebSocket 一次性短票据（默认 60 秒、用一次即失效）。

        浏览器 WebSocket 无法带自定义头，前端先用 Bearer 换票据，再 `?ticket=` 连接，
        避免把长期访问令牌暴露在 URL 与访问日志里。
        """
        return {"ticket": tickets.issue(), "expires_in": int(tickets.ttl_s)}

    whisper_config = whisper_config or (load_whisper_config(config_path) if config_path
                                        else WhisperConfig())
    if transcriber is None:
        transcriber = build_transcriber(whisper_config, db=db)
    meter_config = load_config(config_path) if config_path else MeteringConfig()
    meter = Meter(meter_config, transcriber=transcriber)
    pipeline = MeteringPipeline(db, meter)
    quota_config = quota_config or (load_quota_config(config_path) if config_path
                                    else QuotaConfig())
    quota = QuotaEngine(db, app.state.default_account_id,
                        default_limit_tokens=quota_config.default_limit_tokens)
    app.state.transcriber = transcriber
    if alert_config is None:
        # 外部注入 dispatcher 时以它内部那份为准——改它才真的生效（热更新靠原地改这个对象）
        alert_config = (dispatcher.config if dispatcher is not None
                        else load_alert_config(config_path) if config_path else AlertConfig())
    if dispatcher is None:
        dispatcher, hub = build_dispatcher(alert_config, db=db, hub=hub)
    hub = hub or AlertHub()
    app.state.hub = hub
    app.state.dispatcher = dispatcher
    backup_config = backup_config or (load_backup_config(config_path) if config_path
                                      else BackupConfig())

    # ---------------- M7 采集与同步 ----------------
    collector_config = collector_config or (load_collector_config(config_path) if config_path
                                            else CollectorConfig())
    demo_mode = collector is None
    if collector is None:
        collector = MockCollector(account_id=app.state.default_account_id)
    if sync_worker is None:
        sync_worker = SyncWorker(
            db, collector, pipeline=pipeline, quota=quota, dispatcher=dispatcher,
            account_id=app.state.default_account_id,
            interval_s=collector_config.poll_interval_s,
            sleep_interval_s=collector_config.sleep_interval_s,
            catchup_days=collector_config.catchup_days,
            max_failures=collector_config.max_failures,
            quota_default_limit=quota_config.default_limit_tokens,
        )
    app.state.collector = collector
    app.state.sync_worker = sync_worker
    app.state.collector_status = collector_status
    app.state.collector_config = collector_config
    app.state.demo_mode = demo_mode

    # 配置包：段名 → 配置对象。设置面板读写它，原地改字段即可让运行中的通道/引擎立即看到。
    app.state.settings_bundle = {
        "quota": quota_config, "alert": alert_config, "collector": collector_config,
        "whisper": whisper_config, "app": app_config, "backup": backup_config,
    }
    app.state.alert_config = alert_config
    app.state.quota_config = quota_config
    app.state.app_config = app_config
    app.state.whisper_config = whisper_config
    app.state.backup_config = backup_config

    engines: dict[str, QuotaEngine] = {app.state.default_account_id: quota}
    engines_lock = threading.Lock()

    def engine_for(account: str) -> QuotaEngine:
        """每个微信号一套限额引擎（规则/用量按 account_id 隔离）。

        P2-4：并发请求可能同时触发创建，用锁保证只建一个；锁只覆盖字典操作，
        不包住后续查询/写库，避免拖长请求。
        """
        engine = engines.get(account)
        if engine is not None:
            return engine
        with engines_lock:
            if account not in engines:
                engines[account] = QuotaEngine(
                    db, account, default_limit_tokens=quota_config.default_limit_tokens)
            return engines[account]

    def engines_all() -> list[QuotaEngine]:
        with engines_lock:
            return list(engines.values())

    def account_of(value: str | None) -> str:
        return value or app.state.default_account_id

    def run_quota(events: list[AlertEvent]) -> dict[str, Any]:
        delivered = dispatcher.dispatch(events)
        return {"alerts": [e.model_dump(mode="json") for e in events],
                "delivered": delivered}

    def _detect_profile(account_id: str) -> dict[str, str]:
        # 运行时再查模块全局，保证测试可以 monkeypatch wequota.app.detect_profile
        return detect_profile(account_id)

    def _ensure_cli(**kwargs: Any) -> Any:
        return ensure_cli(**kwargs)

    ctx = AppContext(
        app=app, db=db, dispatcher=dispatcher, hub=hub, pipeline=pipeline,
        transcriber=transcriber, collector=collector, sync_worker=sync_worker,
        config_path=str(config_path) if config_path else "",
        collector_config=collector_config, quota_config=quota_config,
        alert_config=alert_config, app_config=app_config, backup_config=backup_config,
        whisper_config=whisper_config, meter_config=meter_config,
        auth_token=auth_token, tickets=tickets,
        engine_for=engine_for, account_of=account_of, engines_all=engines_all,
        run_quota=run_quota,
        detect_profile=_detect_profile, ensure_cli=_ensure_cli,
    )

    app.include_router(ingest_router.create_router(ctx))
    app.include_router(accounts_router.create_router(ctx))
    app.include_router(sync_router.create_router(ctx))
    app.include_router(alerts_router.create_router(ctx, _token_matches))
    app.include_router(quota_router.create_router(ctx))
    app.include_router(stats_router.create_router(ctx))
    app.include_router(settings_router.create_router(ctx))

    @app.get("/")
    def index() -> HTMLResponse:
        index_file = WEBAPP_DIR / "index.html"
        if not index_file.exists():
            return HTMLResponse(FRONTEND_HINT, status_code=200)
        return HTMLResponse(index_file.read_text(encoding="utf-8"))

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {"frontend": "built" if (WEBAPP_DIR / "index.html").exists() else "missing"}

    # 静态资源（JS/CSS/图片）：前端构建后才注册，未构建时访问 / 会看到构建指引
    if (WEBAPP_DIR / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=WEBAPP_DIR / "assets"), name="assets")
        app.mount("/", StaticFiles(directory=WEBAPP_DIR, html=True), name="webapp")

    return app


def _lazy_app() -> FastAPI:
    """兼容 `uvicorn wequota.app:app` 的惰性入口（P2-10）。

    模块导入时不再创建数据库；第一次访问 `app` 才按当前目录 `config.json` 装配。
    """
    global _APP_INSTANCE
    if _APP_INSTANCE is None:
        _APP_INSTANCE = create_app(config_path="config.json")
    return _APP_INSTANCE


_APP_INSTANCE: FastAPI | None = None


def __getattr__(name: str) -> Any:
    if name == "app":
        return _lazy_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
