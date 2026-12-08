"""SQLite 存储层测试：建表、幂等入账、补录识别、按时间/联系人查询。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from wequota.contracts import MessageEnvelope
from wequota.storage import Database

TS0 = datetime(2026, 10, 12, 10, 0, 0, tzinfo=timezone.utc)


def env(msg_id: str = "m1", **over) -> MessageEnvelope:
    base = dict(
        account_id="wxid_demo", msg_id=msg_id, peer_id="peer_a", peer_name="Alice",
        direction="send", msg_type="text", timestamp=TS0, text="hello",
    )
    base.update(over)
    return MessageEnvelope(**base)


@pytest.fixture()
def db(tmp_path) -> Database:
    return Database(tmp_path / "test.db")


def test_init_creates_schema_without_error(db):
    db.init()
    assert db.count_messages() == 0


def test_insert_and_query_by_peer(db):
    db.init()
    db.upsert_messages([env("m1"), env("m2", peer_id="peer_b", peer_name="Bob")])
    assert db.count_messages() == 2
    assert len(db.query_messages(peer_id="peer_b")) == 1


def test_duplicate_msg_id_is_idempotent(db):
    """同一条消息重复投递（采集器重跑/补同步）不能重复入账。"""
    db.init()
    db.upsert_messages([env("m1")])
    db.upsert_messages([env("m1"), env("m2")])
    assert db.count_messages() == 2


def test_ingested_at_records_late_arrival(db):
    """手机聊天在 PC 重新登录后被补读：ingested_at 明显晚于 timestamp。"""
    db.init()
    db.upsert_messages([env("late", timestamp=TS0 - timedelta(days=2))])
    row = db.query_messages(peer_id="peer_a")[0]
    assert row["ingested_at"] > row["timestamp"]
    assert db.is_backfill(row["id"]) is True


def test_query_by_time_range_uses_event_time(db):
    db.init()
    db.upsert_messages([
        env("old", timestamp=TS0 - timedelta(days=3)),
        env("new", timestamp=TS0),
    ])
    rows = db.query_messages(start=TS0 - timedelta(hours=1), end=TS0 + timedelta(hours=1))
    assert [r["msg_id"] for r in rows] == ["new"]


def test_multi_account_isolation(db):
    db.init()
    db.upsert_messages([env("a1"), env("b1", account_id="wxid_other")])
    assert len(db.query_messages(account_id="wxid_demo")) == 1
    assert len(db.query_messages(account_id="wxid_other")) == 1


def test_pending_quota_messages_is_account_scoped(db):
    """P0-1：待计消息必须按账号过滤，否则额度评估会串账号。"""
    db.init()
    db.upsert_messages([env("a1"), env("b1", account_id="wxid_other")])
    for row in db.query_messages():
        db.update_token(row["id"], 100)

    # 没有规则时默认额度关闭 → 两条都不在「可计入」集合里，但仍在待处理队列
    assert db.pending_quota_messages("wxid_demo") == []
    assert [r["msg_id"] for r in
            db.pending_quota_messages("wxid_demo", include_unruled=True)] == ["a1"]
    assert [r["msg_id"] for r in
            db.pending_quota_messages("wxid_other", include_unruled=True)] == ["b1"]

    # 建立规则后，各账号只看到自己的消息
    db.upsert_rule({"account_id": "wxid_demo", "peer_id": "peer_a",
                    "window_type": "daily", "limit_tokens": 1000})
    db.upsert_rule({"account_id": "wxid_other", "peer_id": "peer_a",
                    "window_type": "daily", "limit_tokens": 1000})
    pending = db.pending_quota_messages("wxid_demo")
    assert [r["msg_id"] for r in pending] == ["a1"]
    assert [r["msg_id"] for r in db.pending_quota_messages("wxid_other")] == ["b1"]
    # 只标记 A 的消息后，B 仍留在待处理队列
    db.mark_quota_applied(pending[0]["id"])
    assert db.pending_quota_messages("wxid_demo") == []


def test_pending_quota_messages_skips_disabled_rules(db):
    """P0-8：停用规则的账号消息不进入「可计入」集合，也不会被顺手扫走。"""
    db.init()
    db.upsert_messages([env("a1")])
    db.update_token(1, 100)
    db.upsert_rule({"account_id": "wxid_demo", "peer_id": "peer_a",
                    "window_type": "daily", "limit_tokens": 1000, "enabled": False})
    assert db.pending_quota_messages("wxid_demo") == []
    # include_unruled 只解决「完全没有规则」的情况，停用规则仍应排除
    assert db.pending_quota_messages("wxid_demo", include_unruled=True) == []
    # 消息本身没有丢，只是不进额度窗口
    assert db.query_messages(account_id="wxid_demo")[0]["quota_applied"] == 0


# ---------- 时间基准（P0-3） ----------

def test_messages_are_stored_as_utc_text(db):
    """入库统一转 UTC 文本，避免不同 offset 的字符串比较错位。"""
    db.init()
    tz8 = timezone(timedelta(hours=8))
    local_ts = datetime(2026, 10, 1, 0, 30, tzinfo=tz8)
    db.upsert_messages([env("m1", timestamp=local_ts)])
    conn = db._connect()
    try:
        raw = conn.execute(
            "SELECT timestamp FROM messages WHERE msg_id = 'm1'"
        ).fetchone()["timestamp"]
    finally:
        conn.close()
    assert raw == "2026-09-30T16:30:00+00:00"


def test_local_day_window_matches_utc_storage(db):
    """本地日窗口 [00:00, 24:00) 要能查回 UTC 存储的凌晨消息。"""
    db.init()
    tz8 = timezone(timedelta(hours=8))
    db.upsert_messages([
        env("early", timestamp=datetime(2026, 10, 1, 0, 30, tzinfo=tz8)),
        env("late", timestamp=datetime(2026, 10, 1, 23, 30, tzinfo=tz8)),
        env("next", timestamp=datetime(2026, 10, 2, 0, 30, tzinfo=tz8)),
    ])
    start = datetime(2026, 10, 1, 0, 0, tzinfo=tz8)
    end = datetime(2026, 10, 2, 0, 0, tzinfo=tz8)
    rows = db.query_messages(start=start, end=end)
    assert [r["msg_id"] for r in rows] == ["early", "late"]


def test_iter_metered_window_uses_absolute_time(db):
    db.init()
    tz8 = timezone(timedelta(hours=8))
    db.upsert_messages([
        env("early", timestamp=datetime(2026, 10, 1, 0, 30, tzinfo=tz8)),
        env("late", timestamp=datetime(2026, 10, 1, 23, 30, tzinfo=tz8)),
        env("next", timestamp=datetime(2026, 10, 2, 0, 30, tzinfo=tz8)),
    ])
    for row in db.query_messages():
        db.update_token(row["id"], 10)
    rows = db.iter_metered(
        "wxid_demo",
        start=datetime(2026, 10, 1, 0, 0, tzinfo=tz8),
        end=datetime(2026, 10, 2, 0, 0, tzinfo=tz8),
    )
    assert [r["id"] for r in rows] == [
        r["id"] for r in db.query_messages(
            start=datetime(2026, 10, 1, 0, 0, tzinfo=tz8),
            end=datetime(2026, 10, 2, 0, 0, tzinfo=tz8),
        )
    ]
    assert len(rows) == 2


def test_migrate_normalizes_legacy_local_offsets(tmp_path):
    """旧库里的本地 offset 时间戳在 init() 时被规范化为 UTC。"""
    path = tmp_path / "legacy.db"
    db = Database(path)
    db.init()
    tz8 = timezone(timedelta(hours=8))
    db.upsert_messages([env("m1", timestamp=datetime(2026, 10, 1, 0, 30, tzinfo=tz8))])
    # 模拟旧版本写入的本地 offset 文本，并把库版本退回到 v2 之前
    conn = db._connect()
    conn.execute("UPDATE messages SET timestamp = '2026-10-01T00:30:00+08:00' "
                 "WHERE msg_id = 'm1'")
    conn.execute("DELETE FROM meta WHERE key = 'messages_utc_normalized'")
    conn.execute("PRAGMA user_version=1")
    conn.commit()
    conn.close()

    Database(path).init()
    conn = db._connect()
    try:
        raw = conn.execute(
            "SELECT timestamp FROM messages WHERE msg_id = 'm1'"
        ).fetchone()["timestamp"]
    finally:
        conn.close()
    assert raw == "2026-09-30T16:30:00+00:00"


# ---------- 迁移版本（P2-2） ----------

def test_init_records_schema_version(db):
    from wequota.storage import MIGRATIONS, schema_version

    db.init()
    assert schema_version(db) == len(MIGRATIONS)


def test_migrations_are_idempotent_and_not_rerun(db, monkeypatch):
    """重复 init() 不应重复执行已应用的迁移。"""
    from wequota.storage import MIGRATIONS, schema_version

    db.init()
    calls = []
    original = MIGRATIONS[0]

    def spy(conn):
        calls.append(1)
        return original(conn)

    monkeypatch.setattr("wequota.storage.MIGRATIONS", (spy,) + MIGRATIONS[1:])
    db.init()
    assert calls == []                       # 版本已是最新，全部跳过
    assert schema_version(db) == len(MIGRATIONS)


def test_old_database_upgrades_to_latest(tmp_path):
    """模拟一个没有 user_version 的旧库，init() 后应补全列并升级版本。"""
    from wequota.storage import MIGRATIONS, schema_version

    path = tmp_path / "old.db"
    db = Database(path)
    db.init()
    conn = db._connect()
    # 回退到最早状态：版本 0，并删掉后来新增的列
    conn.execute("PRAGMA user_version=0")
    conn.execute("ALTER TABLE messages DROP COLUMN money_alerted")
    conn.execute("ALTER TABLE peer_cursor DROP COLUMN last_local_id")
    conn.commit()
    conn.close()

    Database(path).init()
    assert schema_version(db) == len(MIGRATIONS)
    conn = db._connect()
    try:
        msg_cols = {r["name"] for r in conn.execute("PRAGMA table_info(messages)")}
        peer_cols = {r["name"] for r in conn.execute("PRAGMA table_info(peer_cursor)")}
    finally:
        conn.close()
    assert "money_alerted" in msg_cols
    assert "last_local_id" in peer_cols


def test_token_count_persisted(db):
    db.init()
    e = env("m1")
    e.token_count = 123
    e.meter_detail = {"formula": "tiktoken"}
    db.upsert_messages([e])
    row = db.query_messages(peer_id="peer_a")[0]
    assert row["token_count"] == 123


def test_iter_metered_is_not_truncated_by_default(db):
    """P0-5：超过 5 万条时不能静默只返回最早一批。"""
    db.init()
    base = datetime(2026, 10, 1, tzinfo=timezone.utc)
    msgs = []
    for i in range(50_100):
        e = env(f"m{i}", timestamp=base + timedelta(seconds=i))
        e.token_count = 1
        msgs.append(e)
    db.upsert_messages(msgs)

    rows = db.iter_metered("wxid_demo")
    assert len(rows) == 50_100
    assert db.total_tokens("wxid_demo") == 50_100
    # 显式 limit 仍然生效
    assert len(db.iter_metered("wxid_demo", limit=10)) == 10


# ---------- 连接与批量事务（P2-1） ----------

def test_every_connection_sets_busy_timeout_and_foreign_keys(db):
    db.init()
    conn = db._connect()
    try:
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] >= 1000
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    finally:
        conn.close()


def test_apply_usage_batch_is_atomic(db, tmp_path):
    """批量写入要么全部生效，要么全部回滚。"""
    db.init()
    db.upsert_messages([env("m1"), env("m2", timestamp=TS0 + timedelta(seconds=1))])
    ids = [r["id"] for r in db.query_messages()]

    db.apply_usage_batch(
        [("wxid_demo", "peer_a", TS0, 10, False),
         ("wxid_demo", "peer_a", TS0, 20, False)],
        ids,
    )
    usage = db.get_usage("wxid_demo", "peer_a", TS0)
    assert usage["used_tokens"] == 30
    assert all(r["quota_applied"] for r in db.query_messages())

    # 故意让批量写入中途失败，整批不应有任何改动
    db2 = Database(tmp_path / "atomic.db")
    db2.init()
    db2.upsert_messages([env("x1")])
    with pytest.raises(Exception):
        db2.apply_usage_batch([("wxid_demo", "peer_a", TS0, 10, False), None], [1])
    row = db2.query_messages()[0]
    assert row["quota_applied"] == 0
    assert db2.get_usage("wxid_demo", "peer_a", TS0) is None


def test_get_usage_many_matches_individual(db):
    db.init()
    now = TS0
    db.apply_usage_batch(
        [("wxid_demo", "p1", now, 10, False), ("wxid_demo", "p2", now, 20, False)],
        [],
    )
    batch = db.get_usage_many([
        ("wxid_demo", "p1", now), ("wxid_demo", "p2", now),
        ("wxid_demo", "missing", now)])
    assert batch[("wxid_demo", "p1", now)]["used_tokens"] == 10
    assert batch[("wxid_demo", "p2", now)]["used_tokens"] == 20
    assert ("wxid_demo", "missing", now) not in batch
