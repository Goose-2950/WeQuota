# WeQuota 改进方向

> 更新时间：2026-12-05  
> 范围：后端数据链路、额度与提醒、存储、前端工程化、测试与文档。  
> 本文只记录审阅结论与实施建议，**不包含业务代码改动**。涉及行为变更的条目需单独确认后再实现。

相关文档：

- 账号身份与合并：[`ACCOUNT-IDENTITY.md`](ACCOUNT-IDENTITY.md)
- 前端组件与动效约束：[`FRONTEND-STACK.md`](FRONTEND-STACK.md)
- 语音模型清单：[`MODELS.md`](MODELS.md)
- 交接说明：[`../HANDOFF.md`](../HANDOFF.md)
- 贡献约定：[`../CONTRIBUTING.md`](../CONTRIBUTING.md)

## 目录

- [1. 结论摘要](#1-结论摘要)
- [2. P0：数据正确性与功能可用性](#2-p0数据正确性与功能可用性)
- [3. P1：安全、一致性与可靠性](#3-p1安全一致性与可靠性)
- [4. P2：架构、性能与容量](#4-p2架构性能与容量)
- [5. P3：前端工程化](#5-p3前端工程化)
- [6. P3：测试、CI 与文档](#6-p3测试ci-与文档)
- [7. 建议实施顺序](#7-建议实施顺序)
- [8. 回归与验收清单](#8-回归与验收清单)
- [9. 附：本轮审阅的复现要点](#9-附本轮审阅的复现要点)

---

## 1. 结论摘要

当前代码可以完成「采集 → 入库 → 计量 → 额度 → 提醒 → 大屏」的主链路，但有几处会直接导致**统计或额度结果错误**的问题，建议优先处理：

| 优先级 | 问题 | 影响 |
|--------|------|------|
| P0 | `pending_quota_messages()` 未按 `account_id` 过滤（已修复） | 多账号时把别的账号消息计入当前账号额度 |
| P0 | `QuotaEngine.run_pending()` 在默认额度为 0 时被「无规则」消息永久占满（已修复） | 新规则/新账号的待计消息永远轮不到 |
| P0 | 统计时间窗口用带时区的 ISO 字符串做 SQL 比较（已修复） | 跨时区窗口边界错位，日统计少算/多算 |
| P0 | 前端保存额度用 `POST`，后端只注册 `PUT`（已修复） | 额度弹窗保存返回 405，功能不可用 |
| P0 | `iter_metered()` 默认 `LIMIT 50000` 静默截断（已修复） | 大数据量下总览/报表只统计最早的一部分 |
| P0 | `/api/messages` 不传 `account_id` 时返回所有账号（已修复） | 多账号数据隔离失效，存在串号展示风险 |
| P0 | 前端删除额度规则不带 `account_id`（已修复） | 多账号时会误删默认账号的规则 |
| P0 | 规则停用期间的消息被永久标记为已应用（已修复） | 重新启用后用量仍为 0，token 丢失 |
| P1 | 设置接口把字符串 `"false"` 解析成 `True`（已修复） | 非浏览器客户端或脚本可能改错开关 |
| P1 | 访问令牌支持 `?token=`，且默认为空（已修复） | 令牌可能进入访问日志；默认无鉴权 |
| P1 | `GET /api/accounts` 内探测资料并写库（已修复） | GET 有副作用，且可能阻塞请求 |
| P1 | `save_values()` 非原子写配置，秘密明文落盘（部分修复） | 断电可能写坏配置；秘密缺少额外保护 |
| P1 | 合并账号时直接改运行中的同步线程字段（已修复） | 合并与采集并发时存在竞态 |
| P1 | 切换日/周/月额度窗口后用量从 0 开始（已修复） | 已计入旧窗口的 token 不会重算 |
| P1 | 告警列表/WebSocket 回放不按账号过滤（已修复） | 多账号时看到并弹出别人的告警 |
| P1 | 提醒冷却键不含 `account_id`（已修复） | 其它账号同 peer 的告警被误抑制 |
| P1 | 免打扰时段直接丢弃已标记告警（已修复） | 告警永久丢失，早上不会补发 |
| P1 | 发送失败仍写入冷却，额度告警不重试（已修复） | 邮件临时故障即丢提醒，与资金告警语义不一致 |
| P1 | `reset_metering()` 不清理 `quota_usage`（已修复） | 重新计量后额度用量翻倍 |
| P1 | `/api/ingest/mock`、`/api/meter/run` 写死默认账号（已修复） | 多账号下演示/手动计量写错账号 |
| P2 | 每次 SQLite 操作新建连接，无统一 PRAGMA（已修复） | 连接开销大，锁等待行为不一致 |
| P2 | `app.py`、`App.vue` 体量过大，缺少模块边界（`app.py` 已拆分） | 维护和测试成本持续上升 |
| P2 | `/api/peers` 一次返回约 2MB，无分页/ETag（已修复） | 首屏慢、内存峰值高、弱网体验差 |
| P3 | 测试慢、CI 只有 pytest + build | 回归发现问题晚，质量门槛不足 |
| P3 | 架构/API/数据模型/变更日志文档缺失 | 新成员与后续迭代缺少稳定参考 |

优先级定义：

- **P0**：会产生错误数据、功能不可用或跨账号串数据，尽快修。
- **P1**：安全、可靠性或一致性风险，建议在下一个迭代完成。
- **P2**：架构、性能和可维护性问题，按模块逐步偿还。
- **P3**：工程化、文档和长期体验优化。

---

## 2. P0：数据正确性与功能可用性

### P0-1 配额待处理消息未按账号隔离

> 状态：已修复（2026-12-06）。`pending_quota_messages(account_id, limit=)` 已按账号过滤，`QuotaEngine.run_pending()` 传入 `self.account_id`；回归测试见 `tests/test_storage.py::test_pending_quota_messages_is_account_scoped` 与 `tests/test_quota.py` 的多账号用例。

**现状**

`wequota/storage.py:518` 的 `pending_quota_messages()` 只筛选 `token_count IS NOT NULL AND quota_applied = 0`，没有 `account_id` 条件：

```sql
SELECT * FROM messages
WHERE token_count IS NOT NULL AND quota_applied = 0
ORDER BY timestamp ASC LIMIT ?
```

`QuotaEngine.run_pending()`（`wequota/quota.py:220`）直接使用这批行，再用当前账号的规则和默认额度累计。

**风险**

- 多账号场景下，A 账号执行额度评估会把 B 账号的待处理消息一起计入 A 的窗口。
- 实测：两个账号各 100 token 时，A 的 `usage` 变成 200，B 仍为 0。
- 被错误计入的消息会被 `mark_quota_applied()` 标记，B 之后不会再补计，属于**不可逆的数据错误**。

**建议**

1. 给 `pending_quota_messages(account_id, limit=...)` 增加必填或关键字参数，并在 SQL 中加 `AND account_id = ?`。
2. `QuotaEngine.run_pending()` 传入 `self.account_id`。
3. 检查所有调用方：`SyncWorker.poll_once()` 通过 `self.quota.run_pending()` 间接受影响；`importer.import_rows()` 也会在导入后调用 `quota.run_pending()`（`wequota/importer.py:267`），同样会串账号。
4. 逐项确认「全局扫描」的语义：`pending_messages()` 供计量流水线使用，跨账号扫描是合理的；`pending_money_messages()` 已支持账号过滤，需确认调用方都传入；`reset_metering()` 是显式全量重算，应保留全局语义但要有二次确认。
5. 增加回归测试：两个账号写入待计消息，分别运行 `run_pending()`，断言各自用量互不影响；再覆盖一次导入路径。

**验证**

- 单元测试覆盖双账号隔离。
- 用临时库构造 A/B 各一条消息，分别评估后断言 `usage(A)=100`、`usage(B)=100`。

---

### P0-2 `run_pending()` 在默认额度为 0 时被无规则消息永久占满

> 状态：已修复（2026-12-06）。采用方案 A：`pending_quota_messages()` 用 `EXISTS` 只取「已有启用规则」或（开了默认额度时）「无规则」的联系人消息，无规则/停用规则的消息留在队列但不再占用扫描窗口；同时新增 `(account_id, quota_applied, timestamp)` 索引。回归测试见 `tests/test_quota.py::test_unruled_messages_do_not_starve_ruled_peer`、`test_default_limit_scans_unruled_messages`。

**现状**

`run_pending(limit=500)` 每次取最早的 500 条待计消息。没有规则且 `default_limit_tokens <= 0` 的联系人会被 `continue` 跳过，但**不会标记为已处理**：

```python
if self.get_rule(row["peer_id"]) is None and self.default_limit_tokens <= 0:
    continue
```

**风险**

- 如果最早 500 条都属于「暂时没有额度规则」的联系人，后续有规则的消息永远排不到。
- 实测：600 条无规则消息连续跑 3 轮，`pending` 始终是 600，事件始终为 0。
- 用户之后给这些联系人建规则时，`set_rule()` 会再次调用 `run_pending()`，仍可能被同一批旧消息堵住。
- 与 P0-1 叠加时，还会出现「A 账号的旧消息堵住 B 账号」的跨账号饥饿。
- 注意：设置 `quota.default_limit_tokens > 0` 时，所有联系人都会走默认额度，不会触发此饥饿；问题集中在「只有少数联系人单独设规则」的常见场景。

**建议**

至少选择一种方案，推荐 A + B：

- **A. 按规则/账号缩小扫描范围**：`run_pending()` 只扫描当前账号中「已有规则或存在默认额度」的联系人。可以用 SQL `EXISTS` 连接 `quota_rules`，避免把无规则消息读出来。
- **B. 游标/分页而非固定头部**：记录最后处理位置，按 `(timestamp, id)` 向后推进；无规则消息可以跳过但扫描位置继续前进。
- **C. 显式区分状态**：增加 `quota_skipped` 或类似标记，表示「当前无规则，暂不计入」，建规则时再重置。

不建议简单把 `limit` 调大，因为问题本质是扫描窗口不前进。

**验证**

- 构造「前 600 条无规则 + 第 601 条有规则」的数据，运行 `run_pending()`，断言有规则消息被计入。
- 双账号场景下断言互不阻塞。

---

### P0-3 统计时间窗口跨时区比较错误

> 状态：已修复（2026-12-06）。新增 `storage._utc_iso()`：消息事件时间与其查询边界一律规范化为 UTC 文本；`init()` 的一次性迁移会把旧库中非 `+00:00` 的 timestamp 转成 UTC（用 `meta.messages_utc_normalized` 标记只跑一次）。回归测试见 `tests/test_storage.py` 的「时间基准」用例。

**现状**

- 消息时间戳入库时统一用 `_iso()` 序列化（`wequota/storage.py:140`）。采集器写入的是 UTC：`datetime.fromtimestamp(..., tz=timezone.utc)`。
- 统计接口 `_window()`（`wequota/routers/stats.py:14`）生成的是**本地时区**的窗口起点，例如 `2026-10-01T00:00:00+08:00`。
- `iter_metered()`、`total_tokens()` 直接把两个 ISO 字符串交给 SQLite 比较：

```sql
AND timestamp >= '2026-10-01T00:00:00+08:00'
AND timestamp <= '2026-12-05T16:00:00+08:00'
```

SQLite 的 TEXT 比较是字典序，`+08:00` 与 `+00:00` 不会按绝对时间对齐。

**风险**

- 本地日窗口 `[00:00, 24:00)` 实际会按「UTC 墙钟文本」截断：当天 00:00–08:00 被少算，次日 00:00–08:00 被多算；存在时钟偏差或补录超前的时间戳时，还可能被提前计入。
- 实测同一账号同一天：本地边界 59 条，UTC 边界 61 条；构造的 `2026-10-01 00:30 +08:00` 消息在本地窗口查询结果为 0。
- `summarize()` 内部还会用 `_local()` 再做一次 Python 过滤（`wequota/stats.py:127`），但 SQL 已经把行筛掉了，二次过滤无法补救。
- 影响 `stats_summary`、`ranking`、`timeseries`、`by-type`、`report`、`total_tokens`。

**建议**

统一存储与查询的时间基准，推荐以下任一方案：

1. **统一存 UTC 文本**：所有写入都用 `datetime.astimezone(timezone.utc).isoformat()`；查询边界也先转 UTC 再 `_iso()`。展示层再转本地。
2. **统一存 epoch 秒**：新增 `ts` 整数列并建索引，迁移后查询用整数比较；保留原 `timestamp` 供展示/兼容。
3. **SQLite 内转换**：用 `strftime('%s', timestamp)` 比较 epoch，但要注意偏移量和索引可用性。

同时：

- 给 `iter_metered` / `total_tokens` / `daily_message_counts` 增加统一的 `_utc_iso()` 辅助函数，禁止直接把本地时间传给 `_iso()`。
- 增加跨时区测试：固定 `TZ=Asia/Shanghai`，构造 UTC 存储的凌晨消息，断言本地日窗口归属正确。
- 现有 `summarize()` 的 `<= end` 与 `bucketize()` 的 `< end` 边界语义也应统一（见 P2-6）。

**验证**

- 单元测试覆盖 `00:30 +08:00`、`23:30 +08:00` 和 `UTC` 存储三种情况。
- 在真实库上对比修复前后的日统计条数，确认与 `daily_message_counts` 的本地日期口径一致。

---

### P0-4 额度规则保存接口方法不一致

> 状态：已修复（2026-12-06）。前端 `web/src/api.js` 的 `setRule` 改用 `sendJSON(..., 'PUT')`，与后端 `PUT /api/quota/rules` 一致。回归测试见 `tests/test_quota_api.py::test_frontend_method_saves_rule`。

**现状**

- 后端只注册了 `PUT /api/quota/rules`：`wequota/routers/quota.py:22`。
- 前端 `web/src/api.js:88` 的 `setRule` 使用 `postJSON('/api/quota/rules', ...)`，即 `POST`。
- `web/src/components/QuotaDialog.vue:172` 保存时调用 `api.setRule(...)`。

**风险**

- 额度弹窗点击保存会收到 `405 Method Not Allowed`，新规则和改额都无法落库。
- 现有测试 `tests/test_quota_api.py`、`tests/test_alert_api.py` 只用 `PUT`，所以测试全绿但真实前端不可用。
- 这是「前后端契约漂移」的典型信号，说明缺少接口级契约测试。

**建议**

1. 统一为 `PUT`（语义上更符合「按 peer_id upsert」），修改 `web/src/api.js` 的 `setRule` 使用 `sendJSON(..., 'PUT', ...)`。
2. 或者后端同时保留 `POST` 作为兼容别名，但需要明确文档和测试。
3. 增加一条端到端测试：用与前端相同的 HTTP 方法调用保存接口，断言 200 且规则可查询。
4. 若后续引入 OpenAPI 生成客户端，可直接消除此类漂移。

**验证**

- 改用 `PUT` 后，用浏览器额度弹窗保存一次，确认网络面板 200、列表刷新。
- 增加测试：`client.post` 与 `client.put` 至少有一个与前端实现一致。

---

### P0-5 `iter_metered()` 静默截断

> 状态：已修复（2026-12-06）。`iter_metered(limit=None)` 默认不截断，显式传 `limit` 仍生效；排序补充 `id` 作为次序键。回归测试见 `tests/test_storage.py::test_iter_metered_is_not_truncated_by_default`（50,100 条）。

**现状**

`wequota/storage.py:563` 的 `iter_metered()` 默认 `limit=50_000`，SQL 末尾固定 `LIMIT ?`。调用方大多不传 `limit`：

- `stats_summary`、`stats_ranking`、`stats_timeseries`、`stats_by_type`、`stats_report`（`wequota/app.py`）。
- `QuotaEngine` 的其它统计辅助（如有）。

**风险**

- 数据量超过 5 万条后，统计只包含**最早**的 5 万条（`ORDER BY timestamp ASC`），最近的数据被排除。
- 结果是总览、排行榜、时段图、类型占比、周报全部偏小，且没有任何提示。
- 实测：写入 50,100 条后，`iter_metered` 只返回 50,000 条。
- 目前 `days=7` 的小窗口通常不受影响，但 `days=None`（全部）和年度报表风险高。

**建议**

1. 把 `limit` 改为 `None` 表示不限制；需要保护内存时使用显式分页/流式迭代。
2. 统计接口优先在 SQL 侧聚合（`SUM`、`GROUP BY`），避免把全部明细读入 Python。
3. 如果保留上限，返回 `truncated: true` 和实际统计范围，前端明确提示「仅统计最近 N 条」。
4. 对 `iter_metered` 增加 `limit=None` 的回归测试，并覆盖超过 5 万条的临时库。

**验证**

- 构造 50,100 条计量消息，断言 `summarize()` 的消息数为 50,100。
- 观察 `/api/stats/summary?days=0` 与数据库 `COUNT(*)` 一致。

---

### P0-6 `/api/messages` 默认跨账号返回

> 状态：已修复（2026-12-06）。`list_messages()` 统一用 `account_of(account_id)`，不传账号时只返回默认账号。回归测试见 `tests/test_api.py::test_messages_endpoint_defaults_to_default_account`。

**现状**

`wequota/routers/stats.py:130` 的 `list_messages()` 直接把 `account_id` 传给 `db.query_messages()`；当参数为空时，`query_messages()` 不加账号条件，返回所有账号的消息。

**风险**

- 多账号场景下，未带 `account_id` 的调用会看到其它账号的聊天文本。
- 即使前端当前通过 `withAccount()` 自动附加账号，也不能依赖客户端始终正确；API 本身应默认隔离。
- 与 P0-1 同属「账号隔离只在部分路径生效」的问题。

**建议**

1. 所有按账号隔离的接口统一使用 `account_of(account_id)`，不要直接使用可空参数。
2. 对确实需要跨账号的管理接口，单独命名（如 `/api/admin/messages`）并加显式开关。
3. 为 `query_messages()` 增加「必须传 account_id」的约束，或在 API 层强制默认值。
4. 检查 `/api/alerts`、`/api/quota/*` 是否也存在同类默认空值问题。

**验证**

- 双账号各写一条消息，调用 `/api/messages` 不带参数，断言只返回默认账号的数据。
- 增加 API 层测试，覆盖缺省参数与显式参数两种情况。

---

### P0-7 删除额度规则未携带当前账号

> 状态：已修复（2026-12-06）。前端 `deleteRule` 经 `withAccount()` 附加 `account_id`；后端保持 `account_of()` 兜底。回归测试见 `tests/test_quota_api.py::test_delete_rule_is_account_scoped`。

**现状**

- 前端 `web/src/api.js:92`：

```js
deleteRule: (peerId) => sendJSON(`/api/quota/rules/${encodeURIComponent(peerId)}`, 'DELETE'),
```

- `sendJSON()`（`web/src/api.js:59`）不会像 `getJSON()` 那样调用 `withAccount()`，所以 DELETE 请求没有 `account_id`。
- 后端 `DELETE /api/quota/rules/{peer_id}`（`wequota/routers/quota.py:29`）用 `account_of(account_id)` 兜底，`account_id` 为空时落到默认账号。

**风险**

- 实测：默认账号 `accDefault` 与 `accOther` 各有一条 `p1` 规则；在界面切到 `accOther` 后删除，被删掉的是 **`accDefault` 的规则**，`accOther` 仍然存在。
- 用户以为在删当前账号的额度，实际删了另一个账号，属于误删数据。
- 根因是「读请求带账号、写请求不带账号」的不对称，后续每个账号级写接口都可能踩同一个坑。

**建议**

1. `deleteRule` 改用 `sendJSON` 并显式拼接 `?account_id=`，或给 `sendJSON` 增加 `withAccount` 选项。
2. 更推荐统一封装：账号级写接口一律由同一层附加 `account_id`，避免每个方法各写一遍。
3. 后端对账号级写操作做一致性校验：请求体/查询参数里的 `account_id` 与资源归属不一致时返回 404/409，而不是静默落到默认账号。
4. 增加契约测试：读接口与写接口使用同一账号参数，断言只影响该账号。

**验证**

- 双账号各建一条同名 peer 规则，切到 B 删除后，A 的规则仍存在、B 的被删除。
- 网络面板中 DELETE 请求带 `account_id`。

---

### P0-8 规则停用期间的消息会被永久标记为「已应用」

> 状态：已修复（2026-12-06）。`pending_quota_messages()` 的 SQL 只匹配启用规则（或开了默认额度且无规则的联系人），`run_pending()` 不再对停用规则的消息执行 `mark_quota_applied`；规则重新启用后 `set_rule()` 触发的补计会把它计入。回归测试见 `tests/test_quota.py::test_disabled_rule_messages_are_not_consumed`。

**现状**

`run_pending()`（`wequota/quota.py:220`）只在「没有规则且默认额度为 0」时跳过，不会跳过「有规则但 `enabled=False`」的情况：

```python
if self.get_rule(row["peer_id"]) is None and self.default_limit_tokens <= 0:
    continue
events.extend(self.apply_metered(row, now=now))
self.db.mark_quota_applied(row["id"])
```

`apply_metered()` 内部 `_apply()` 遇到 `not rule.enabled` 直接返回空列表，但外层仍会执行 `mark_quota_applied()`。

**风险**

- 实测：先建一条 `enabled=False` 的规则，再写入 100 token 的消息，`run_pending()` 后 `quota_applied=1`、无事件。
- 用户之后启用该规则，`usage` 仍为 0，`run_pending()` 也再不会处理这条消息。
- 相当于「停用规则 = 丢弃这段时间的用量」，与 P0-2 的饥饿问题同源但更隐蔽：不是排队堵住，而是**直接吞掉**。
- 前端额度弹窗有「启用」开关，用户很容易先关后开，触发该路径。

**建议**

1. 在 `run_pending()` 中显式区分三种状态：无规则、规则停用、规则启用；只有「启用」才累计并标记。
2. 规则停用时不要标记 `quota_applied`，让消息留在待处理队列，等启用后补计。
3. 若担心停用规则导致队列无限增长，可引入 `quota_skipped` 状态并按规则变更事件重置（与 P0-2 的方案 C 统一设计）。
4. 增加测试：停用规则下写入消息 → 启用规则 → 断言用量补计成功。

**验证**

- 停用规则期间的消息在启用后计入当前窗口。
- 停用规则本身不产生提醒，也不丢失 token。

---

## 3. P1：安全、一致性与可靠性

### P1-1 访问令牌的传递与默认值

> 状态：已修复（2026-12-06）。HTTP 只接受 `Authorization: Bearer`，`?token=` 直接 401 并记日志；WebSocket 改用 `POST /api/ws-ticket` 换取 60 秒一次性票据（用后即焚），前端 `connectAlerts()` 已切换；新增 `nosniff`/`Referrer-Policy`/CSP 响应头。回归测试见 `tests/test_auth.py`。

**现状**

- `wequota/app.py:182` 的鉴权中间件同时接受 `Authorization: Bearer` 和 `?token=`。
- WebSocket 同样从查询参数取 token：`wequota/routers/alerts.py:72`。
- 默认 `app.auth_token = ""`，即默认不鉴权，仅靠绑定 `127.0.0.1` 缓解。
- 前端把 token 存在 `localStorage`（`web/src/api.js:6`）。

**风险**

- `?token=` 会进入 uvicorn 访问日志、浏览器历史、代理日志和 Referer。
- 默认无鉴权时，本机其它进程或恶意页面可通过浏览器访问 `127.0.0.1` 接口（CSRF/本地端口扫描）。
- `localStorage` 中的 token 对同源脚本可见，XSS 后果放大。

**建议**

1. HTTP 接口只接受 `Authorization` 头；查询参数 token 标记为废弃并记录警告，下一版本移除。
2. WebSocket 无法自定义头时，使用短期一次性 ticket：`POST /api/ws-ticket` 换取 30 秒有效票据，再 `?ticket=` 连接。
3. 首次启动生成随机 token 并写入配置，设置页提供「重新生成」；保留显式关闭开关但给出风险提示。
4. 增加 `X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`、基础 CSP。
5. 文档中明确「只监听 127.0.0.1，不要直接暴露到公网」。

**验证**

- 访问日志中不再出现 token。
- 关闭/开启鉴权的测试覆盖 401、Bearer 成功、查询参数拒绝。
- 用浏览器开发者工具确认 WebSocket 只携带一次性 ticket。

---

### P1-2 设置开关的布尔解析

> 状态：已修复（2026-12-06）。新增 `_coerce_bool()`，接受 true/false、1/0、on/off、yes/no，其它值报字段级错误。回归测试见 `tests/test_settings_api.py` 的布尔解析用例。

**现状**

`wequota/settings.py:213`：

```python
if spec.type == "toggle":
    return bool(raw)
```

因此 `"false"`、`"0"`、`"off"` 都会变成 `True`。实测 `PUT /api/settings {"values":{"collector.enabled":"false"}}` 后读取仍为 `True`。

**风险**

- 浏览器提交的是真正的布尔值，通常没问题；但脚本、curl、第三方客户端或未来表单序列化可能传字符串。
- 会把「关闭采集/关闭邮件」误解析为开启，属于安全与行为反转。

**建议**

1. 定义明确的布尔解析：接受 `True/False`、`1/0`、`"true"/"false"`、`"1"/"0"`、`"on"/"off"`、`"yes"/"no"`；其它值报 `SettingError`。
2. `read_values()` 输出保持布尔，前端 schema 不变。
3. 增加表驱动测试覆盖所有可接受与拒绝的输入。

**验证**

- 逐一提交上述字符串，断言 `false` 组全部为 `False`，非法值返回字段级错误。
- 设置页开关保存后重新加载，状态一致。

---

### P1-3 `GET /api/accounts` 的副作用与阻塞

> 状态：已修复（2026-12-06）。`GET /api/accounts` 改为纯读；资料探测迁移到 `POST /api/accounts/refresh-profile`（可传 `account_id` 只刷一个）。回归测试见 `tests/test_collect_api.py`。

**现状**

`wequota/routers/accounts.py:25` 的 `_accounts_payload()` 在每次 `GET /api/accounts` 时对缺少资料的账号调用 `detect_profile()`，并 `db.upsert_account()` 写库。

**风险**

- GET 请求产生写操作，违反 HTTP 语义，缓存/重试/并发调用会放大写入。
- `detect_profile()` 读取本机 `~/.wechat-cli/config.json` 和 `contact.db`，磁盘慢或文件锁时可能阻塞事件循环/线程池。
- 合并账号接口也调用 `_accounts_payload()`，进一步放大。

**建议**

1. 把资料探测拆成显式刷新接口，例如 `POST /api/accounts/refresh-profile`，由设置页按钮或启动任务触发。
2. `GET /api/accounts` 只读数据库；资料为空时前端用 `account_id` 兜底。
3. 启动时后台执行一次探测，失败只记日志。
4. 对 `detect_profile()` 增加超时/缓存（如 5 分钟 TTL），避免每次请求都读盘。

**验证**

- 连续调用 `GET /api/accounts` 不再产生写事务（可用 SQLite `total_changes` 或日志断言）。
- 删除 `~/.wechat-cli` 后接口仍快速返回。

---

### P1-4 配置写入的原子性与秘密保护

> 状态：已修复（2026-12-06，秘密保护除外）。`save_values()` 改为「临时文件 → flush+fsync → `os.replace`」，并在覆盖前备份 `config.json.bak`。密钥环/加密存储仍为后续项。回归测试见 `tests/test_settings_api.py` 的原子写用例。

**现状**

`wequota/settings.py:304` 的 `save_values()` 直接 `path.write_text(...)`。`config.json` 中 SMTP 密码、访问令牌等为明文。

**风险**

- 写入过程中断电/崩溃会留下半截 JSON，下次启动配置解析失败。
- 秘密明文落盘；如果用户目录权限过宽或误提交，风险较高。
- 设置页回传掩码的逻辑已处理「不修改」，但保存失败时前端可能仍显示已保存（取决于异常处理）。

**建议**

1. 原子写：写入同目录临时文件 → `flush` + `os.fsync` → `os.replace`。
2. 保存前备份上一份为 `config.json.bak`，解析失败时给出可恢复提示。
3. Windows 下尽量收紧文件 ACL；文档提示不要提交 `config.json`（已在 `.gitignore`）。
4. 长期可接入系统密钥环（Windows Credential Manager / macOS Keychain），至少让 SMTP 密码与访问令牌不落明文。
5. 保存接口返回明确的 `ok` 与错误信息，前端区分「已保存」与「保存失败」。

**验证**

- 模拟写入中途异常，断言旧配置仍可解析。
- 保存后重启服务，设置值保持一致。
- 检查 `config.json` 权限（Windows `icacls`）。

---

### P1-5 合并账号与运行中同步线程的竞态

> 状态：已修复（2026-12-06）。合并前 `sync_worker.stop()`，在 `finally` 中按原运行状态恢复，并把 `sync_paused` 返回给前端。回归测试见 `tests/test_collect_api.py::test_merge_accounts_pauses_and_resumes_sync_thread`。

**现状**

`wequota/routers/accounts.py:68` 合并后直接修改运行中的 `sync_worker.account_id`、`sync_worker.quota`、`sync_worker.collector.account_id`，没有先停止线程或加锁。

**风险**

- 同步线程可能正在 `poll_once()` 中写消息/游标，合并事务同时迁移 `account_id`，可能出现：
  - 合并后新一轮采集又写回旧账号；
  - 游标与消息归属不一致；
  - `quota_usage` 重建期间被并发累加。
- 实测合并逻辑本身会重置 target 的 `quota_applied` 并重算，但前提是没有并发写入。

**建议**

1. 合并前调用 `sync_worker.stop()`，等待线程结束；合并完成后更新字段并 `start()`（如果原本在运行）。
2. 或者给 `SyncWorker` 增加 `pause()/resume()` 与配置锁，合并事务持有同一把锁。
3. 合并接口返回「采集已暂停/已恢复」状态，前端提示。
4. 增加并发测试：模拟采集线程运行时合并，断言无旧账号新消息。

**验证**

- 合并期间 `sync/status` 显示暂停，完成后恢复。
- 合并后查询 `messages` 不再出现 source 账号。

---

### P1-6 修改单个额度规则会触发全局待计消息

> 状态：已修复（2026-12-06）。`run_pending(peer_id=...)` 支持按联系人过滤，`set_rule()` 只补计当前 peer。回归测试见 `tests/test_quota.py::test_set_rule_only_backfills_its_own_peer`。

**现状**

`QuotaEngine.set_rule()`（`wequota/quota.py:157`）在保存规则后调用 `run_pending()`；`importer.import_rows()`（`wequota/importer.py:267`）导入后也调用 `quota.run_pending()`。而 `run_pending()` 扫描的是全库待计消息（叠加 P0-1/P0-2）。

**风险**

- 用户只想调整 A 联系人的额度，却可能把其它联系人积压的消息一起计入并触发提醒。
- 在无规则消息很多时，本次保存还可能变慢甚至被 500 条窗口堵住。

**建议**

1. 明确 `set_rule()` 的语义：只补计**该 peer** 的历史消息，还是允许全局补计。
2. 推荐只补计当前 peer：`run_pending(peer_id=rule.peer_id)`，并配合账号过滤。
3. 全局补计交给同步线程的固定周期任务。
4. 测试：保存 A 规则时，断言 B 的用量不变、无 B 的提醒事件。

**验证**

- 构造 A/B 待计消息，保存 A 规则，断言只有 A 被计入。

---

### P1-7 总览 `alerts` 字段语义不准

> 状态：已修复（2026-12-06）。新增 `db.count_alerts(account_id, start, end)`，总览改用真实 `COUNT(*)` 并按当前窗口过滤。回归测试见 `tests/test_stats_api.py`。

**现状**

`wequota/routers/stats.py:28`：

```python
data["alerts"] = len(db.recent_alerts(account_id=account, limit=1000))
```

它统计的是「最近 1000 条告警记录中有多少条」，不是真实告警总数，也不受 `days` 窗口限制。

**风险**

- 大屏「告警数」最多显示 1000，超过后不再增长。
- 与「最近 7 天」窗口不一致，用户会误以为统计区间内只有这些告警。
- 告警表没有按时间过滤，历史告警会一直计入。

**建议**

1. 增加 `db.count_alerts(account_id, start=None, end=None)`，用 `COUNT(*)` 统计真实数量。
2. `stats_summary` 明确使用当前 `start/end` 窗口。
3. 如果产品想展示「未读/最近」，单独加字段，不要复用 `alerts`。

**验证**

- 写入 1500 条告警，断言 `alerts=1500`；按窗口过滤时只统计窗口内。

---

### P1-8 `/api/stats/total` 的默认账号错误

> 状态：已修复（2026-12-06）。改用 `account_of(account_id)`。回归测试见 `tests/test_api.py::test_total_uses_default_account_not_hardcoded`。

**现状**

`wequota/routers/stats.py:122`：

```python
return {"tokens": db.total_tokens(account_id or "wxid_demo", peer_id=peer_id)}
```

其它接口都用 `account_of(account_id)`，这里硬编码 `wxid_demo`。

**风险**

- 不传 `account_id` 时返回 0 或错误账号的数据，接口语义与其它统计接口不一致。
- 前端当前未使用该接口，但它是公开 API，容易被脚本误用。

**建议**

1. 改为 `account_of(account_id)`。
2. 如果该接口已被新接口取代，标记 deprecated 并安排移除。
3. 补一条 API 测试覆盖默认账号。

**验证**

- 默认账号有数据时，不带参数调用返回该账号总量。

---

### P1-9 切换额度窗口类型会丢失当前窗口用量

> 状态：已修复（2026-12-06）。`set_rule()` 检测 `window_type` / 自定义区间变化，调用 `db.reset_quota_state()` 清空该 peer 窗口用量并重置计量标记，再按消息重建；只改额度数值不清空用量。回归测试见 `tests/test_quota.py`。

**现状**

`quota_usage` 以 `(account_id, peer_id, window_start)` 为主键（`wequota/storage.py:58`）。`QuotaEngine.set_rule()`（`wequota/quota.py:157`）在窗口类型变化时只重置提醒标记，不重建用量：

```python
if old and int(old["limit_tokens"]) != rule.limit_tokens:
    window = resolve_window(rule, now)
    if window:
        self._reset_alert_flags(rule.peer_id, window[0])
```

`run_pending()` 只处理 `quota_applied = 0` 的消息，已经计入旧窗口的消息不会重算。

**风险**

- 实测：日额度下用量 100，改成月额度后 `usage` 立刻变成 0。
- 用户会看到「改完额度用量清零」，误以为额度重置，实际只是窗口键变了。
- 反之月改日也会出现旧月用量残留、新日窗口从 0 开始。
- 切换窗口类型本应触发一次按消息重建当前窗口用量。

**建议**

1. 在 `set_rule()` 中检测 `window_type` 变化（以及 `custom_start/custom_end` 变化），把该 peer 当前窗口的 `quota_usage` 删除后按消息重建。
2. 复用合并账号时的重算逻辑：`DELETE FROM quota_usage WHERE account_id=? AND peer_id=?` 后重新累计该窗口内的已计量消息。
3. 重建后重新评估是否触发提醒，并确保只对当前窗口发一次。
4. 测试覆盖 daily→weekly→monthly→custom 四种切换，断言用量与消息 token 总和一致。

**验证**

- 同一批消息在任意窗口类型下，`usage.used` 等于该窗口内消息 token 之和。
- 切换窗口后 `usage.window_start` 与新规则一致。

---

### P1-10 告警面板与 WebSocket 回放不区分账号

> 状态：已修复（2026-12-06）。`AlertHub` 历史与订阅按 `account_id` 分桶；`/api/alerts` 缺省只返回默认账号；WS 连接可用 `?account_id=` 绑定账号，无账号的广播事件仍会推送。回归测试见 `tests/test_alert_api.py`。

**现状**

- 后端 `/api/alerts`（`wequota/routers/alerts.py:28`）支持 `account_id`，但不传时返回**所有账号**告警。
- 前端 `AlertPanel.vue:57` 调用 `api.alerts(30)`，没有传当前账号；`connectAlerts()` 也不带账号。
- `/ws/alerts`（`wequota/routers/alerts.py:72`）连接后直接回放 `hub.recent()`，`AlertHub` 的历史队列是全局的，不按账号分区。

**风险**

- 实测：默认账号为 `accA` 时，`/api/alerts` 同时返回 `accB` 的 `exceeded` 告警。
- 多账号场景下会看到别的账号的提醒，甚至弹出别的账号的 toast，泄露联系人信息。
- 切账号后告警列表不刷新，用户无法判断告警属于哪个账号。

**建议**

1. `api.alerts()` 与 `connectAlerts()` 统一携带当前 `account_id`。
2. WebSocket 连接参数带 `account_id`，服务端只回放并推送该账号的告警；或推送后由前端按账号过滤（服务端过滤更省带宽、避免泄露）。
3. `AlertHub` 的历史按账号分桶（`dict[account_id, deque]`），订阅时绑定账号。
4. 切账号时重建 WebSocket 连接或清空本地列表。
5. 提醒 toast 上展示账号名/头像，避免多账号误判。

**验证**

- 双账号各产生一条告警，只看 A 时列表与 toast 均不出现 B。
- 切换账号后历史与实时推送同步切换。

---

### P1-11 提醒冷却不区分账号

> 状态：已修复（2026-12-06）。冷却键改为 `(account_id, peer_id, level, kind)`。回归测试见 `tests/test_alerting.py::test_cooldown_is_scoped_by_account`。

**现状**

`AlertDispatcher._throttled()`（`wequota/alerting.py:393`）的冷却键是：

```python
key = (event.peer_id, event.level.value, event.kind or "")
```

`_last_sent` 字典以该键记录最近一次发送时间，键里**没有 `account_id`**。

**风险**

- 实测：`accA` 的 `p1` 触发一次 `warn` 后，`accB` 的 `p1` 在冷却窗口内同样级别的告警被直接丢弃，`dispatch` 返回空。
- 多账号下不同账号的联系人 `peer_id` 可能相同（尤其合并/迁移后），会互相抑制提醒。
- 用户会看到「B 明明超限了却没收到通知」，且日志里没有明显错误。

**建议**

1. 冷却键改为 `(account_id, peer_id, level, kind)`。
2. 检查邮件/桌面/WebSocket 通道是否有类似的跨账号共享状态。
3. 增加测试：两个账号同 peer、同档位在冷却期内各发一次，断言都被发送。

**验证**

- 双账号同 peer 同档位连续触发，两条都进入通道。
- 同一账号重复触发仍被冷却抑制。

---

### P1-12 免打扰时段会永久丢弃已标记的告警

> 状态：已修复（2026-12-06）。免打扰期间事件进入 `_deferred`，`flush_deferred()` 在窗口结束后补发；同步轮询每轮先 flush。回归测试见 `tests/test_alerting.py::test_quiet_hours_events_are_flushed_after_window`。

**现状**

- `QuotaEngine._emit()`（`wequota/quota.py:290`）在生成事件前就调用 `db.mark_alerted()` 和 `db.log_alert()`。
- `AlertDispatcher.dispatch()`（`wequota/alerting.py:365`）在免打扰时段直接 `return {}`，没有任何重放机制。
- 之后 `run_pending()` 看到 `alerted_over/alerted_warn = 1`，不会再发这条告警。

**风险**

- 实测：23:30 触发 `exceeded`，免打扰 `[23, 7]` 下 `dispatch` 返回空；到 08:00 再 `run_pending()` 事件数为 0。
- 用户设置免打扰的初衷是「早上再看」，实际结果是**告警永久丢失**，与产品预期相反。
- 数据库里已有 `alert_logs`，但没有任何补发/补偿逻辑。

**建议**

1. 免打扰期间把事件放入待发队列（内存或表），早晨窗口结束后统一补发。
2. 或者推迟并重置标记：免打扰时不 `mark_alerted`，由下一轮评估重新生成（注意避免日志重复）。
3. 明确产品语义：免打扰是「静默但仍记录」还是「延迟发送」，并在设置页文案中写清。
4. 增加测试：免打扰期间触发的告警，在结束后能被补发或至少保留在历史中。

**验证**

- 免打扰时段触发告警，结束后通道收到该告警且只收到一次。
- `alert_logs` 不出现重复记录。

---

### P1-13 发送失败也写入冷却，额度告警没有重试

> 状态：已修复（2026-12-06）。只有至少一个通道投递成功才写冷却；全失败则暂存并在下一轮重试（上限 `max_retries=3`），避免永久故障无限重试。回归测试见 `tests/test_alerting.py::test_failed_channel_is_retried_next_round`。

**现状**

`AlertDispatcher.dispatch()`（`wequota/alerting.py:379`）无论通道是否成功，都会把事件写进冷却表：

```python
for e in pending:
    self._last_sent[(e.peer_id, e.level.value, e.kind or "")] = now
```

同时 `QuotaEngine._emit()` 已经在派发前把 `alerted_over/alerted_warn` 置 1，并写入 `alert_logs`。而资金事件走 `dispatch_money_events()`（`wequota/alerting.py:431`），投递失败时**不标记**，会留到下一轮重试。

**风险**

- 实测：SMTP 第一次发送失败，`dispatch` 返回 `{'email': False}`，但冷却已写入；立即重试返回 `{}`，通道不再被调用。
- 额度告警在「邮件服务器临时故障 / 断网」时直接丢失，且 `alert_logs.channels` 记录为失败后再无人补偿。
- 同一套系统里两类告警的重试语义相反：资金事件会重试，额度告警不会，容易让用户误判「告警功能坏了」。
- 与 P1-12（免打扰）叠加，用户会连续遇到「没发出去也不补」的体验。

**建议**

1. 只有至少一个通道成功时才写入冷却；全部失败则保持可重试。
2. `_emit()` 的「标记已提醒」应与「成功投递」解耦：先生成待发记录，成功后再置位；或用 `alert_logs.channels` 判重。
3. 增加失败重试队列（带退避与最大次数），并在设置页展示「最近发送失败」。
4. 统一额度告警与资金事件的投递语义，抽一个 `deliver_or_queue()` 公共入口。
5. 增加测试：通道首次失败、二次成功，断言第二次会被真正调用。

**验证**

- 模拟通道失败后恢复，下一轮能补发成功且只成功一次。
- `alert_logs.channels` 能反映最终投递结果。

---

### P1-14 `reset_metering()` 不清理用量，重算后额度翻倍

> 状态：已修复（2026-12-06）。`reset_metering()` 在同一事务里清空 `token_count` 与 `quota_usage`，支持按 `account_id` 只重算一个账号。回归测试见 `tests/test_quota.py::test_reset_metering_also_clears_usage`。

**现状**

`Database.reset_metering()`（`wequota/storage.py:347`）只清空消息的计量结果：

```sql
UPDATE messages SET token_count=NULL, meter_detail=NULL, quota_applied=0
```

它**没有**清理 `quota_usage`。而流水线重新计量后会把 `quota_applied` 置 0 的消息再累计一次。

**风险**

- 实测：一条 100 token 的消息计量并计入额度后 `usage==100`；调用 `reset_metering()`（此时 `usage` 仍是 100），再次计量并 `run_pending()` 后 `usage==200`。
- 方法注释明确写着「换模型/改系数后重算」，这正是用户会走的重算路径，但重算会把所有历史窗口用量累加一倍。
- 当前仓库内只有测试直接调用它，没有 UI/CLI 入口；一旦接上「重新计量」按钮就会立刻造成大面积额度错误。
- 与 P0-8 同源：都是「消息被重新处理，但用量没有同步归零」。

**建议**

1. `reset_metering()` 在同一事务里同时 `DELETE FROM quota_usage`（可按账号过滤）并重置告警标记，保持「消息计量」与「窗口用量」一致。
2. 如果只想重算某个账号，增加 `account_id` 参数，避免全库重算影响其它账号。
3. 重算完成后按账号 `run_pending()` 重建用量，不要复用旧窗口行。
4. 增加测试：计量 → 计入额度 → `reset_metering()` → 重新计量 → 断言 `usage` 仍等于消息 token 之和。
5. 若暂不修复，至少在方法 docstring 与文档中标注「当前会重复累计，暂勿用于生产数据」。

**验证**

- 重算前后同一批消息的 `usage.used` 不变。
- `reset_metering(account_id=...)` 只影响该账号的 `quota_usage`。

---

### P1-15 演示入口与手动计量写死默认账号

> 状态：已修复（2026-12-06）。`/api/ingest/mock` 与 `/api/meter/run` 都接受可选 `account_id`，缺省走 `account_of()`。回归测试见 `tests/test_quota_api.py`。

**现状**

- `/api/ingest/mock`（`wequota/routers/ingest.py:20`）的参数默认值是模块级 `DEFAULT_ACCOUNT_ID = "wxid_demo"`，不是 `app.state.default_account_id`：

```python
def ingest_mock(account_id: str = DEFAULT_ACCOUNT_ID) -> dict[str, Any]:
```

- `/api/meter/run`（`wequota/routers/ingest.py:39`）固定用启动时创建的默认账号引擎评估：

```python
return {"metered": metered, **_run_quota(quota.run_pending())}
```

**风险**

- 实测：把应用默认账号设为其它值时，不带参数调用 `/api/ingest/mock`，演示数据仍写入 `wxid_demo`，大屏当前账号看不到任何新增。
- `/api/meter/run` 不会按请求账号评估，多账号下手动「立即计量」只更新默认账号的额度与提醒。
- 两者与 P0-1、P0-6 共同构成「部分接口永远落到默认账号」的割裂语义，排查时很容易误判「采集/计量坏了」。

**建议**

1. `/api/ingest/mock` 改为 `account_id: str | None = None`，内部用 `account_of(account_id)`。
2. `/api/meter/run` 增加可选 `account_id` 参数，用 `engine_for(account_of(account_id)).run_pending()`。
3. 计量流水线本身跨账号扫描是合理的（`pending_messages()` 全局），但额度评估必须落到目标账号。
4. 增加 API 测试：默认账号为 `accA` 时，演示数据与手动计量都只影响 `accA`。

**验证**

- 默认账号非 `wxid_demo` 时，`/api/ingest/mock` 后默认账号消息数增加。
- `/api/meter/run?account_id=accB` 只改变 `accB` 的额度状态。

---

## 4. P2：架构、性能与容量

### P2-1 SQLite 连接策略

> 状态：已修复（2026-12-08）。`_connect()` 统一 `timeout=5`、`busy_timeout=5000`、`foreign_keys=ON`，`init()` 设 `synchronous=NORMAL`；新增 `_write()`/`_read()` 事务上下文；`run_pending` 改为 `pending → 内存规划 → apply_usage_batch 一次事务回写`。本机 500 条批量从约 5.4s 降到约 0.5s，3000 条约 0.9s。回归测试见 `tests/test_storage.py` 的连接/原子批量用例。

**现状**

`Database._connect()`（`wequota/storage.py:155`）每次操作新建连接，只设置 `row_factory`。仅 `init()` 设置 `journal_mode=WAL`。

- 没有统一 `busy_timeout`、`foreign_keys`、`synchronous`。
- `run_pending(500)` 实测约 5.4 秒，其中大量时间消耗在反复建连接/提交。
- 批量写入（`upsert_messages`、`add_usage`、`mark_quota_applied`）每条一次事务。

**风险**

- 并发读写时容易出现 `database is locked`，且等待时间不可控。
- 高频小事务导致 WAL 增长和 fsync 次数上升。
- 连接创建开销在联系人/消息量大时放大。

**建议**

1. 统一连接工厂：`timeout=5`、`PRAGMA busy_timeout=5000`、`PRAGMA foreign_keys=ON`。
2. 读操作使用只读连接或连接池；写操作批量提交。
3. 把 `run_pending` 的「读一批 → 逐条累计 → 批量标记」放进一个事务，减少提交次数。
4. 评估 `synchronous=NORMAL`（WAL 下通常足够）并在文档说明取舍。
5. 为 `(account_id, quota_applied, timestamp)` 增加索引，优化待计扫描。

**验证**

- 并发读写压力测试无 `database is locked`。
- `run_pending(500)` 耗时显著下降（目标 < 1s，按本机基线）。
- `PRAGMA integrity_check` 仍为 `ok`。

---

### P2-2 Schema 迁移缺少版本框架

> 状态：已修复（2026-12-08）。改用 `PRAGMA user_version` + 有序 `MIGRATIONS`（v1 补列、v2 时间规范化为 UTC、v3 待计索引）；重复启动只跑未应用版本，失败由 `init()` 事务回滚。回归测试见 `tests/test_storage.py` 的迁移版本用例。

**现状**

`Database.init()` 执行 `SCHEMA` 后调用 `_migrate()`，通过 `PRAGMA table_info` 逐列 `ALTER TABLE`（`wequota/storage.py:160`）。

**风险**

- 迁移逻辑散落且不可回滚，无法知道当前库处于哪个版本。
- 多步迁移（重建表、改索引、回填数据）难以表达。
- 测试只覆盖当前 schema，旧库升级路径容易漏。

**建议**

1. 使用 `PRAGMA user_version` 或 `schema_migrations` 表记录版本。
2. 每个迁移一个函数，按版本顺序执行，失败回滚并记录日志。
3. 迁移前自动做一次数据库快照（已有 `backup.snapshot_database` 可复用）。
4. 增加「旧 schema 样本库 → 升级到最新」的测试夹具。

**验证**

- 从 v1 样本库升级后 `user_version` 正确，数据完整。
- 重复启动不重复执行迁移。

---

### P2-3 私有连接方法被跨模块调用

> 状态：已修复（2026-12-08）。新增 `Database.reset_alert_flags()`，`QuotaEngine._reset_alert_flags()` 改为调用公开方法；全库仅 `storage.py` 与测试出现 `_connect`。

**现状**

`QuotaEngine._reset_alert_flags()`（`wequota/quota.py:302`）直接调用 `self.db._connect()` 并手写 SQL。

**风险**

- 绕过存储层接口，连接配置（busy_timeout/事务）变化时行为不一致。
- 破坏分层，后续替换存储实现会漏改。

**建议**

1. 在 `Database` 增加 `reset_alert_flags(account_id, peer_id, window_start)`。
2. `QuotaEngine` 只调用公开方法。
3. 用 `ruff`/`mypy` 或简单 grep 规则禁止跨模块访问 `_connect`。

**验证**

- 全库搜索 `_connect` 只出现在 `storage.py` 与测试中。

---

### P2-4 单 `SyncWorker` 承载多账号

> 状态：部分修复（2026-12-08）。`_engines` 已加锁，避免并发重复创建；「是否支持多账号并行采集」仍是产品决策，未改动采集线程模型。回归验证见 `tests/test_collect_api.py` 的多账号引擎用例。

**现状**

`create_app()` 只创建一个 `SyncWorker`，账号由 `app.state.default_account_id` 与 `_engines` 字典补足（`wequota/app.py:288`）。切换账号只改前端参数，后台采集仍只跑一个账号。

**风险**

- 多账号时只有默认账号在持续采集，其它账号数据陈旧。
- 合并/切换/线程状态耦合，容易出现「界面切了账号但采集没切」。
- `_engines` 无锁，理论上并发请求会重复创建引擎（幂等但浪费）。

**建议**

1. 明确产品边界：v0.1 是否只支持单账号采集？如果是，前端应隐藏多账号切换或明确标注「只读历史」。
2. 若要支持多账号，按账号创建 `SyncWorker` 管理器，统一生命周期与开关。
3. 用锁保护 `_engines`，或启动时预创建。
4. 在 `docs/ACCOUNT-IDENTITY.md` 补充多账号采集的运行模型。

**验证**

- 两账号配置下，`/api/sync/status` 能分别报告各自状态。
- 切换账号后新消息写入正确账号。

---

### P2-5 `app.py` 单文件路由膨胀

> 状态：已修复（2026-12-08）。`app.py` 从 832 行降到约 325 行，只保留应用装配、鉴权/安全头中间件、生命周期与静态托管；路由拆到 `wequota/routers/`（accounts / sync / alerts / quota / stats / ingest / settings），共享依赖集中在 `routers/deps.py::AppContext`。40 条路由与拆分前逐条比对一致，响应结构未变。回归测试见 `tests/test_routers.py`。

**现状**

`wequota/app.py` 约 761 行，包含应用装配、鉴权、账号、同步、告警、额度、统计、导入、设置、静态托管全部路由。

**风险**

- 路由、依赖、状态互相可见，修改一处容易影响其它模块。
- 难以按领域做单元测试和权限控制。
- 与 `App.vue` 的大文件问题叠加，定位成本高。

**建议**

按领域拆 `APIRouter`：

- `routers/accounts.py`、`routers/sync.py`、`routers/alerts.py`
- `routers/quota.py`、`routers/stats.py`、`routers/imports.py`、`routers/settings.py`
- `deps.py` 提供 `get_db`、`get_engine`、`current_account`
- `create_app()` 只负责装配与 lifespan

拆分时保持 URL 与响应结构不变，先做「移动代码」再做行为修改。

**验证**

- 现有 API 测试全部通过。
- OpenAPI 路径列表与拆分前一致。

---

### P2-6 统计边界与聚合口径

> 状态：已修复（2026-12-08）。新增 `stats._in_window()`，`summarize()` 与 `bucketize()` 统一为左闭右开 `[start, end)`。回归测试见 `tests/test_stats.py::test_summary_and_bucketize_agree_on_window_boundary`。

**现状**

- `summarize()` 用 `timestamp <= end`（闭区间，`wequota/stats.py:127`）。
- `bucketize()` 用 `ts >= start and ts < end`（左闭右开，`wequota/stats.py:83`）。
- 实测恰好落在 `end` 的消息：`summary` 计 1 条，`bucketize` 计 0 条。

**风险**

- 总览数字与时段图/报表在边界时刻不一致。
- 跨日边界可能出现「总数有、图表没有」或反之。

**建议**

1. 统一为左闭右开 `[start, end)`；`end=now` 时天然排除未来消息。
2. 在 `stats.py` 文档中写明口径，所有聚合函数复用同一过滤函数。
3. 增加边界测试：消息恰好在 `start`、`end`、`end-1s`。

**验证**

- 同一批数据下 `summary.messages == sum(bucketize.messages)`。

---

### P2-7 `/api/peers` 全量返回

> 状态：已修复（2026-12-08）。`/api/peers` 新增 `q/limit/offset` 搜索分页，`list_peer_summaries()` 支持 SQL 侧过滤与分页；不传 `limit` 时保留全量以兼容现有虚拟列表。回归测试见 `tests/test_api.py::test_peers_endpoint_supports_search_and_paging`。

**现状**

`/api/peers`（`wequota/routers/stats.py:172`）一次返回当前账号全部联系人摘要。本机约 2.8 万联系人时响应约 1.9MB、约 0.5 秒。前端虽有虚拟滚动，但仍一次性拉全量。

**风险**

- 首屏与切账号时网络和 JSON 解析开销大。
- 联系人继续增长后内存峰值上升。
- 无 `ETag`/`Last-Modified`，每次 `loadAll()` 都重复传输。

**建议**

1. 后端增加分页/游标：`?q=&limit=200&cursor=`，默认按消息数排序。
2. 前端下拉/搜索改为防抖请求，虚拟列表只保留当前窗口数据。
3. 增加 `ETag` 或 `If-None-Match`，联系人未变时返回 304。
4. 若必须保留全量接口，增加 gzip 压缩并单独命名（如 `/api/peers/all`）。

**验证**

- 2.8 万联系人下首屏请求 < 200KB。
- 搜索「张三」只返回匹配项，响应 < 100ms。

---

### P2-8 `/api/messages` 缺少分页

> 状态：已修复（2026-12-08）。新增 `after_id`/`before_id` 游标与 `next_after_id`；`total` 改为同条件真实 `COUNT(*)`（新增 `count_query_messages()`），另返回 `returned`。回归测试见 `tests/test_api.py::test_messages_endpoint_paginates_with_cursor`。

**现状**

`list_messages` 只支持 `limit`（最大 5000），没有 offset/cursor；`total` 返回的是本页条数，不是总数。

**风险**

- 调用方无法稳定翻页；`total` 字段具有误导性。
- 大账号下按时间范围查询仍可能返回过多行。

**建议**

1. 增加 `before_id` / `after_id` 或 `(timestamp, id)` 游标。
2. `total` 改为真实 `COUNT(*)`，或改名为 `returned`。
3. 默认 `account_id` 使用 `account_of()`（同 P0-6）。

**验证**

- 两页数据无重复、无遗漏。
- `total` 与数据库计数一致。

---

### P2-9 排行榜的 N+1 查询

> 状态：已修复（2026-12-08）。新增 `QuotaEngine.usage_many()` 与 `Database.get_usage_many()`，排行榜一次取规则、一次 `IN` 取用量；`stats_ranking` 已改用批量接口。回归测试见 `tests/test_quota_api.py::test_usage_many_matches_single_reads`。

**现状**

`stats_ranking`（`wequota/routers/stats.py:39`）先取排行榜，再对每个 peer 调用 `engine.usage()`；`usage()` 每次都 `get_rule()` + `get_usage()`，各新建一次连接。

**风险**

- `limit=200` 时单请求约 400 次数据库往返。
- 与 P2-1 的连接开销叠加，排行榜响应变慢。

**建议**

1. 批量查询规则与用量：一次 `WHERE peer_id IN (...)` 取回。
2. 或者在 SQL 中直接 join `quota_rules` / `quota_usage` 计算。
3. 缓存规则（变更时失效），避免每请求重复读。

**验证**

- 排行榜请求的 SQL 次数从 O(n) 降到 O(1)。
- 200 条排行榜响应时间明显下降。

---

### P2-10 导入 `wequota.app` 的副作用

> 状态：已修复（2026-12-08）。`wequota.app` 改为模块 `__getattr__` 惰性入口：`import wequota.app` 不再建库，`uvicorn wequota.app:app` 首次读取属性时才按 `config.json` 装配。回归测试见 `tests/test_deploy.py`。

**现状**

`wequota/app.py:365` 在模块导入时执行 `app = create_app(config_path="config.json")`。`create_app()` 会 `Database(DEFAULT_DB_PATH).init()`，在**当前工作目录**创建 `data/wequota.db`。

**风险**

- 任何 `import wequota.app`（脚本、测试收集、文档工具）都会创建数据库文件。
- 在只读目录或错误工作目录下导入会失败。
- 与 `uvicorn wequota.app:app` 的便利性绑定，缺少显式工厂。

**建议**

1. 保留 `wequota.app:app` 作为兼容入口，但把创建逻辑延迟到第一次访问，或改用 `uvicorn --factory wequota.app:create_app`。
2. 文档推荐 `wequota` CLI 启动，`uvicorn` 入口标注「会读取当前目录 config.json」。
3. 测试中统一使用 `create_app(db=...)`，避免导入副作用。

**验证**

- 在空临时目录 `import wequota.app` 不再生成 `data/`。
- `uvicorn wequota.app:app` 仍可启动。

---

### P2-11 生命周期与优雅停机

> 状态：已修复（2026-12-08）。`create_app()` 使用 `FastAPI(lifespan=...)`，退出时等待并停止同步线程；`SyncWorker.wait_idle()` 供需要独占数据库的操作使用。回归测试见 `tests/test_collect_api.py::test_lifespan_stops_running_sync_worker`。

**现状**

`create_app()` 没有 `lifespan`/`shutdown` 钩子；`cli.main()` 直接 `uvicorn.run(app, ...)`（`wequota/cli.py:541`）。`SyncWorker` 是 daemon 线程，停止依赖进程退出。

**风险**

- Ctrl+C 时正在进行的采集/计量可能被中断，游标与消息可能短暂不一致（幂等可恢复，但体验差）。
- 测试或嵌入式使用时无法显式关闭后台线程。
- 无法在启动时统一做迁移、备份、资料刷新等任务。

**建议**

1. 用 `FastAPI(lifespan=...)` 管理 `SyncWorker.start()/stop()`、转写器释放、数据库关闭。
2. `cli.main()` 注册 `atexit` 或信号处理，调用 `worker.stop(timeout=...)`。
3. 启动任务：数据库迁移 → 每日快照 → 资料刷新（后台）。
4. 增加「停机时等待当前 poll 完成」的开关与超时。

**验证**

- Ctrl+C 后日志出现「同步线程已停止」。
- 反复启动/停止无残留线程与锁文件。

---

### P2-12 计量流水线并发

> 状态：已修复（2026-12-08）。`MeteringPipeline` 增加内部锁，`run_until_drained()` 整轮持锁；`WhisperTranscriber` 的模型加载与转写共用一把锁串行执行。回归测试见 `tests/test_metering.py::test_pipeline_serializes_concurrent_runs`。

**现状**

- `SyncWorker.poll_once()` 持有 `self._lock` 调用 `pipeline.run_until_drained()`。
- `/api/meter/run`（`wequota/routers/ingest.py:39`）直接调用同一个 `pipeline.run_until_drained()`，不经过 `SyncWorker` 锁。
- `WhisperTranscriber._model` 懒加载无锁（`wequota/transcribe.py:275`），转写器跨线程共享。

**风险**

- 手动计量与后台同步可能同时处理同一批 `pending_messages`，重复转写/重复写 token。
- 首次加载 Whisper 模型时可能被并发触发多次，内存峰值翻倍。
- faster-whisper 模型是否线程安全取决于底层实现，当前没有串行化保护。

**建议**

1. 给 `MeteringPipeline` 增加内部锁，`run_once/run_until_drained` 串行执行。
2. `/api/meter/run` 复用 `SyncWorker` 的锁，或改为「请求后台任务」而非同步执行。
3. `WhisperTranscriber` 的模型加载加 `threading.Lock`，`transcribe()` 串行化或使用专用工作线程。
4. 增加并发测试：两个线程同时跑 pipeline，断言每条消息只计量一次。

**验证**

- 并发调用下 `token_count` 不被覆盖为不同值。
- 模型只加载一次（日志/计数断言）。

---

### P2-13 首次全量回填性能

**现状**

`HuohuoerCollector.fetch()` 按联系人逐个读取，首次全量回填默认每联系人上限 5000 条，联系人约 2.8 万。`HANDOFF.md` 已把「首次全量回填仍慢」列为未完成项。

**风险**

- 首次启动可能长时间占用 CLI/磁盘，前端进度条停留很久。
- 用户容易误以为卡死并重启，导致重复回填。

**建议**

1. 明确回填策略：优先最近 N 天/最近活跃联系人，再后台补齐历史。
2. 增加「回填队列」与断点续传（per-peer 游标已有，可复用）。
3. 进度上报加入「已处理联系人/总联系人/预计剩余时间」。
4. 文档说明首次启动预期耗时与可配置项（`full_backfill_limit`）。
5. 评估批量读取多个联系人表，减少 CLI 启动次数。

**验证**

- 2.8 万联系人规模下记录基线耗时。
- 中断后重启能从断点继续，不重复入库。

---

## 5. P3：前端工程化

### P3-1 拆分 `App.vue`

**现状**

`web/src/App.vue` 约 75KB / 2405 行，集中了：

- 账号切换、合并、令牌输入；
- 统计加载、联系人搜索、虚拟列表；
- GSAP 时间线、滚动监听、导航；
- 大量模板与样式。

**风险**

- 单文件改动冲突概率高，审查困难。
- 状态与副作用（定时器、事件监听、动画）耦合，容易出现泄漏。
- 难以对单个功能做单元测试。

**建议**

按职责拆 composables 与组件：

- `composables/useAccounts.ts`：账号列表、切换、合并、令牌。
- `composables/useStats.ts`：summary/ranking/types/timeseries 加载与错误处理。
- `composables/useSync.ts`：同步状态轮询、进度、启停。
- `composables/usePeers.ts`：联系人加载、搜索、虚拟滚动。
- `composables/useMotion.ts`：GSAP 时间线、ScrollTrigger、reduce-motion。
- 子组件：`AccountSwitcher.vue`、`PeerDrawer.vue`、`TokenDialog.vue`、`HeroSection.vue`。

拆分顺序建议从「无业务耦合」的动效与联系人列表开始，最后再拆账号状态。

**验证**

- 拆分后构建通过，页面截图与交互回归一致。
- `App.vue` 降到 500 行以内。

---

### P3-2 前端包体与按需加载

**现状**

- 构建产物 `index-CQXzvP-F.js` 约 834.8KB（gzip 约 289.2KB），CSS 约 249.3KB（gzip 约 34.2KB）。
- `EChart.vue` 已使用 `echarts/core` 按需注册，但 ECharts 仍占大头。
- `vite.config.js` 未配置 `manualChunks`，也没有路由级懒加载。

**风险**

- 首屏下载与解析时间偏长，弱网/低端设备体验差。
- 单个 chunk 缓存粒度粗，改一点代码导致整包失效。

**建议**

1. `build.rollupOptions.output.manualChunks` 拆分 `echarts`、`gsap`、`vue`、`weui`。
2. 图表组件用 `defineAsyncComponent` + `IntersectionObserver`，进入视口再加载。
3. 检查 ECharts 是否只注册实际使用的图表与组件，移除未用模块。
4. 开启 gzip/brotli 预压缩（构建插件或服务端中间件）。
5. 设定包体预算：首屏 JS gzip < 200KB，超出时 CI 警告。

**验证**

- `npm run build` 后主 chunk gzip 明显下降。
- Lighthouse/Performance 面板首屏指标改善。

---

### P3-3 前端质量工具

**现状**

`web/package.json` 只有 `dev/build/preview`，没有 ESLint、Prettier、TypeScript、`vue-tsc`。

**风险**

- 未使用变量、拼写错误、隐式 `any`、模板表达式错误只能靠运行时发现。
- 代码风格不统一，review 噪声大。

**建议**

1. 引入 ESLint + `eslint-plugin-vue` + Prettier，先以警告模式接入。
2. 渐进式 TypeScript：至少给 `api.js`、composables 加 JSDoc 或迁移为 `.ts`。
3. 增加 `npm run lint`、`npm run typecheck`，接入 CI。
4. 配置 `lint-staged` + `husky`（可选），提交前只检查改动文件。

**验证**

- CI 中 lint/typecheck 通过。
- 新增代码不再引入未使用变量。

---

### P3-4 前端可访问性与交互细节

**现状**

- 大量自定义按钮、弹窗、虚拟列表；部分交互依赖鼠标/滚动。
- 深空主题固定暗色，`prefers-reduced-motion` 已有处理。

**风险**

- 键盘用户难以操作联系人列表/弹窗。
- 屏幕阅读器缺少必要的 `aria-*` 与焦点管理。
- 移动端弹窗滚动穿透、焦点陷阱可能不完整。

**建议**

1. 弹窗使用 `role="dialog"`、`aria-modal="true"`、打开时聚焦首个可操作元素、关闭后归还焦点。
2. 联系人列表支持上下键选择、Enter 打开、Esc 关闭。
3. 检查颜色对比度（尤其 muted 文本与深色背景）。
4. 为图标按钮补 `aria-label`，为进度条补 `aria-valuenow`。
5. 用键盘与屏幕阅读器做一次手工回归。

**验证**

- 只用键盘完成「切账号 → 搜索联系人 → 打开额度弹窗 → 保存」。
- axe/Lighthouse 可访问性无严重问题。

---

## 6. P3：测试、CI 与文档

### P3-5 测试速度与稳定性

**现状**

- 35 个测试文件，全量运行在本机曾超过 300 秒；本轮 120 秒超时未跑完。
- `tests/test_sync.py:193` 使用真实 `time.sleep(0.01)`。
- 测试临时目录通过 `tests/conftest.py` 迁移到仓库 `.tmp/pytest`，规避 `/tmp` 容量问题。

**风险**

- 本地开发很少跑全量，回归发现问题晚。
- CI 20 分钟超时存在风险，慢测试会拖累反馈。
- 真实 sleep 在慢机器上可能不稳定。

**建议**

1. 用可注入的 `sleeper`/`clock` 替代真实 sleep（`SyncWorker` 已支持注入）。
2. 给慢测试打 `@pytest.mark.slow`，默认本地只跑快速集，CI 跑全量。
3. 引入 `pytest-xdist` 并行（注意 SQLite 临时库隔离）。
4. 输出 `--durations=20`，持续优化最慢的 20 个用例。
5. 设定目标：快速集 < 60 秒，全量 < 5 分钟。

**验证**

- `pytest -m "not slow"` 在 60 秒内完成。
- CI 稳定通过，无随机失败。

---

### P3-6 CI 质量门槛

**现状**

`.github/workflows/ci.yml` 只做：

- `pip check`、`compileall`；
- `pytest`；
- `npm ci && npm run build`。

缺少 lint、类型检查、覆盖率、依赖审计、产物 smoke test。

**风险**

- 语法/类型/风格问题进入主分支。
- 依赖漏洞没有自动发现。
- 构建成功但静态资源路径/入口错误无法发现。

**建议**

1. 后端：`ruff check`、`ruff format --check`、`mypy`（渐进式，先只检查核心模块）。
2. 前端：`npm run lint`、`npm run typecheck`。
3. 覆盖率：`pytest --cov=wequota --cov-report=term-missing`，设最低阈值（如 70%）并逐步提高。
4. 依赖审计：`pip-audit`、`npm audit --omit=dev`（允许已知例外清单）。
5. 产物 smoke：启动应用后请求 `/api/health` 与 `/`，断言 200 且包含入口脚本。
6. 缓存优化：Python 依赖与 `web/node_modules` 分层缓存。

**验证**

- 新增一个有 lint 错误的提交会被 CI 拦截。
- 构建产物 smoke test 能在 CI 中通过。

---

### P3-7 依赖声明单一来源

**现状**

依赖同时出现在：

- `pyproject.toml`（`dependencies` + dev extras）
- `requirements.txt`
- `requirements-dev.txt`
- `requirements.lock`

版本号在 `wequota/__init__.py` 与 `pyproject.toml` 重复（均为 `0.1.0`）。

**风险**

- 四处版本不一致时，本地/CI/发布行为不同。
- 升级依赖需要改多处，容易漏。
- 包版本与代码版本漂移。

**建议**

1. 以 `pyproject.toml` 为唯一来源；`requirements*.txt` 由工具生成（如 `pip-compile`）或明确标注「生成文件，勿手改」。
2. 版本号单一来源：`wequota/__init__.py` 读取 `importlib.metadata.version("wequota")`，或构建时注入。
3. CI 增加一致性检查：`pyproject` 与 lock 文件依赖集合一致。
4. 现有 `tests/test_dependency_contract.py` 可扩展为一致性测试。

**验证**

- 修改 `pyproject.toml` 后重新生成 lock，CI 通过。
- `python -c "import wequota; print(wequota.__version__)"` 与包元数据一致。

---

### P3-8 文档补齐

**现状**

已有：

- `README.md`、`CONTRIBUTING.md`、`SECURITY.md`
- `docs/ACCOUNT-IDENTITY.md`、`docs/FRONTEND-STACK.md`、`docs/MODELS.md`
- `HANDOFF.md`

缺少：

- `docs/ARCHITECTURE.md`：进程模型、线程模型、数据流、模块边界。
- `docs/API.md`：接口清单、参数、响应、鉴权、错误码。
- `docs/DATA-MODEL.md`：表结构、索引、账号隔离键、迁移历史、ERD。
- `docs/OPERATIONS.md`：部署、备份/恢复、故障排查、日志位置、端口选择。
- `CHANGELOG.md`：版本变更与迁移说明。
- `docs/TESTING.md`：测试分层、慢测试标记、夹具说明。

另外 `HANDOFF.md` 顶部仍写「当前未提交到公开仓库」，但 `git ls-files` 已包含该文件，属于文档漂移。

**风险**

- 新成员只能从 `HANDOFF.md` 和源码反推架构，容易误解线程模型、账号隔离键与迁移历史。
- API 变更没有单一参考，前后端契约漂移（如 P0-4）无法在评审时发现。
- 没有 `CHANGELOG.md` 时，升级用户不知道配置/数据库是否需要迁移。
- 故障排查缺少手册，`database is locked`、采集器未安装、端口占用等问题会被反复询问。
- `HANDOFF.md` 的过时描述会误导新会话，产生错误的现状判断。

**建议**

1. 优先补 `ARCHITECTURE.md` 与 `DATA-MODEL.md`，它们是后续重构（P2-5/P2-2）的前提。
2. `API.md` 可从 FastAPI OpenAPI 导出后人工补充鉴权与错误语义，避免手写漂移。
3. `OPERATIONS.md` 写清：只监听 `127.0.0.1`、配置/数据目录、每日快照、如何恢复、常见 `database is locked`/采集失败处理。
4. 修正 `HANDOFF.md` 的提交状态与当前数据规模描述，避免误导新会话。
5. 在 `README.md` 增加「文档索引」，链接以上文件。

**验证**

- 新成员按 `ARCHITECTURE.md` + `OPERATIONS.md` 能独立启动并恢复一份备份。
- `API.md` 的接口列表与 `/openapi.json` 一致。

---

## 7. 建议实施顺序

### 里程碑 1：先修数据正确性（1–2 天）

> 状态：P0-1 至 P0-8 已全部实现并通过全量测试（2026-12-06）。

1. P0-1 待计消息按账号过滤。
2. P0-2 解决 `run_pending` 饥饿（按规则/账号缩小扫描 + 游标）。
3. P0-3 统一时间基准与窗口比较。
4. P0-4 修复额度保存方法。
5. P0-5 `iter_metered` 去掉静默截断。
6. P0-6 `/api/messages` 默认账号隔离。
7. P0-7 删除规则携带账号。
8. P0-8 停用规则时不丢消息。
9. 为以上每项补回归测试，跑一次真实库校验。

验收标准：额度、总览、时段图、周报在双账号和跨时区场景下与数据库手工查询一致。

### 里程碑 2：安全与可靠性（2–3 天）

> 状态：P1-1 至 P1-15 已实现并通过全量测试（2026-12-06）；P1-4 的密钥环加密存储仍为后续项。

1. P1-1 令牌传递与默认值。
2. P1-2 布尔解析。
3. P1-3 账号资料探测改为显式刷新。
4. P1-4 配置原子写与秘密保护。
5. P1-5 合并账号暂停同步线程。
6. P1-6 规则保存只补计当前 peer。
7. P1-7/P1-8 告警计数与默认账号修正。
8. P1-9 切换窗口类型后重建当前窗口用量。
9. P1-10 告警列表与 WebSocket 按账号隔离。
10. P1-11/P1-12 提醒冷却账号隔离与免打扰补发。
11. P1-13 发送失败不写冷却并支持重试。
12. P1-14 重新计量时清理窗口用量。
13. P1-15 演示入口与手动计量按账号。

验收标准：脚本/浏览器/重启三种路径行为一致；配置损坏可恢复；合并期间无并发写入。

### 里程碑 3：架构与性能（1–2 周，按需）

> 状态：P2-1/2/3/5/6/7/8/9/10/11/12 已实现（2026-12-08）；P2-4 只做了 `_engines` 加锁，多账号采集仍待产品决策；P2-13 回填性能优化未做。

1. P2-1 连接策略与批量事务。
2. P2-2 迁移版本框架。
3. P2-3 去除私有 `_connect` 调用。
4. P2-5 拆分路由。
5. P2-7/P2-8 分页与缓存。
6. P2-9 排行榜批量查询。
7. P2-11/P2-12 生命周期与流水线锁。

验收标准：`run_pending(500)` < 1s；2.8 万联系人首屏联系人请求 < 200KB；并发测试通过。

### 里程碑 4：前端与工程化（持续）

1. P3-1 拆分 `App.vue`。
2. P3-2 包体优化。
3. P3-3 lint/typecheck。
4. P3-5 慢测试治理。
5. P3-6 CI 质量门槛。
6. P3-7 依赖单一来源。
7. P3-8 文档补齐。

验收标准：首屏 JS gzip < 200KB；快速测试 < 60 秒；CI 拦截 lint/type 错误；文档索引完整。

---

## 8. 回归与验收清单

数据正确性：

- [ ] 双账号各写入待计消息，分别 `run_pending()`，用量互不影响。
- [ ] 前 600 条无规则消息不会阻塞第 601 条有规则消息。
- [ ] `TZ=Asia/Shanghai` 下，UTC 存储的 `00:30` 消息计入当天。
- [ ] 额度弹窗保存返回 200，规则可在列表查询到。
- [ ] 超过 5 万条消息时，`days=0` 总览与数据库计数一致。
- [ ] `/api/messages` 不带账号只返回默认账号。
- [ ] 切到 B 后删除规则，只删 B 的规则，A 的不受影响。
- [ ] 停用规则期间的消息，在启用后能被补计。

安全与可靠性：

- [ ] 访问日志不出现 token。
- [ ] `"false"` 正确解析为 `False`。
- [ ] `GET /api/accounts` 不产生写事务。
- [ ] 配置写入中断后仍可启动。
- [ ] 合并账号期间同步线程暂停，完成后恢复。
- [ ] 保存 A 规则不影响 B 的用量。
- [ ] 日/周/月/自定义窗口切换后，用量等于该窗口内消息 token 之和。
- [ ] 只看 A 账号时，告警列表与 toast 不含 B 的告警。
- [ ] 两个账号同 peer 同档位，冷却期内各自都能发出提醒。
- [ ] 免打扰期间触发的告警，结束后会被补发或保留可见。
- [ ] 通道首次失败后恢复，下一轮能补发成功。
- [ ] 重新计量后额度用量不翻倍。
- [ ] 默认账号不是 `wxid_demo` 时，演示数据写入默认账号。

P1 安全与可靠性补充：

- [ ] `?token=` 请求返回 401，Bearer 成功。
- [ ] WebSocket 用一次性 ticket 连接，重复使用被拒。
- [ ] 响应头包含 `nosniff`、`Referrer-Policy: no-referrer`、CSP。
- [ ] 开关传 `"false"`/`"off"` 真正关闭，非法值返回字段错误。
- [ ] `GET /api/accounts` 不写库；`POST /api/accounts/refresh-profile` 才刷新。
- [ ] `config.json` 原子写，中断后旧文件仍可解析，存在 `.bak`。
- [ ] `/api/stats/total` 缺省返回默认账号总量。
- [ ] 总览 `alerts` 等于窗口内真实告警数（可 > 1000）。

工程化：

- [ ] `pytest -m "not slow"` < 60 秒。
- [ ] `ruff`、`mypy`、`npm run lint`、`npm run typecheck` 通过。
- [ ] CI 产物 smoke test 通过。
- [ ] 首屏 JS gzip < 200KB。
- [ ] `docs/` 文档索引与 `/openapi.json` 一致。

P2 架构与性能补充（2026-12-08）：

- [ ] 每个连接 `busy_timeout >= 1000`、`foreign_keys=1`、`journal_mode=wal`。
- [ ] `apply_usage_batch` 中途失败时整批回滚。
- [ ] 重复 `init()` 不重复执行迁移，`PRAGMA user_version` 为最新。
- [ ] 旧库升级后新增列齐全、时间戳已规范化。
- [ ] `summary.messages` 等于 `bucketize` 各桶消息数之和。
- [ ] `/api/peers?q=&limit=&offset=` 分页无重复无遗漏。
- [ ] `/api/messages` 用 `after_id` 翻页，`total` 与数据库计数一致。
- [ ] `usage_many()` 结果与逐个 `usage()` 一致。
- [ ] `import wequota.app` 不创建 `data/`。
- [ ] 应用退出后同步线程已停止。
- [ ] 三线程并发跑计量流水线，每条消息只计量一次。
- [ ] `wequota/routers/` 拆分后 40 条路由与拆分前一致。

---

## 9. 附：本轮审阅的复现要点

以下命令只用于说明问题，不代表已修复。所有数据均使用临时库或聚合数字，不包含真实联系人/聊天内容。

> P0-1 至 P0-8、P1-1 至 P1-15 已修复；下方条目现由回归测试覆盖，保留原始复现描述仅作历史参照。

1. **待计消息跨账号**：两个账号各写 100 token 的消息，`QuotaEngine(db, "accA").run_pending()` 后 `usage("peerX") == 200`，`accB` 为 0。
2. **待计消息饥饿**：写入 600 条无规则消息，连续 `run_pending()` 三轮，`pending` 始终为 600。
3. **时区窗口**：UTC 存储的 `2026-10-01T00:30+08:00` 消息，用本地 `2026-10-01T00:00+08:00` 边界查询返回 0 行。
4. **额度接口方法**：`POST /api/quota/rules` 返回 405，`PUT` 返回 200。
5. **计量截断**：写入 50,100 条计量消息，`iter_metered()` 只返回 50,000 条。
6. **布尔解析**：`PUT /api/settings {"values":{"collector.enabled":"false"}}` 后读取仍为 `True`。
7. **联系人响应体量**：约 2.8 万联系人时 `/api/peers` 约 1.9MB、约 0.5 秒。
8. **包体**：`index-*.js` 约 834.8KB（gzip 约 289.2KB），`index-*.css` 约 249.3KB（gzip 约 34.2KB）。
9. **切换窗口丢用量**：日额度下 `usage == 100`，把同一条规则改成月额度后 `usage == 0`。
10. **删除规则串账号**：默认账号 `accDefault` 与 `accOther` 各有一条 `p1` 规则，在不带 `account_id` 的 `DELETE /api/quota/rules/p1` 后，被删掉的是默认账号的规则。
11. **告警串账号**：默认账号为 `accA` 时，`GET /api/alerts` 同时返回 `accB` 的告警。
12. **提醒冷却串账号**：`accA`/`p1` 发过 `warn` 后，`accB`/`p1` 的 `warn` 在冷却期内被丢弃。
13. **免打扰丢告警**：23:30 触发 `exceeded`，免打扰 `[23, 7]` 下不发送；次日 08:00 再跑 `run_pending()` 事件数为 0。
14. **停用规则吞消息**：`enabled=False` 时写入 100 token，`run_pending()` 后 `quota_applied=1`；启用规则后 `usage` 仍为 0。
15. **发送失败仍冷却**：通道首次返回失败后，立即重试 `dispatch` 返回 `{}`，通道调用次数保持 1。
16. **重算翻倍**：100 token 消息计量后 `usage==100`；`reset_metering()` 后再计量并 `run_pending()`，`usage==200`。
17. **演示写错账号**：应用默认账号改为其它值后，无参调用 `/api/ingest/mock` 仍写入 `wxid_demo`，默认账号无新增。

> 上述结论基于当前 `master` 工作区代码；修复时请以最新代码为准，并为每项补充对应的自动化测试。
