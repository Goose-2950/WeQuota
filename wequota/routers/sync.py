"""同步与采集器路由（P2-5）。"""

from __future__ import annotations

import sys
from typing import Any

from fastapi import APIRouter

from .deps import AppContext


def create_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/collector/status")
    def collector_status_endpoint() -> dict[str, Any]:
        """采集器与同步线程状态：是否已装 wechat-cli、是否在轮询、上次错误。"""
        status = ctx.app.state.collector_status
        worker = ctx.sync_worker
        return {
            "installed": bool(status.installed) if status else False,
            "cli": status.as_dict() if status else None,
            "mode": "demo" if ctx.app.state.demo_mode else "wechat-cli",
            "collector": type(ctx.app.state.collector).__name__,
            "account_id": worker.account_id,
            "worker": worker.snapshot(),
        }

    @router.post("/api/collector/install")
    def install_collector() -> dict[str, Any]:
        """手动触发 wechat-cli 安装（首次启动会自动尝试一次）。"""
        cfg = ctx.app.state.collector_config
        status = ctx.ensure_cli(
            platform_name=None, auto_install=True,
            binary=cfg.binary or None,
            cli_version=cfg.cli_version or None,
            cli_ref=cfg.cli_ref or None,
            python_executable=sys.executable,
        )
        ctx.app.state.collector_status = status
        return {"installed": status.installed, **status.as_dict()}

    @router.post("/api/sync/run")
    def sync_run() -> dict[str, Any]:
        """手动跑一次增量同步（采集 → 入库 → 计量 → 限额 → 提醒）。

        手动同步会重新从 0% 展示一整轮流水线；后台自动轮询在首轮完成后
        保持 100%，只显示“检查增量消息”，避免 15 秒一次把进度打回起点。
        """
        return ctx.sync_worker.poll_once(restart_progress=True).as_dict()

    @router.get("/api/sync/status")
    def sync_status() -> dict[str, Any]:
        return ctx.sync_worker.snapshot()

    @router.post("/api/sync/start")
    def sync_start() -> dict[str, Any]:
        ctx.sync_worker.start()
        worker = ctx.sync_worker
        return {"running": worker.is_alive(), **worker.snapshot()}

    @router.post("/api/sync/stop")
    def sync_stop() -> dict[str, Any]:
        ctx.sync_worker.stop()
        return {"running": False, **ctx.sync_worker.snapshot()}

    @router.post("/api/sync/catchup")
    def sync_catchup(days: int = 0) -> dict[str, Any]:
        """请求一次补读：回退游标重拉断档期的消息（手机端聊天）。"""
        if days > 0:
            ctx.sync_worker.catchup_days = days
        ctx.sync_worker.request_catchup()
        return ctx.sync_worker.poll_once(restart_progress=True).as_dict()

    return router
