# WeQuota 交接文档（HANDOFF）

> 更新时间：2026-11-16  
> 适用对象：第一次接触本项目、完全没有上下文的新会话。
> 本文件是本地交接文件，当前未提交到公开仓库。

---

## 1. 一句话说明

WeQuota 是一个**本地优先**的微信聊天 Token 用量分析工具：外部 `wechat-cli`
只读解密微信数据库，WeQuota 读取解密副本，把消息折算成 Token，提供 WeUI + GSAP
数据大屏、联系人额度、提醒、年度热力图和语音转写。

项目**不包含**微信数据库解密代码，也不上传聊天内容。

---

## 2. 当前项目位置

| 项目 | 路径 |
|------|------|
| 新开发目录（当前唯一开发目录） | `F:\4Fun\WeQuota` |
| Python 虚拟环境（保持不变） | `E:\python_envs\wequota` |
| 旧目录（已停止开发，只保留作历史参考） | `E:\项目学习\we-quota` |
| 本地真实数据库 | `F:\4Fun\WeQuota\data\wequota.db` |
| 本地真实配置（含真实 SMTP 授权码） | `F:\4Fun\WeQuota\config.json` |
| 前端本地构建产物 | `F:\4Fun\WeQuota\wequota\webapp\` |
| 本地语音模型 | `F:\4Fun\WeQuota\assets\models\faster-whisper-tiny\` |

**不要再使用 `E:\项目学习\we-quota` 开发。** 新代码、文档、远程仓库都在
`F:\4Fun\WeQuota`。

真实数据规模（最近确认）：

- messages：52,402
- accounts：1
- contacts：27,991
- SQLite `integrity_check`：ok

---

## 3. 远程仓库

两个远程仓库都已配置，`master` 分支已推送同一提交：

- GitHub：<https://github.com/Goose-2950/WeQuota>
- Gitee：<https://gitee.com/zhongdongdae/wequota>

当前最新提交：

```text
76d0e53 docs: add repository links and build setup
```

本地 remote：

```text
github  https://github.com/Goose-2950/WeQuota.git
gitee   https://gitee.com/zhongdongdae/wequota.git
```

注意：本地 `master` 当前 tracking 的是 `gitee/master`。推送两个远端时请显式执行：

```powershell
cd F:\4Fun\WeQuota
git push github master
git push gitee master
```

GitHub/Gitee 凭据在 Windows Git Credential Manager 中已保存。  
**不要在命令行打印 token、SMTP 授权码或真实 wxid。**

---

## 4. 本次任务已经完成什么

### 4.1 真实微信采集链路

- 使用外部 `SarielChin/wechat-cli` 0.3.0 读取解密副本。
- 真实账号已成功采集过：27/27 密钥、约 2.9 万联系人、616 个消息表。
- 已实现：
  - 增量游标 `(create_time, local_id)`，修复同一秒消息每轮重复读取
  - 全量回填和每联系人回填上限
  - catch-up 补读
  - 联系人通讯录同步（节流 10 分钟）
  - 只读打开解密副本，短暂锁库重试
- `wechat-cli` 不在仓库内；它是外部依赖。

### 4.2 Token 计量、额度、提醒

- 消息入库后自动跑 `MeteringPipeline` 计算 Token。
- 支持文字、语音、图片、视频、表情、通话等类型；语音可选 faster-whisper 本地转写。
- 支持日 / 周 / 月额度、预警阈值、冷却时间、免打扰时段。
- 支持桌面通知 / 邮件 / 大屏 WebSocket 提醒。
- 支持转账 / 红包资金事件识别（`--migrate-money` 可回填旧库）。

### 4.3 数据大屏

当前前端技术栈：

- Vue 3 + Vite
- ECharts
- **WeUI 2.6.26 原生组件**
- **GSAP 3.15.1**（`web/src/motion.js`）
- 不再使用 Vuetify / Naive UI / Inspira UI

已实现：

- 额度总览 KPI
- 时段 Token 面积图
- 年度消息频率热力图（GitHub 贡献图式，年份切换）
- 联系人消耗 TOP 10
- 额度列表 + 居中 WeUI 额度弹窗
- 联系人筛选：全部联系人 + 搜索 + 虚拟滚动
- 独立设置页：额度 / 提醒 / 邮件 / 采集 / 转写 / 其他
- 采集进度四阶段 + **本轮增量检查第二条进度条**
- 侧边栏「采集状态」实时显示：待启动 / 采集中 / 检查中 / 休眠 / 异常
- 深空主题（黑色星场 + 绿色行星光弧 + 深色玻璃控制台）
- GSAP 入场、滚动揭示、数字滚动、弹窗、进度条、toast
- 账号身份弹窗、多账号别名合并确认

### 4.3.1 2026-11-16 深空绿色界面重构

- 视觉从原来的浅色 / 深色双主题改为**深色专用**的「深空控制台」：
  纯黑星场、绿色行星边缘、白色标题、电光绿数据层。
- 新增 `web/src/components/SpaceBackdrop.vue`：
  - 程序化星场 canvas；
  - 桌面端加载本地 `web/public/media/planet-rim.mp4`，通过
    `mix-blend-mode: screen` + `hue-rotate(210deg)` 转成绿色；
  - 手机 / 竖屏 / `prefers-reduced-motion` 时退回 canvas 静态行星弧；
  - 天空区域只由视频提供动态，canvas 不写持续动画。
- `web/src/App.vue` 重排为：顶部导航 → 居中 Hero → 1204px 深色玻璃控制台。
  控制台内保留原功能：侧栏、采集进度、统计条、时段图、关键指标、
  年度热力图、额度、告警、排行、构成、周报、联系人虚拟列表。
- 控制台顶部新增绿色辉光线和 `panel-glow.png` 光带。
- 内置 Inter 可变字体 `web/src/assets/fonts/inter-latin-var.woff2`，不请求外部字体。
- GSAP 新入场时间线：导航下滑、标题逐行擦入、lede / 按钮错峰、
  面板上升、侧栏 / 顶栏 / 采集卡 / 统计格 stagger，图表和下方卡片用
  `ScrollTrigger.batch` 滚动揭示。
- 响应式：≤1080 顶部菜单收进菜单按钮、侧栏变横向 chips；
  ≤900 Hero 三行、统计两列、视频换 canvas；≤620 按钮纵向排列。
- `npm run build` 已通过，构建产物输出到 `wequota/webapp/`。
- 新增媒体素材：
  - `web/public/media/planet-rim.mp4`（约 400 KB）
  - `web/public/media/panel-glow.png`
  - `web/public/favicon.svg`
- 新增文档截图：`docs/screenshots/dashboard-hero.png`、
  `dashboard-console.png`，并更新 `settings.png`、`quota-dialog.png`。
- 顺手修复 `/api/peers` 在大数据量下 SQLite 临时表爆炸的问题：
  `list_peer_summaries` 先聚合联系人 / 消息名称，再单独统计消息数。
  真实 27,995 联系人约 0.2s 返回，前端虚拟列表和额度弹窗恢复正常。

### 4.4 初始化与数据安全

- `--setup` 检测到已有数据后会提示是否初始化覆盖：
  - 确认后旧库归档到 `data/backups/`
  - 下次启动重新读取微信
- 新增 `--reset-data` 用于非交互环境：

```powershell
python -m wequota.cli --setup --reset-data
```

- `config.json`、`data/`、`assets/models/`、`wequota/webapp/`、`web/node_modules/`
  都已 gitignore，不会提交真实聊天数据或 SMTP 凭据。

### 4.5 开源迁移

- 新目录：`F:\4Fun\WeQuota`
- 新仓库使用干净的初始提交历史（没有迁移旧仓库的杂乱历史）。
- 已清理不必要开发文件：
  - `HISTORY.md`
  - `HOWTODO.md`
  - `KEEPPROBLEMs.md`
  - `.opencode/`
  - `docs/records/`
  - `docs/superpowers/`
  - `docs/implementation-plan.md`
  - `docs/PLATFORM-VERIFICATION.md`
  - `.tmp*`、`.pytest_cache/`、`__pycache__/`
  - `web/node_modules/`、`vendor/`
- 保留必要文档：
  - `docs/ACCOUNT-IDENTITY.md`
  - `docs/FRONTEND-STACK.md`
  - `docs/MODELS.md`
- 新增：
  - `README.md`（开源展示版）
  - `LICENSE`（MIT）
  - `CONTRIBUTING.md`
  - `SECURITY.md`
  - `docs/screenshots/`（4 张合成演示数据截图）

### 4.6 验证状态

最近一次通过：

- `python -m pytest -q`：**486 passed**
- `python -m installer.verify_release --skip-model`：**7/7**
- `npm run build`：通过（2026-11-16 深空重构后复跑）
- SQLite integrity：ok
- GitHub / Gitee 远端 master 均指向 `76d0e53`

---

## 5. 当前卡点 / 未完成事项

### 5.1 按账号物理拆分数据文件夹（未实现）

用户希望：

```text
data/accounts/<stable_id>/
  wequota.db
  backups/
  logs/
