"""路由共享依赖（P2-5）。

`create_app()` 负责装配应用并把运行期对象收进 `AppContext`；各 `routers/*`
只依赖这份上下文，不直接读模块级全局变量，从而拆开路由又不改变 URL 与响应。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from fastapi import FastAPI

from ..alerting import AlertDispatcher, AlertHub
from ..collector import Collector
from ..config import AlertConfig, AppConfig, BackupConfig, CollectorConfig, MeteringConfig, \
    QuotaConfig, WhisperConfig
from ..metering_pipeline import MeteringPipeline
from ..quota import AlertEvent, QuotaEngine
from ..storage import Database
from ..sync import SyncWorker
from ..transcribe import WhisperTranscriber


@dataclass
class AppContext:
    app: FastAPI
    db: Database
    dispatcher: AlertDispatcher
    hub: AlertHub
    pipeline: MeteringPipeline
    transcriber: WhisperTranscriber | None
    collector: Collector
    sync_worker: SyncWorker
    config_path: str
    collector_config: CollectorConfig
    quota_config: QuotaConfig
    alert_config: AlertConfig
    app_config: AppConfig
    backup_config: BackupConfig
    whisper_config: WhisperConfig
    meter_config: MeteringConfig
    auth_token: str
    tickets: Any
    # 账号维度：每个账号一套额度引擎
    engine_for: Callable[[str], QuotaEngine]
    account_of: Callable[[str | None], str]
    engines_all: Callable[[], list[QuotaEngine]]
    # 派发 + 序列化告警事件
    run_quota: Callable[[list[AlertEvent]], dict[str, Any]]
    # 可注入的 IO 钩子（测试会 monkeypatch wequota.app 上的同名函数）
    detect_profile: Callable[[str], dict[str, str]]
    ensure_cli: Callable[..., Any]

    @property
    def default_account_id(self) -> str:
        return self.app.state.default_account_id

    @default_account_id.setter
    def default_account_id(self, value: str) -> None:
        self.app.state.default_account_id = value

    @property
    def settings_bundle(self) -> dict[str, Any]:
        return getattr(self.app.state, "settings_bundle", None) or {}
