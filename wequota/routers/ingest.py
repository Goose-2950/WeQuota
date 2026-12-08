"""入库、计量与备份导入路由（P2-5）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, Request

from ..collector.mock import MockCollector
from ..importer import import_rows, load_text
from ..ingestion import Ingestor
from .deps import AppContext


def create_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()

    @router.post("/api/ingest/mock")
    def ingest_mock(account_id: str | None = None) -> dict[str, Any]:
        """演示数据入口：用 mock 采集器驱动链路（未接入 wechat-cli 时使用）。

        接入真实采集后可关掉（config.json → app.allow_mock_ingest = false），
        避免误触把演示数据写进真实统计。不传账号时落到应用默认账号（P1-15）。
        """
        if not ctx.app_config.allow_mock_ingest:
            raise HTTPException(
                status_code=403,
                detail="演示数据入口已关闭（config.json → app.allow_mock_ingest = false）",
            )
        account = ctx.account_of(account_id)
        inserted = Ingestor(ctx.db, account_id=account).run(MockCollector(account_id=account))
        metered = ctx.pipeline.run_until_drained()
        events = ctx.engine_for(account).run_pending()
        return {"inserted": inserted, "metered": metered,
                "messages": ctx.db.count_messages(), **ctx.run_quota(events)}

    @router.post("/api/meter/run")
    def run_metering(account_id: str | None = None) -> dict[str, Any]:
        """手动计量：流水线跨账号计量，额度评估只落到请求账号（P1-15）。

        P2-12：计量流水线自带锁，与后台同步串行，不会重复处理同一批消息。
        """
        metered = ctx.pipeline.run_until_drained()
        engine = ctx.engine_for(ctx.account_of(account_id))
        return {"metered": metered, **ctx.run_quota(engine.run_pending())}

    async def _read_upload(request: Request, filename: str) -> tuple[list[dict] | None, str]:
        """读上传内容：文件名从 X-Filename 头取，正文用原始 body（不引入 multipart 依赖）。"""
        suffix = Path(filename).suffix or ".json"
        text = (await request.body()).decode("utf-8-sig", errors="replace")
        try:
            return load_text(text, suffix), ""
        except ValueError as exc:
            return None, str(exc)

    @router.post("/api/import/preview")
    async def import_preview(request: Request, account_id: str | None = None,
                             filename: str = Header(default="", alias="X-Filename")) -> dict:
        """试解析备份文件：报告能解析多少 / 跳过多少 / 错误哪些，不写库。"""
        rows, error = await _read_upload(request, filename)
        if error:
            return {"ok": False, "error": error}
        report = import_rows(rows, db=ctx.db, account_id=ctx.account_of(account_id),
                             source=filename, dry_run=True)
        return {"ok": report.ok(), **report.as_dict()}

    @router.post("/api/import/run")
    async def import_run(request: Request, account_id: str | None = None,
                         dry_run: bool = Query(default=False),
                         filename: str = Header(default="", alias="X-Filename")) -> dict:
        """正式导入：入库 + 计量 + 限额评估（dry_run=true 只解析不写库）。"""
        rows, error = await _read_upload(request, filename)
        if error:
            return {"ok": False, "error": error}
        account = ctx.account_of(account_id)
        report = import_rows(rows, db=ctx.db, account_id=account, source=filename,
                             dry_run=dry_run, pipeline=ctx.pipeline,
                             quota=ctx.engine_for(account))
        if not dry_run:
            ctx.db.upsert_account(account)
        return {"ok": report.ok(), **report.as_dict(), "messages": ctx.db.count_messages()}

    return router
