"""限额引擎的 API 层测试。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from wequota.app import create_app
from wequota.config import QuotaConfig
from wequota.storage import Database


@pytest.fixture()
def db(tmp_path) -> Database:
    d = Database(tmp_path / "qa.db")
    d.init()
    return d


@pytest.fixture()
def client(db) -> TestClient:
    return TestClient(create_app(db=db))


def test_set_rule_then_usage(client):
    client.post("/api/ingest/mock")
    r = client.put("/api/quota/rules", json={"peer_id": "wxid_alice", "peer_name": "Alice",
                                             "window_type": "daily", "limit_tokens": 2000})
    assert r.status_code == 200
    body = client.get("/api/quota/usage", params={"peer_id": "wxid_alice"}).json()
    u = body["items"][0]
    assert u["limit"] == 2000
    assert u["used"] > 0


def test_lowering_limit_via_api_triggers_alert(client):
    client.post("/api/ingest/mock")
    client.put("/api/quota/rules", json={"peer_id": "wxid_alice", "limit_tokens": 10 ** 9})
    r = client.put("/api/quota/rules", json={"peer_id": "wxid_alice", "limit_tokens": 100})
    assert r.json()["alerts"], "调低额度后应立即触发超限提醒"


def test_rules_list_and_delete(client):
    client.put("/api/quota/rules", json={"peer_id": "wxid_bob", "limit_tokens": 500})
    assert len(client.get("/api/quota/rules").json()["items"]) == 1
    client.delete("/api/quota/rules/wxid_bob")
    assert client.get("/api/quota/rules").json()["items"] == []


def test_usage_without_rule_falls_back_to_default_limit(client):
    """M10：开启默认日额度后，没单独设规则的联系人也有限额可比对。"""
    body = client.get("/api/quota/usage", params={"peer_id": "wxid_nobody"}).json()
    assert body["items"][0]["limit"] == QuotaConfig().default_limit_tokens


def test_usage_without_rule_and_without_default_limit_has_no_limit(db):
    app = create_app(db=db, quota_config=QuotaConfig(default_limit_tokens=0))
    body = TestClient(app).get("/api/quota/usage", params={"peer_id": "wxid_nobody"}).json()
    assert body["items"][0]["limit"] is None


def test_frontend_method_saves_rule(client):
    """P0-4：前端按 PUT 保存；这里用同一方法断言接口契约。"""
    r = client.put("/api/quota/rules", json={"peer_id": "wxid_alice",
                                             "window_type": "daily",
                                             "limit_tokens": 1000})
    assert r.status_code == 200
    assert client.post("/api/quota/rules", json={"peer_id": "x",
                                                "limit_tokens": 1}).status_code == 405


def test_delete_rule_is_account_scoped(client):
    """P0-7：切账号后删除只能删当前账号的规则。"""
    client.put("/api/quota/rules", json={"account_id": "accA", "peer_id": "p1",
                                         "limit_tokens": 1000})
    client.put("/api/quota/rules", json={"account_id": "accB", "peer_id": "p1",
                                         "limit_tokens": 2000})

    assert client.delete("/api/quota/rules/p1", params={"account_id": "accB"}).status_code == 200
    a = client.get("/api/quota/rules", params={"account_id": "accA"}).json()["items"]
    b = client.get("/api/quota/rules", params={"account_id": "accB"}).json()["items"]
    assert [r["peer_id"] for r in a] == ["p1"]
    assert b == []


def test_mock_ingest_uses_default_account(db):
    """P1-15：默认账号不是 wxid_demo 时，演示数据应写入默认账号。"""
    client = TestClient(create_app(db=db, account_id="accA"))
    client.post("/api/ingest/mock")
    accounts = {i["account_id"] for i in client.get("/api/accounts").json()["items"]}
    assert accounts == {"accA"}


def test_meter_run_scopes_quota_to_requested_account(db):
    """P1-15：手动计量只评估请求账号的额度。"""
    from datetime import datetime

    from wequota.config import QuotaConfig
    from wequota.contracts import MessageEnvelope

    now = datetime.now().astimezone()
    for account in ("accA", "accB"):
        msg = MessageEnvelope(account_id=account, msg_id=f"{account}-1", peer_id="p1",
                              direction="recv", msg_type="text", timestamp=now, text="x")
        msg.token_count = 100
        db.upsert_messages([msg])

    client = TestClient(create_app(
        db=db, account_id="accA",
        quota_config=QuotaConfig(default_limit_tokens=10_000)))
    client.post("/api/meter/run", params={"account_id": "accB"})

    a = client.get("/api/quota/usage", params={"account_id": "accA",
                                               "peer_id": "p1"}).json()["items"][0]
    b = client.get("/api/quota/usage", params={"account_id": "accB",
                                               "peer_id": "p1"}).json()["items"][0]
    assert a["used"] == 0
    assert b["used"] == 100
