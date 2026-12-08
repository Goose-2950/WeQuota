"""额度规则与用量路由（P2-5）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..quota import QuotaRule
from .deps import AppContext


def create_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/quota/rules")
    def list_rules(account_id: str | None = None) -> dict[str, Any]:
        engine = ctx.engine_for(ctx.account_of(account_id))
        return {"items": [r.model_dump(mode="json") for r in engine.list_rules()]}

    @router.put("/api/quota/rules")
    def set_rule(rule: QuotaRule) -> dict[str, Any]:
        """实时改额：保存后立即重新评估当前窗口，可能触发提醒。"""
        engine = ctx.engine_for(rule.account_id or ctx.app.state.default_account_id)
        events = engine.set_rule(rule)
        return {"rule": rule.model_dump(mode="json"), **ctx.run_quota(events)}

    @router.delete("/api/quota/rules/{peer_id}")
    def delete_rule(peer_id: str, account_id: str | None = None) -> dict[str, Any]:
        ctx.engine_for(ctx.account_of(account_id)).delete_rule(peer_id)
        return {"deleted": peer_id}

    @router.get("/api/quota/usage")
    def quota_usage(peer_id: str | None = None,
                    account_id: str | None = None) -> dict[str, Any]:
        """指定联系人的额度使用情况；不传 peer_id 返回全部有规则的联系人。"""
        engine = ctx.engine_for(ctx.account_of(account_id))
        if peer_id:
            u = engine.usage(peer_id)
            return {"items": [u.model_dump(mode="json")]}
        peers = {r.peer_id for r in engine.list_rules()}
        return {"items": [engine.usage(p).model_dump(mode="json") for p in sorted(peers)]}

    return router
