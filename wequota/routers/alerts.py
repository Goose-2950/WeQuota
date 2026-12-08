"""告警与语音转写路由（P2-5）。"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..quota import AlertEvent, AlertLevel
from .deps import AppContext

log = logging.getLogger("wequota.app")


def _bearer_token(header: str | None) -> str:
    """从 `Authorization: Bearer xxx` 里取出 token；格式不对返回空串。"""
    value = (header or "").strip()
    if value.lower().startswith("bearer "):
        return value[7:].strip()
    return ""


def create_router(ctx: AppContext, token_matches: Any) -> APIRouter:
    router = APIRouter()

    @router.get("/api/alerts")
    def list_alerts(account_id: str | None = None, limit: int = 50) -> dict[str, Any]:
        """告警历史（含各通道投递回执）；不传账号时只返回默认账号（P1-10）。"""
        return {"items": ctx.db.recent_alerts(account_id=ctx.account_of(account_id),
                                             limit=limit)}

    @router.get("/api/alerts/status")
    def alert_status() -> dict[str, Any]:
        return {"channels": ctx.dispatcher.channel_status()}

    @router.get("/api/transcribe/status")
    def transcribe_status() -> dict[str, Any]:
        """语音转写引擎与模型状态；未启用时给出降级说明。"""
        if ctx.transcriber is None:
            return {"enabled": False, "engine_installed": False, "model_ready": False,
                    "ready": False, "model_size": ctx.whisper_config.model_size,
                    "reason": "语音转写已在配置中关闭"}
        return ctx.transcriber.status()

    @router.post("/api/transcribe/download")
    def download_whisper_model() -> dict[str, Any]:
        """手动触发模型下载（从 hf-mirror），返回是否成功。"""
        if ctx.transcriber is None:
            return {"ok": False, "message": "语音转写未启用"}
        ok, message = ctx.transcriber.download_model()
        return {"ok": ok, "message": message, "status": ctx.transcriber.status()}

    @router.post("/api/alerts/test")
    def test_alert(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """手动触发一条测试提醒，用于验证通道是否配置正确。"""
        payload = payload or {}
        used = int(payload.get("used", 6000))
        limit = int(payload.get("limit", 5000))
        event = AlertEvent(
            account_id=payload.get("account_id", "wxid_demo"),
            peer_id=payload.get("peer_id", "wequota_test"),
            peer_name=payload.get("peer_name", "测试联系人"),
            level=AlertLevel(payload.get("level", "exceeded")),
            used=used, limit=limit, ratio=(used / limit) if limit else 0.0,
        )
        event.alert_id = ctx.db.log_alert(event.account_id, event.peer_id, event.level.value,
                                          used, limit, None)
        return {"event": event.model_dump(mode="json"), **ctx.run_quota([event])}

    @router.websocket("/ws/alerts")
    async def ws_alerts(ws: WebSocket) -> None:
        """数据大屏长连接：连上先回放最近告警，之后实时推送。

        鉴权顺序：一次性 `?ticket=`（推荐）→ `Authorization: Bearer`（非浏览器客户端）。
        旧的 `?token=` 已废弃：长期令牌进 URL 会泄漏到日志与历史记录，直接拒绝。
        """
        if ctx.auth_token:
            if ws.query_params.get("token"):
                log.warning("拒绝使用 ?token= 的 WebSocket 连接（已废弃）")
                await ws.close(code=1008)
                return
            ticket_ok = ctx.tickets.consume(ws.query_params.get("ticket"))
            bearer_ok = token_matches(
                _bearer_token(ws.headers.get("authorization")), ctx.auth_token)
            if not (ticket_ok or bearer_ok):
                await ws.close(code=1008)
                return
        await ws.accept()
        # P1-10：连接时绑定账号；不传时按默认账号只推该账号告警
        ws_account = ws.query_params.get("account_id") or ctx.app.state.default_account_id
        queue = ctx.hub.subscribe(ws_account)
        try:
            for item in ctx.hub.recent(ws_account):
                await ws.send_json(item)
            while True:
                item = await queue.get()
                await ws.send_json(item)
        except WebSocketDisconnect:
            ctx.hub.unsubscribe(queue)
        except Exception:
            ctx.hub.unsubscribe(queue)

    return router
