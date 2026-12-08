"""设置路由（P2-5）。"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from fastapi import APIRouter

from ..alerting import EmailChannel
from ..config import CONFIG_SCHEMA_VERSION
from ..quota import AlertEvent, AlertLevel
from ..settings import apply_values, read_values, save_values, schema_dict
from .deps import AppContext


def create_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()

    def _sync_runtime(changed: list[str]) -> None:
        """让能热更新的部分立刻生效。

        提醒类改的就是启动时那几个配置对象本身（各通道持有同一份引用），已经生效；
        这里只处理「值被复制到别处」的默认额度——限额引擎和同步线程各存了一份。
        """
        if "quota.default_limit_tokens" not in changed:
            return
        limit = int(ctx.app.state.quota_config.default_limit_tokens or 0)
        for engine in ctx.engines_all():
            engine.default_limit_tokens = limit
        worker = getattr(ctx.app.state, "sync_worker", None)
        if worker is not None:
            worker.quota_default_limit = limit
            if getattr(worker, "quota", None) is not None:
                worker.quota.default_limit_tokens = limit

    @router.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        """返回字段结构（schema）+ 当前值；秘密字段已掩码。"""
        return {
            **schema_dict(),
            "values": read_values(ctx.settings_bundle),
            "config_path": str(getattr(ctx.app.state, "config_path", "") or ""),
        }

    @router.put("/api/settings")
    def put_settings(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """保存设置：原地改配置对象 → 热更新 → 写回 config.json。"""
        bundle = ctx.settings_bundle
        values = ((payload or {}).get("values") or {})
        changed, restart, errors = apply_values(bundle, values)
        if changed:
            _sync_runtime(changed)
            path = getattr(ctx.app.state, "config_path", None) or ""
            if path:
                try:
                    save_values(path, bundle, CONFIG_SCHEMA_VERSION)
                except OSError as exc:
                    errors.append(f"写入 {path} 失败：{exc}")
        return {
            "saved": bool(changed) and not errors,
            "changed": changed,
            "restart_required": sorted({k.split(".", 1)[0] for k in restart}),
            "errors": errors,
            "values": read_values(bundle),
        }

    @router.post("/api/settings/test-email")
    def test_email(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """真发一封测试邮件验证 SMTP。

        body 里的 `values` 只用于这一次尝试（未保存的配置也能先验证），不会落盘。
        """
        payload = payload or {}
        base = ctx.app.state.alert_config
        cfg = replace(base)
        tmp_bundle = dict(ctx.settings_bundle)
        tmp_bundle["alert"] = cfg
        _, _, errors = apply_values(tmp_bundle, payload.get("values") or {})
        if errors:
            return {"ok": False, "message": "；".join(errors)}
        # 测试时不看开关：用户可能还没保存「启用邮件提醒」就想先验证能不能发通
        cfg.email_enabled = True
        if not cfg.email_configured:
            return {"ok": False, "message": "还没填 SMTP 服务器或收件人"}
        channel = EmailChannel(cfg)
        event = AlertEvent(
            account_id=ctx.app.state.default_account_id,
            peer_id="wequota_test", peer_name="WeQuota 测试",
            level=AlertLevel("warn"), used=0, limit=1, ratio=0.0,
        )
        ok = channel.send(event)
        return {
            "ok": ok,
            "message": ("已发送，请查收收件箱（没看到就翻下垃圾邮件）" if ok
                        else f"发送失败：{channel.last_error or '未知原因'}"),
        }

    return router