```

并且同一稳定账号的不同微信号只对应一个目录。

当前实现是：

```text
data/wequota.db
```

一个 SQLite 库，按 `account_id` 逻辑隔离。  
没有直接做物理拆分，因为大屏目前支持在同一个进程里切换账号；一旦拆成多个 DB，
需要重构账号切换、合并、备份和 API 路由。必须先和用户确认：

- 是否接受“一个进程只加载一个账号 profile”；
- 切换账号时是否允许重启服务。

用户尚未确认，因此不要在未确认时直接迁移数据库目录。

### 5.2 真实微信回归尚未在新目录重新跑

最近一次真实全量采集验证发生在旧流程；之后又改了：

- `last_local_id` 同秒游标
- 增量检查进度
- 通讯录同步
- 联系人过滤

需要重新用真实微信确认：

1. 增量轮询不再固定重复读 311 条；
2. 增量检查第二条进度条正常走；
3. 登录微信后自动同步、自动转 Token；
4. 联系人筛选是否包含全部通讯录。

### 5.3 SMTP 邮件仍未复测

此前 163 SMTP 报 `535 authentication failed` / 587 STARTTLS 超时。  
需要用户重新生成 **16 位客户端授权码**，然后在设置页「邮件 → 发一封测试邮件」
或调用测试接口。**不要重试旧授权码。**

### 5.4 邮件“骂醒”文案未选定

之前生成了 8 段超限邮件候选，但用户还未选择。  
完整文案保存在旧目录：

```text
E:\项目学习\we-quota\docs\ALERT-EMAIL-COPY.md
```

新仓库没有把这份开发文案复制过去。用户选定后再接入
`wequota/alerting.py` 的纯文本 / HTML 邮件正文。

### 5.5 打包和其他平台

- Windows exe 打包暂缓
- SmartScreen 验证暂缓
- macOS 真机未验证
- Linux 仅代码兼容，未完整验证

### 5.6 采集速度仍有优化空间

已做：

- 同秒游标修复
- Name2Id / 表字段缓存
- 通讯录同步节流
- 全量回填开关 / 单联系人上限

但如果真实账号历史很长，首次全量回填仍然慢。  
后续可选方案：只扫描最近会话、分批并发读取、增加“快速模式”。  
注意：最近会话优先可能漏扫极冷门会话，必须先设计好周期性全量回扫。

---

## 6. 下一步建议（按优先级）

1. **先做真实微信回归验证**
   - 从 `F:\4Fun\WeQuota` 启动；
   - 观察一轮增量采集的 `messages` / `inserted`；
   - 确认不再固定重复 311 条；
   - 确认增量检查进度条和侧边栏状态。

2. **确认账号目录方案**
   - 如果用户接受 profile 模式，再实现 `data/accounts/<stable_id>/`；
   - 提前处理旧库迁移、备份、日志、账号切换；
   - 不要直接删除当前 `data/wequota.db`。

3. **SMTP 新授权码复测**
   - 使用 163 新授权码；
   - 测试成功后检查邮件正文、HTML 格式和提醒冷却。

4. **选定邮件文案并接入**
   - 从旧目录 `docs/ALERT-EMAIL-COPY.md` 选段落；
   - 加到 `render_body()` / HTML 模板；
   - 保留额度数字占位符，不要写死。

5. **打包**
   - 用户确认后再做 exe；
   - `wequota/webapp/` 需要先在本地构建；
   - 模型文件在 `assets/models/`，打包时由 installer 带入。

---

## 7. 踩过的坑，不要再踩

### 7.1 千万不要提交真实数据

- `config.json` 有真实 SMTP 授权码；
- `data/wequota.db` 有 5 万多条真实消息；
- `assets/models` 是本地模型；
- `wequota/webapp` 是本地构建产物。

这些都在 `.gitignore` 里。不要为了“方便运行”把它们加入 Git。

### 7.2 不要直接跑 `--setup`

当前 `data/wequota.db` 已有真实数据。`--setup` 会提示初始化覆盖，
如果误确认会把旧库归档并重新全量读取。  
普通启动用：

```powershell
E:\python_envs\wequota\Scripts\python.exe -m wequota.cli --no-wizard
```

### 7.3 前端没有 `node_modules`

迁移时**没有复制** `web/node_modules`。  
要重新构建前端必须先：

```powershell
cd F:\4Fun\WeQuota\web
npm ci
npm run build
```

构建输出到 `wequota/webapp/`。  
本地已有构建产物，但它在 Git 中被忽略。

### 7.4 不要重新引入旧 UI 栈

当前 UI 是 **WeUI + GSAP**。  
Vuetify、Naive UI、Inspira UI、motion-v、@vueuse 已经移除。  
新代码不要加回旧组件，否则包体和样式体系会再次混乱。

### 7.5 同秒游标不要退回 `>=`

同一秒内多条消息必须用：

```text
(create_time, local_id)
```

否则又会出现每轮重复读取整组消息（之前用户看到每轮固定 311 条）。

### 7.6 Windows 文件锁

- 迁移/归档数据库前先退出正在运行的 WeQuota；
- `Database.init()` 曾经泄漏连接，导致 Windows 无法移动 DB，已修复；
- 如果归档失败，先检查是否有 Python 进程占用 DB。

### 7.7 采集进度语义

- 主进度：一轮采集 + 入库 + 分析完成才 100%；
- 首轮完成后的自动轮询：主进度保持 100%，用**第二条**「本轮增量检查」进度条；
- 不要把自动增量检查打回 0；
- 也不要只在读取联系人时显示 100%。

### 7.8 联系人列表性能

- 通讯录有近 2.8 万联系人；
- `/api/peers` 会返回全部联系人；
- 前端使用虚拟滚动，只渲染可视区域；
- 不要把 `v-for` 直接渲染几万个 DOM 节点。

### 7.9 Gitee / GitHub 推送

- 两个 remote 都在：
  - `github` = Goose-2950/WeQuota
  - `gitee` = zhongdongdae/wequota
- 本地默认 tracking 是 `gitee/master`；
- 推送两个远端要显式执行两条命令；
- Gitee 的 Windows 凭据不是 Gitee API access token，不能直接当 API token 用；
- GitHub 可以用 Git Credential Manager 取到 token，但**不要打印 token**。

### 7.10 旧目录不要继续开发

`E:\项目学习\we-quota` 只作为历史参考，里面有：

- HISTORY/HOWTODO/KEEPPROBLEMs
- 旧 docs records
- 旧的开发日志

新代码统一写在 `F:\4Fun\WeQuota`。

---

## 8. 常用命令

```powershell
# 启动（使用现有真实配置）
cd F:\4Fun\WeQuota
E:\python_envs\wequota\Scripts\python.exe -m wequota.cli --no-wizard

