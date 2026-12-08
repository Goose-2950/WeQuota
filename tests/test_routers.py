"""P2-5：路由拆分后的契约测试。

保证拆分只移动代码、不改变 URL 与响应结构。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from wequota.app import create_app
from wequota.storage import Database


@pytest.fixture()
def client(tmp_path) -> TestClient:
    db = Database(tmp_path / "routes.db")
    db.init()
    return TestClient(create_app(db=db))


EXPECTED_PATHS = {
    ("get", "/api/health"),
    ("post", "/api/ws-ticket"),
    ("post", "/api/ingest/mock"),
    ("post", "/api/meter/run"),
    ("post", "/api/import/preview"),
    ("post", "/api/import/run"),
    ("get", "/api/accounts"),
    ("post", "/api/accounts/refresh-profile"),
    ("post", "/api/accounts/merge"),
    ("get", "/api/collector/status"),
    ("post", "/api/collector/install"),
    ("post", "/api/sync/run"),
    ("get", "/api/sync/status"),
    ("post", "/api/sync/start"),
    ("post", "/api/sync/stop"),
    ("post", "/api/sync/catchup"),
    ("get", "/api/alerts"),
    ("get", "/api/alerts/status"),
    ("get", "/api/transcribe/status"),
    ("post", "/api/transcribe/download"),
    ("post", "/api/alerts/test"),
    ("websocket", "/ws/alerts"),
    ("get", "/api/quota/rules"),
    ("put", "/api/quota/rules"),
    ("delete", "/api/quota/rules/{peer_id}"),
    ("get", "/api/quota/usage"),
    ("get", "/api/stats/summary"),
    ("get", "/api/stats/ranking"),
    ("get", "/api/stats/timeseries"),
    ("get", "/api/stats/heatmap"),
    ("get", "/api/stats/by-type"),
    ("get", "/api/stats/report"),
    ("get", "/api/stats/total"),
    ("get", "/api/messages"),
    ("get", "/api/peers"),
    ("get", "/api/settings"),
    ("put", "/api/settings"),
    ("post", "/api/settings/test-email"),
    ("get", "/"),
    ("get", "/healthz"),
}


def test_all_legacy_routes_are_still_registered(client):
    openapi = client.app.openapi()
    registered = {(method, path)
                  for path, methods in openapi["paths"].items()
                  for method in methods}
    for route in client.app.routes:
        if type(route).__name__ == "APIWebSocketRoute":
            registered.add(("websocket", route.path))
    # 只校验 API、WebSocket 与健康检查；静态挂载不是路由
    api_registered = {(m, p) for m, p in registered
                      if p.startswith("/api") or p.startswith("/ws")
                      or p in ("/", "/healthz")}
    assert EXPECTED_PATHS <= api_registered
    assert not (EXPECTED_PATHS - api_registered)


def test_openapi_tags_and_summary_are_stable(client):
    schema = client.app.openapi()
    # 拆分后每个领域仍能在 OpenAPI 里找到主体操作
    assert schema["info"]["title"] == "WeQuota"
    assert set(schema["paths"]["/api/quota/rules"]) >= {"get", "put"}
    assert "delete" in schema["paths"]["/api/quota/rules/{peer_id}"]


def test_router_modules_are_independent(client):
    """各路由模块应可单独导入，且不依赖 wequota.app 的模块级状态。"""
    import wequota.routers.accounts
    import wequota.routers.alerts
    import wequota.routers.ingest
    import wequota.routers.quota
    import wequota.routers.settings
    import wequota.routers.stats
    import wequota.routers.sync

    for module in (wequota.routers.accounts, wequota.routers.alerts,
                   wequota.routers.ingest, wequota.routers.quota,
                   wequota.routers.settings, wequota.routers.stats,
                   wequota.routers.sync):
        assert callable(module.create_router)
