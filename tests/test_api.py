"""FastAPI 空壳 API 测试。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from wequota.app import create_app
from wequota.storage import Database

NOW = datetime(2026, 10, 12, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture()
def db(tmp_path) -> Database:
    d = Database(tmp_path / "api.db")
    d.init()
    return d


@pytest.fixture()
def client(db) -> TestClient:
    app = create_app(db=db)
    return TestClient(app)


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["service"] == "WeQuota"


def test_mock_ingest_then_list(client):
    r = client.post("/api/ingest/mock")
    assert r.status_code == 200
    assert r.json()["inserted"] > 0
    listed = client.get("/api/messages").json()
    assert len(listed["items"]) > 0


def test_messages_filter_by_peer(client):
    client.post("/api/ingest/mock")
    items = client.get("/api/messages", params={"peer_id": "wxid_bob"}).json()["items"]
    assert items and all(i["peer_id"] == "wxid_bob" for i in items)


def test_messages_filter_by_time_range(client):
    client.post("/api/ingest/mock")
    items = client.get(
        "/api/messages",
        params={"start": (NOW - timedelta(hours=5)).isoformat(),
                "end": (NOW + timedelta(hours=1)).isoformat()},
    ).json()["items"]
    assert isinstance(items, list)


def test_messages_exclude_groups(client):
    client.post("/api/ingest/mock")
    items = client.get("/api/messages").json()["items"]
    assert all("@chatroom" not in i["peer_id"] for i in items)


def test_ingest_then_all_messages_are_metered(client):
    """M2：入库后自动跑计量，所有计量类型消息都有 token_count。"""
    client.post("/api/ingest/mock")
    items = client.get("/api/messages", params={"limit": 100}).json()["items"]
    metered = [i for i in items if i["msg_type"] not in ("file", "other")]
    assert metered and all(i["token_count"] is not None for i in metered)


def test_token_total_is_reported(client):
    client.post("/api/ingest/mock")
    total = client.get("/api/stats/total").json()["tokens"]
    assert total > 0


def test_total_uses_default_account_not_hardcoded(db):
    """P1-8：/api/stats/total 不传账号时应使用默认账号。"""
    from wequota.contracts import MessageEnvelope

    msg = MessageEnvelope(account_id="accA", msg_id="a1", peer_id="p1",
                          direction="recv", msg_type="text", timestamp=NOW, text="x")
    msg.token_count = 42
    db.upsert_messages([msg])
    db.upsert_messages([MessageEnvelope(
        account_id="wxid_demo", msg_id="d1", peer_id="p1",
        direction="recv", msg_type="text", timestamp=NOW, text="x")])

    client = TestClient(create_app(db=db, account_id="accA"))
    assert client.get("/api/stats/total").json()["tokens"] == 42
    assert client.get("/api/stats/total",
                      params={"account_id": "wxid_demo"}).json()["tokens"] == 0


def test_peers_endpoint(client):
    client.post("/api/ingest/mock")
    peers = client.get("/api/peers").json()["items"]
    names = {p["peer_id"] for p in peers}
    assert "wxid_alice" in names


def test_peers_endpoint_supports_search_and_paging(client):
    """P2-7：q/limit/offset 可分页搜索，不传 limit 时仍是全量。"""
    client.post("/api/ingest/mock")
    all_peers = client.get("/api/peers").json()["items"]

    page = client.get("/api/peers", params={"limit": 1}).json()
    assert len(page["items"]) == 1
    assert page["limit"] == 1 and page["offset"] == 0
    assert page["items"][0]["peer_id"] == all_peers[0]["peer_id"]

    second = client.get("/api/peers", params={"limit": 1, "offset": 1}).json()["items"]
    assert second[0]["peer_id"] == all_peers[1]["peer_id"]

    hit = client.get("/api/peers", params={"q": "Alice"}).json()["items"]
    assert [p["peer_id"] for p in hit] == ["wxid_alice"]


def test_messages_endpoint_paginates_with_cursor(db):
    """P2-8：after_id 游标翻页无重复无遗漏，total 是真实总数。"""
    from wequota.contracts import MessageEnvelope

    msgs = [MessageEnvelope(
        account_id="accA", msg_id=f"m{i}", peer_id="p1", direction="recv",
        msg_type="text", timestamp=NOW.replace(microsecond=i), text="x")
        for i in range(5)]
    db.upsert_messages(msgs)
    client = TestClient(create_app(db=db, account_id="accA"))

    first = client.get("/api/messages", params={"limit": 2}).json()
    assert len(first["items"]) == 2
    assert first["total"] == 5 and first["returned"] == 2

    seen = [i["id"] for i in first["items"]]
    cursor = first["next_after_id"]
    while cursor:
        page = client.get("/api/messages",
                          params={"limit": 2, "after_id": cursor}).json()
        if not page["items"]:
            break
        seen.extend(i["id"] for i in page["items"])
        cursor = page["next_after_id"]

    assert seen == sorted(seen)
    assert len(seen) == len(set(seen)) == 5
    assert client.get("/api/messages").json()["total"] == 5


def test_messages_endpoint_defaults_to_default_account(db):
    """P0-6：不带 account_id 时只返回默认账号，不跨账号泄露。"""
    from wequota.contracts import MessageEnvelope

    db.upsert_messages([
        MessageEnvelope(account_id="accA", msg_id="a1", peer_id="peer_a",
                        direction="recv", msg_type="text", timestamp=NOW, text="a"),
        MessageEnvelope(account_id="accB", msg_id="b1", peer_id="peer_b",
                        direction="recv", msg_type="text", timestamp=NOW, text="b"),
    ])
    client = TestClient(create_app(db=db, account_id="accA"))
    items = client.get("/api/messages").json()["items"]
    assert {i["account_id"] for i in items} == {"accA"}

    # 显式传其它账号仍可查询该账号
    other = client.get("/api/messages", params={"account_id": "accB"}).json()["items"]
    assert {i["account_id"] for i in other} == {"accB"}