# 后端测试
E:\python_envs\wequota\Scripts\python.exe -m pytest -q

# 发布自检
E:\python_envs\wequota\Scripts\python.exe -m installer.verify_release --skip-model

# 前端重构建
cd F:\4Fun\WeQuota\web
npm ci
npm run build

# 推送
cd F:\4Fun\WeQuota
git push github master
git push gitee master
```

---

## 9. 关键文件地图

| 文件 | 作用 |
|------|------|
| `wequota/collector/huohuoer.py` | 采集器、进度、全量/增量游标 |
| `wequota/collector/wechat_db.py` | 直读解密 SQLite、缓存、重试 |
| `wequota/sync.py` | 同步工作线程、进度、catch-up |
| `wequota/storage.py` | SQLite、账号、通讯录、游标、合并 |
| `wequota/app.py` | FastAPI 接口 |
| `wequota/alerting.py` | 邮件 / 桌面 / WebSocket 提醒 |
| `wequota/cli.py` | 启动、初始化覆盖、命令参数 |
| `web/src/App.vue` | 大屏布局、顶部导航、Hero、控制台侧栏、全部联系人虚拟列表 |
| `web/src/components/SpaceBackdrop.vue` | 星场 canvas、行星光弧视频 / canvas 兜底 |
| `web/src/styles.css` | 深空主题、WeUI 深色皮肤、字体和通用变量 |
| `web/src/theme.js` | ECharts 深空绿色图表色 |
| `web/public/media/planet-rim.mp4` | 桌面行星光弧循环视频（运行时转绿） |
| `web/public/media/panel-glow.png` | 控制台顶部辉光条 |
| `web/src/components/CollectionProgress.vue` | 主进度 + 增量检查第二进度 |
| `web/src/components/QuotaDialog.vue` | WeUI 额度弹窗 + 联系人搜索下拉 |
| `web/src/components/MessageHeatmap.vue` | 年度热力图 |
| `web/src/components/SettingsPanel.vue` | 设置页 |
| `web/src/motion.js` | GSAP 注册与工具 |
| `docs/ACCOUNT-IDENTITY.md` | 账号身份合并方案 |
| `docs/FRONTEND-STACK.md` | WeUI + GSAP + 深空视觉技术栈 |
| `docs/MODELS.md` | 语音模型说明 |
| `docs/screenshots/dashboard-hero.png` | 新深空首屏截图（匿名化演示数据） |
| `docs/screenshots/dashboard-console.png` | 新深空控制台截图（匿名化演示数据） |

---

## 10. 交接结论

项目已经完成可运行版本、真实数据迁移、开源 README 和双远端推送。  
下一次对话最应该做的是：

1. **真实微信回归最新采集游标和增量进度**；
2. **和用户确认是否要做 `data/accounts/<stable_id>/` profile 目录**；
3. **用新的 SMTP 授权码复测邮件**。

不要重新从旧目录开始，不要提交真实数据，不要把 WeUI/GSAP 换回旧 UI 栈。
