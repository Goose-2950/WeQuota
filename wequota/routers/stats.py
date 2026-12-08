"""统计、消息与联系人路由（P2-5）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Query

from ..stats import bucketize, by_type, daily_report, heatmap, rank_peers, summarize
from .deps import AppContext


def window(days: int | None) -> tuple[datetime | None, datetime | None]:
    """按「最近 N 天」算统计区间：起点为当天的本地零点，终点为当前时刻。"""
    if not days:
        return None, None
    now = datetime.now().astimezone()
    start = (now - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return start, now


def create_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/stats/summary")
    def stats_summary(days: int | None = 7, peer_id: str | None = None,
                      account_id: str | None = None) -> dict[str, Any]:
        """总览：token 总量、消息数、联系人数、消耗最高的联系人。"""
        account = ctx.account_of(account_id)
        start, end = window(days)
        rows = ctx.db.iter_metered(account, start=start, end=end, peer_id=peer_id)
        data = summarize(rows, start=start, end=end)
        data["alerts"] = ctx.db.count_alerts(account_id=account, start=start, end=end)
        return data

    @router.get("/api/stats/ranking")
    def stats_ranking(days: int | None = 7, limit: int = Query(default=10, ge=1, le=200),
                      account_id: str | None = None) -> dict[str, Any]:
        """联系人 token 消耗排行榜，并合并当前窗口的额度状态（P2-9：批量查用量）。"""
        start, end = window(days)
        engine = ctx.engine_for(ctx.account_of(account_id))
        rows = ctx.db.iter_metered(engine.account_id, start=start, end=end)
        items = rank_peers(rows, limit=limit)
        usages = engine.usage_many([item["peer_id"] for item in items], now=end)
        for item in items:
            usage = usages[item["peer_id"]]
            item.update({
                "used": usage.used, "limit": usage.limit, "ratio": round(usage.ratio, 4),
                "remaining": usage.remaining, "window_start": usage.window_start,
            })
        return {"items": items}

    @router.get("/api/stats/timeseries")
    def stats_timeseries(
        bucket: str = "hour",
        days: int | None = 1,
        peer_id: str | None = None,
        account_id: str | None = None,
    ) -> dict[str, Any]:
        """时段 token 消耗（面积图）：bucket=hour 按小时，bucket=day 按天，空桶自动补 0。"""
        start, end = window(days)
        rows = ctx.db.iter_metered(ctx.account_of(account_id), start=start, end=end,
                                   peer_id=peer_id)
        return {"bucket": bucket, "items": bucketize(rows, bucket=bucket,
                                                     start=start, end=end)}

    @router.get("/api/stats/heatmap")
    def stats_heatmap(year: int | None = None,
                      account_id: str | None = None) -> dict[str, Any]:
        """当前账号的年度消息频率热力图（每个方块一天）。

        年份列表来自数据库中的真实消息时间；不传 year 时优先当前年，
        没有当前年数据则取最近有数据的一年。
        """
        account = ctx.account_of(account_id)
        today = datetime.now().astimezone().date()
        years = ctx.db.message_years(account)
        if not years:
            years = [today.year]
        if year is None or year not in years:
            year = today.year if today.year in years else years[0]

        local = datetime.now().astimezone().tzinfo
        start = datetime(year, 1, 1, tzinfo=local).astimezone(timezone.utc)
        end = datetime(year + 1, 1, 1, tzinfo=local).astimezone(timezone.utc)
        counts = {
            row["date"]: row["count"]
            for row in ctx.db.daily_message_counts(account, start, end)
        }
        data = heatmap(counts, year=year, today=today)
        data["years"] = years
        return data

    @router.get("/api/stats/by-type")
    def stats_by_type(days: int | None = 7, peer_id: str | None = None,
                      account_id: str | None = None) -> dict[str, Any]:
        """各消息类型的 token 占比（饼图）。"""
        start, end = window(days)
        rows = ctx.db.iter_metered(ctx.account_of(account_id), start=start, end=end,
                                   peer_id=peer_id)
        return {"items": by_type(rows)}

    @router.get("/api/stats/report")
    def stats_report(period: str = "week", peer_id: str | None = None,
                     account_id: str | None = None) -> dict[str, Any]:
        """周报 / 月报：每日 token 与消息数 + 区间总量 + 排行榜。"""
        days = 30 if period == "month" else 7
        start, end = window(days)
        rows = ctx.db.iter_metered(ctx.account_of(account_id), start=start, end=end,
                                   peer_id=peer_id)
        items = daily_report(rows, end=end, days=days)
        return {
            "period": period, "items": items,
            "tokens": sum(i["tokens"] for i in items),
            "messages": sum(i["messages"] for i in items),
            "ranking": rank_peers(rows, limit=10),
        }

    @router.get("/api/stats/total")
    def total_tokens(
        account_id: str | None = None,
        peer_id: str | None = None,
    ) -> dict[str, Any]:
        """已计量 token 总量（M5 大屏统计的雏形）。"""
        return {"tokens": ctx.db.total_tokens(ctx.account_of(account_id), peer_id=peer_id)}

    @router.get("/api/messages")
    def list_messages(
        account_id: str | None = None,
        peer_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        msg_type: str | None = None,
        limit: int = Query(default=200, ge=1, le=5000),
        after_id: int | None = Query(default=None, ge=1),
        before_id: int | None = Query(default=None, ge=1),
    ) -> dict[str, Any]:
        """消息列表；`after_id`/`before_id` 为游标，`total` 是过滤条件下的真实总数（P2-8）。"""
        account = ctx.account_of(account_id)
        rows = ctx.db.query_messages(
            account_id=account, peer_id=peer_id, start=start, end=end,
            msg_type=msg_type, limit=limit, after_id=after_id, before_id=before_id,
        )
        items = [
            {
                "id": r["id"],
                "account_id": r["account_id"],
                "peer_id": r["peer_id"],
                "peer_name": r["peer_name"],
                "direction": r["direction"],
                "msg_type": r["msg_type"],
                "timestamp": r["timestamp"].isoformat(),
                "ingested_at": r["ingested_at"].isoformat(),
                "backfill": (r["ingested_at"] - r["timestamp"]).total_seconds() > 300,
                "text": r["text"],
                "token_count": r["token_count"],
                "meter_detail": r["meter_detail"],
            }
            for r in rows
        ]
        return {
            "items": items,
            "total": ctx.db.count_query_messages(account_id=account, peer_id=peer_id,
                                                 start=start, end=end, msg_type=msg_type),
            "returned": len(items),
            "next_after_id": items[-1]["id"] if items else None,
        }

    @router.get("/api/peers")
    def list_peers(account_id: str | None = None,
                   q: str | None = None,
                   limit: int | None = Query(default=None, ge=1, le=5000),
                   offset: int = Query(default=0, ge=0)) -> dict[str, Any]:
        """联系人与消息数；传 `q/limit/offset` 可分页搜索（P2-7）。

        不传 `limit` 时仍返回全量，保持大屏虚拟列表的既有行为。
        """
        account = ctx.account_of(account_id)
        items = ctx.db.list_peer_summaries(account, limit=limit, offset=offset, query=q)
        if limit is None and not q:
            return {"items": items}
        return {"items": items, "limit": limit, "offset": offset, "query": q or ""}

    return router
