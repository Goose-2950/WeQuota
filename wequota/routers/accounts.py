"""账号相关路由：列表、资料刷新、合并（P2-5）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import CONFIG_SCHEMA_VERSION
from ..settings import save_values
from .deps import AppContext


class MergeAccountsRequest(BaseModel):
    stable_id: str | None = None
    account_ids: list[str] = []
    confirm: bool = False
    target_account_id: str | None = None


def create_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()

    def _refresh_profiles(account_ids: list[str] | None = None) -> list[dict[str, Any]]:
        """探测本机账号资料并写库；只在显式刷新或启动任务里调用。

        读取 `~/.wechat-cli` 与 contact.db 属于磁盘 IO，不能放在 GET 请求里，
        否则缓存/重试/并发会把写操作放大并阻塞请求（P1-3）。
        """
        items = ctx.db.list_accounts()
        if account_ids:
            wanted = set(account_ids)
            items = [i for i in items if i.get("account_id") in wanted]
        for item in items:
            profile = ctx.detect_profile(item["account_id"])
            if not profile:
                continue
            ctx.db.upsert_account(
                item["account_id"],
                display_name=profile.get("display_name", ""),
                wechat_id=profile.get("wechat_id", ""),
                avatar_url=profile.get("avatar_url", ""),
                stable_id=profile.get("stable_id", ""),
            )
            for key in ("display_name", "wechat_id", "avatar_url", "stable_id"):
                if profile.get(key):
                    item[key] = profile[key]
        return items

    @router.get("/api/accounts")
    def list_accounts() -> dict[str, Any]:
        """库里出现过的微信账号（多微信号隔离，大屏可切换）。

        纯读接口：资料为空时前端用 account_id 兜底；需要补全头像/昵称请调用
        `POST /api/accounts/refresh-profile`。
        """
        return {"items": ctx.db.list_accounts(),
                "default": ctx.app.state.default_account_id}

    @router.post("/api/accounts/refresh-profile")
    def refresh_account_profile(account_id: str | None = None) -> dict[str, Any]:
        """显式刷新账号资料（读本机 wechat-cli 配置）；GET /api/accounts 不再写库。"""
        ids = [account_id] if account_id else None
        return {"items": _refresh_profiles(ids)}

    @router.post("/api/accounts/merge")
    def merge_accounts(req: MergeAccountsRequest) -> dict[str, Any]:
        """把同一稳定身份的历史别名合并到“最新账号”（用户确认后执行）。

        这是 C+A 方案：稳定 wxid 负责识别，用户点击确认负责授权；不会自动调用。
        """
        if not req.confirm:
            raise HTTPException(status_code=400, detail="合并账号需要 confirm=true")
        items = _refresh_profiles()
        if req.account_ids:
            # 方案 A 的手动确认：允许用户选择无法由当前缓存自动识别的旧别名。
            wanted = set(req.account_ids)
            group = [item for item in items if item["account_id"] in wanted]
        else:
            group = [item for item in items
                     if req.stable_id and item.get("stable_id") == req.stable_id]
        if len(group) < 2:
            raise HTTPException(status_code=400, detail="至少选择两个需要合并的账号")
        by_id = {item["account_id"]: item for item in group}
        if req.target_account_id:
            target = by_id.get(req.target_account_id)
            if target is None:
                raise HTTPException(status_code=400, detail="目标账号不在同身份组中")
        else:
            target = max(
                group,
                key=lambda item: (
                    item.get("last_message_at") or "",
                    item.get("last_sync_at") or "",
                    item.get("updated_at") or "",
                    int(item.get("messages") or 0),
                ),
            )
        target_id = target["account_id"]
        sources = [item["account_id"] for item in group if item["account_id"] != target_id]
        # P1-5：合并会迁移 account_id 与游标，必须避免同步线程同时写库。
        was_running = ctx.sync_worker.is_alive()
        if was_running:
            ctx.sync_worker.stop()
        try:
            result = ctx.db.merge_accounts(sources, target_id)
            # 重新按消息计算 target 的额度用量；合并后的历史事件不再重复提醒。
            engine = ctx.engine_for(target_id)
            engine.run_pending()
            ctx.sync_worker.quota = engine
            ctx.sync_worker.account_id = target_id
            if hasattr(ctx.sync_worker.collector, "account_id"):
                ctx.sync_worker.collector.account_id = target_id
            ctx.app.state.default_account_id = target_id
            ctx.collector_config.account_id = target_id
            if ctx.config_path:
                save_values(ctx.config_path, ctx.settings_bundle, CONFIG_SCHEMA_VERSION)
        finally:
            if was_running:
                ctx.sync_worker.start()
        return {
            "ok": True,
            "target": target_id,
            "merged": result["sources"],
            "messages_moved": result["messages"],
            "accounts": ctx.db.list_accounts(),
            "sync_paused": was_running,
        }

    return router
