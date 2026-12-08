"""限额引擎：把消息 token 按「事件时间」归到统计窗口，判断是否超限。

核心规则（对应方案 v0.3）：
- 每联系人一条规则：窗口类型（日/周/月/自定义区间）+ 额度
- 消息 token 落入「消息发生时间」所属窗口；跨窗口自动分开累计（按 window_start 分键存储）
- 80% 预警、100% 超限，同一窗口同一档位只提醒一次
- 补录（手机聊天在 PC 重新登录后补读）落入已过窗口：只更新统计，不补发提醒
- 实时改额：改完立即重新评估；调低导致已超限时立刻触发一次提醒
- 自定义窗口过期：规则自动置为 disabled
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Iterable

from pydantic import BaseModel, Field, computed_field, model_validator

from .contracts import MessageEnvelope
from .storage import Database

WINDOW_TYPES = ("daily", "weekly", "monthly", "custom")


class AlertLevel(str, Enum):
    WARN = "warn"        # 达到预警比例（默认 80%）
    EXCEEDED = "exceeded"  # 已超限


class QuotaRule(BaseModel):
    account_id: str = "wxid_demo"
    peer_id: str
    peer_name: str = ""
    window_type: str = "daily"
    custom_start: datetime | None = None
    custom_end: datetime | None = None
    limit_tokens: int = Field(gt=0)
    warn_ratio: float = Field(default=0.8, gt=0, le=1)
    enabled: bool = True

    @model_validator(mode="after")
    def _check_window(self) -> "QuotaRule":
        if self.window_type not in WINDOW_TYPES:
            raise ValueError(f"window_type 必须是 {WINDOW_TYPES} 之一")
        if self.window_type == "custom" and not (self.custom_start and self.custom_end):
            raise ValueError("custom 窗口必须提供 custom_start 与 custom_end")
        return self


class Usage(BaseModel):
    peer_id: str
    peer_name: str = ""
    window_start: datetime | None = None
    window_end: datetime | None = None
    used: int = 0
    limit: int | None = None
    ratio: float = 0.0
    is_backfill_only: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def remaining(self) -> int | None:
        return None if self.limit is None else max(self.limit - self.used, 0)


class AlertEvent(BaseModel):
    account_id: str
    peer_id: str
    peer_name: str = ""
    level: AlertLevel
    used: int = 0
    limit: int = 0
    ratio: float = 0.0
    window_start: datetime | None = None
    window_end: datetime | None = None
    alert_id: int | None = None   # 对应 alert_logs.id，供提醒通道回填投递结果
    # 资金事件（转账 / 红包）专用：level 固定为 WARN，used/limit 语义不适用
    kind: str | None = None       # transfer / red_packet
    amount_yuan: float | None = None

    def is_money_event(self) -> bool:
        return self.kind in ("transfer", "red_packet")

    def message(self) -> str:
        if self.is_money_event():
            return self._money_message()
        pct = f"{self.ratio * 100:.0f}%"
        verb = "已超出限额" if self.level == AlertLevel.EXCEEDED else "即将达到限额"
        return (f"{self.peer_name or self.peer_id} {verb}：{self.used}/{self.limit} token（{pct}）")

    def _money_message(self) -> str:
        who = self.peer_name or self.peer_id
        label = "转账" if self.kind == "transfer" else "红包"
        if self.amount_yuan is not None:
            amount = f"¥{self.amount_yuan:.2f}"
            return f"{who} 给你发来一笔{label}：{amount}"
        return f"{who} 给你发来一个{label}（金额需在微信内查看）"


def money_alert_event(account_id: str, peer_id: str, peer_name: str,
                      kind: str, amount_yuan: float | None) -> AlertEvent:
    """构造一条资金事件提醒。"""
    return AlertEvent(
        account_id=account_id, peer_id=peer_id, peer_name=peer_name,
        level=AlertLevel.WARN, kind=kind, amount_yuan=amount_yuan,
    )


def _local(dt: datetime) -> datetime:
    return dt.astimezone() if dt.tzinfo else dt.replace(tzinfo=datetime.now().astimezone().tzinfo)


def _coerce_datetime(value: Any) -> datetime:
    """数据库行可能是字符串，API 层可能是 datetime，统一处理。"""
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def resolve_window(rule: QuotaRule, at: datetime) -> tuple[datetime, datetime] | None:
    """返回 at 时刻所属窗口的 [start, end)；自定义窗口不在区间内则 None。"""
    t = _local(at)
    if rule.window_type == "daily":
        start = t.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)
    if rule.window_type == "weekly":
        start = (t - timedelta(days=t.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=7)
    if rule.window_type == "monthly":
        start = t.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, next_month
    # custom
    start, end = _local(rule.custom_start), _local(rule.custom_end)  # type: ignore[arg-type]
    if start <= t <= end:
        return start, end
    return None


class QuotaEngine:
    def __init__(self, db: Database, account_id: str = "wxid_demo",
                 default_limit_tokens: int = 0):
        self.db = db
        self.account_id = account_id
        # 未单独设规则的联系人按这个额度评估（0 = 不设默认，保持「没规则就不提醒」）
        self.default_limit_tokens = int(default_limit_tokens or 0)

    def _fallback_rule(self, peer_id: str, peer_name: str = "") -> "QuotaRule | None":
        if self.default_limit_tokens <= 0:
            return None
        return QuotaRule(account_id=self.account_id, peer_id=peer_id, peer_name=peer_name,
                         window_type="daily", limit_tokens=self.default_limit_tokens)

    # ---------- 规则管理 ----------

    def set_rule(self, rule: QuotaRule, now: datetime | None = None) -> list[AlertEvent]:
        """保存规则并立即重新评估当前窗口（实时改额生效）。返回触发的提醒事件。"""
        now = now or datetime.now().astimezone()
        old = self.db.get_rule(rule.account_id, rule.peer_id)
        stored = rule.model_dump()
        stored["custom_start"] = rule.custom_start.isoformat() if rule.custom_start else None
        stored["custom_end"] = rule.custom_end.isoformat() if rule.custom_end else None

        # 自定义窗口已过期 → 自动失效
        if rule.window_type == "custom" and rule.custom_end and _local(rule.custom_end) < now:
            rule.enabled = False
            stored["enabled"] = False
        self.db.upsert_rule(stored)

        if not rule.enabled:
            return []
        window_changed = bool(old) and self._window_changed(old, rule)
        if window_changed:
            # P1-9：窗口类型/自定义区间变化会改变用量主键，旧窗口的 token 不会
            # 自动迁移到新窗口。清空该 peer 的用量并重置计量标记，下面 run_pending
            # 会按消息重新累计到新窗口。
            self.db.reset_quota_state(rule.account_id, rule.peer_id)
        elif old and int(old["limit_tokens"]) != rule.limit_tokens:
            # 额度变化后重置提醒标记，避免旧档位抑制新额度下的提醒
            window = resolve_window(rule, now)
            if window:
                self._reset_alert_flags(rule.peer_id, window[0])
        # 新规则/改额后，把此前未计入的历史消息补计进窗口。
        # 只补计当前 peer：用户改 A 的额度不应顺带把 B 积压的消息计入并触发提醒（P1-6）。
        # 注意：补计过程本身就可能触发提醒，必须把事件带出去，否则会「记了日志却没投递」
        events = self.run_pending(now=now, peer_id=rule.peer_id)
        events.extend(self._evaluate(rule, now))
        return events

    @staticmethod
    def _window_changed(old: dict[str, Any], rule: QuotaRule) -> bool:
        """窗口定义是否变化（类型或自定义区间）——变了就要重建用量（P1-9）。"""
        if old.get("window_type") != rule.window_type:
            return True
        if rule.window_type != "custom":
            return False

        def _norm(value: Any) -> str:
            return _local(_coerce_datetime(value)).isoformat() if value else ""

        return (_norm(old.get("custom_start")) != _norm(rule.custom_start)
                or _norm(old.get("custom_end")) != _norm(rule.custom_end))

    def get_rule(self, peer_id: str) -> QuotaRule | None:
        row = self.db.get_rule(self.account_id, peer_id)
        return self._rule_from_row(row) if row else None

    def list_rules(self) -> list[QuotaRule]:
        return [self._rule_from_row(r) for r in self.db.list_rules(self.account_id)]

    def delete_rule(self, peer_id: str) -> None:
        self.db.delete_rule(self.account_id, peer_id)

    @staticmethod
    def _rule_from_row(row: dict[str, Any]) -> QuotaRule:
        return QuotaRule(
            account_id=row["account_id"], peer_id=row["peer_id"], peer_name=row["peer_name"],
            window_type=row["window_type"],
            custom_start=datetime.fromisoformat(row["custom_start"]) if row["custom_start"] else None,
            custom_end=datetime.fromisoformat(row["custom_end"]) if row["custom_end"] else None,
            limit_tokens=row["limit_tokens"], warn_ratio=row["warn_ratio"],
            enabled=bool(row["enabled"]),
        )

    # ---------- 计入用量 ----------

    def apply_message(self, message: MessageEnvelope, now: datetime | None = None) -> list[AlertEvent]:
        """把一条已计量消息的 token 计入其发生时间所属窗口。"""
        now = now or datetime.now().astimezone()
        tokens = message.token_count or 0
        return self._apply(message.peer_id, message.peer_name, tokens, message.timestamp, now)

    def apply_metered(self, row: dict[str, Any], now: datetime | None = None) -> list[AlertEvent]:
        """把数据库中一行已计量消息计入窗口（供流水线批量调用）。"""
        now = now or datetime.now().astimezone()
        event_time = _coerce_datetime(row["timestamp"])
        return self._apply(row["peer_id"], row.get("peer_name", ""),
                           row.get("token_count") or 0, event_time, now)

    def run_pending(self, limit: int = 500, now: datetime | None = None,
                    peer_id: str | None = None) -> list[AlertEvent]:
        """把当前账号中已具备额度条件的已计量消息批量处理（幂等）。

        只扫描「已有启用规则」或「无规则但开了默认额度」的联系人，
        无规则/停用规则的消息留在队列里，不会把扫描窗口占满。
        `peer_id` 用于「保存单条规则时只补计该联系人」（P1-6）。

        一批消息的用量累加与 `quota_applied` 标记在同一个事务里完成（P2-1），
        避免每条消息两次提交；评估在写入之后进行，保证提醒看到最新用量。
        """
        now = now or datetime.now().astimezone()
        rows = self.db.pending_quota_messages(
            self.account_id, limit=limit,
            include_unruled=self.default_limit_tokens > 0,
            peer_id=peer_id,
        )
        entries: list[tuple[str, str, datetime, int, bool]] = []
        applied_ids: list[int] = []
        to_evaluate: dict[str, QuotaRule] = {}
        for row in rows:
            planned = self._plan_usage(row, now)
            if planned is None:
                continue
            rule, window, backfill = planned
            entries.append((rule.account_id, row["peer_id"], window[0],
                            int(row.get("token_count") or 0), backfill))
            applied_ids.append(row["id"])
            if not backfill:
                to_evaluate[rule.peer_id] = rule

        self.db.apply_usage_batch(entries, applied_ids)
        events: list[AlertEvent] = []
        for rule in to_evaluate.values():
            events.extend(self._evaluate(rule, now))
        return events

    def _plan_usage(self, row: dict[str, Any],
                    now: datetime) -> tuple[QuotaRule, tuple[datetime, datetime], bool] | None:
        """预计算一条消息应计入的规则/窗口，不写库。"""
        peer_id = row["peer_id"]
        tokens = int(row.get("token_count") or 0)
        rule = self.get_rule(peer_id) or self._fallback_rule(peer_id, row.get("peer_name", ""))
        if rule is None or not rule.enabled or tokens <= 0:
            return None
        event_time = _coerce_datetime(row["timestamp"])
        window = resolve_window(rule, event_time)
        if window is None:
            return None
        current = resolve_window(rule, now)
        is_past_window = current is not None and window[0] < current[0]
        return rule, window, is_past_window

    def _apply(self, peer_id: str, peer_name: str, tokens: int,
               event_time: datetime, now: datetime) -> list[AlertEvent]:
        rule = self.get_rule(peer_id) or self._fallback_rule(peer_id, peer_name)
        if rule is None or not rule.enabled or tokens <= 0:
            return []

        window = resolve_window(rule, event_time)
        if window is None:
            return []  # 不在自定义区间内，忽略
        current = resolve_window(rule, now)
        is_past_window = current is not None and window[0] < current[0]

        self.db.add_usage(rule.account_id, peer_id, window[0], tokens, backfill=is_past_window)
        if is_past_window:
            # 补录进已过窗口：只更新统计，不翻旧账发提醒
            return []
        return self._evaluate(rule, now)

    # ---------- 查询与评估 ----------

    def usage(self, peer_id: str, at: datetime | None = None,
              now: datetime | None = None) -> Usage:
        now = now or datetime.now().astimezone()
        at = at or now
        rule = self.get_rule(peer_id) or self._fallback_rule(peer_id)
        if rule is None:
            return Usage(peer_id=peer_id)
        window = resolve_window(rule, at) or resolve_window(rule, now)
        if window is None:
            return Usage(peer_id=peer_id, peer_name=rule.peer_name, limit=rule.limit_tokens)
        row = self.db.get_usage(rule.account_id, peer_id, window[0]) or {}
        used = int(row.get("used_tokens", 0) or 0)
        backfill_only = bool(row.get("backfill_only", 0))
        ratio = used / rule.limit_tokens if rule.limit_tokens else 0.0
        return Usage(
            peer_id=peer_id, peer_name=rule.peer_name, window_start=window[0],
            window_end=window[1], used=used, limit=rule.limit_tokens,
            ratio=ratio, is_backfill_only=backfill_only,
        )

    def usage_many(self, peer_ids: Iterable[str], at: datetime | None = None,
                   now: datetime | None = None) -> dict[str, Usage]:
        """批量取多个联系人的额度状态（P2-9，避免排行榜逐个 N+1 查询）。

        规则与用量各查一次数据库，之后在内存里按窗口拼接。
        """
        now = now or datetime.now().astimezone()
        at = at or now
        peers = list(dict.fromkeys(peer_ids))
        if not peers:
            return {}
        rules = {r["peer_id"]: self._rule_from_row(r)
                 for r in self.db.list_rules(self.account_id)
                 if r["peer_id"] in set(peers)}
        window_keys: list[tuple[str, QuotaRule, tuple[datetime, datetime] | None]] = []
        for peer_id in peers:
            rule = rules.get(peer_id) or self._fallback_rule(peer_id)
            window = resolve_window(rule, at) or resolve_window(rule, now) if rule else None
            window_keys.append((peer_id, rule, window))
        wanted = {(rule.account_id, peer_id, window[0])
                  for peer_id, rule, window in window_keys if rule and window}
        usage_rows = self.db.get_usage_many(wanted)

        result: dict[str, Usage] = {}
        for peer_id, rule, window in window_keys:
            if rule is None:
                result[peer_id] = Usage(peer_id=peer_id)
                continue
            if window is None:
                result[peer_id] = Usage(peer_id=peer_id, peer_name=rule.peer_name,
                                        limit=rule.limit_tokens)
                continue
            row = usage_rows.get((rule.account_id, peer_id, window[0])) or {}
            used = int(row.get("used_tokens", 0) or 0)
            ratio = used / rule.limit_tokens if rule.limit_tokens else 0.0
            result[peer_id] = Usage(
                peer_id=peer_id, peer_name=rule.peer_name, window_start=window[0],
                window_end=window[1], used=used, limit=rule.limit_tokens,
                ratio=ratio, is_backfill_only=bool(row.get("backfill_only", 0)),
            )
        return result

    def _evaluate(self, rule: QuotaRule, now: datetime) -> list[AlertEvent]:
        window = resolve_window(rule, now)
        if window is None:
            return []
        row = self.db.get_usage(rule.account_id, rule.peer_id, window[0])
        if not row:
            return []
        used = int(row["used_tokens"] or 0)
        threshold = rule.limit_tokens
        if used >= threshold:
            # 已超限就不再降级发预警，避免同一窗口出现「先超限后预警」的倒挂提醒
            if row["alerted_over"]:
                return []
            return self._emit(rule, used, AlertLevel.EXCEEDED, window)
        if used >= threshold * rule.warn_ratio and not row["alerted_warn"]:
            return self._emit(rule, used, AlertLevel.WARN, window)
        return []

    def _emit(self, rule: QuotaRule, used: int, level: AlertLevel,
              window: tuple[datetime, datetime]) -> list[AlertEvent]:
        self.db.mark_alerted(rule.account_id, rule.peer_id, window[0], level.value)
        alert_id = self.db.log_alert(rule.account_id, rule.peer_id, level.value, used,
                                     rule.limit_tokens, window[0])
        return [AlertEvent(
            account_id=rule.account_id, peer_id=rule.peer_id, peer_name=rule.peer_name,
            level=level, used=used, limit=rule.limit_tokens,
            ratio=used / rule.limit_tokens, window_start=window[0], window_end=window[1],
            alert_id=alert_id,
        )]

    def _reset_alert_flags(self, peer_id: str, window_start: datetime) -> None:
        self.db.reset_alert_flags(self.account_id, peer_id, window_start)
