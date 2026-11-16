# 前端组件库与动效方案

更新：2026-11-16。数据大屏在保持 **WeUI 原生组件 + GSAP** 的前提下，
重构为「深空控制台」视觉：黑色星场、绿色行星光弧、深色玻璃面板和电光绿数据层。

## 组件库：WeUI

仍然使用 **`weui` 2.6.26**（MIT）的原生组件，不引入新的组件库或 UI 框架。

```bash
cd web
npm install weui gsap
```

入口：`web/src/main.js` 引入 `weui/dist/style/weui.css`，再加载
`web/src/styles.css` 做深空主题覆盖。

### WeUI 原生组件使用位置

| WeUI 组件 | 用途 | 位置 |
|------|------|------|
| `weui-panel` / `weui-panel__hd` / `weui-panel__bd` | 所有数据卡片、控制台侧栏卡片 | 各面板组件 |
| `weui-cells` / `weui-cell` | 额度列表、告警列表、设置项、账号身份 | 各组件 |
| `weui-btn` / `weui-btn_primary` / `weui-btn_mini` | 同步、筛选、保存、返回 | App / 各面板 |
| `weui-search-bar` | 联系人搜索 | `App.vue` |
| `weui-progress` | 采集进度、额度进度、关键指标 | 进度与指标组件 |
| `weui-badge` | 状态、年份、告警等级 | 各面板 |
| `weui-navbar` | 设置页分组切换 | `SettingsPanel.vue` |
| `weui-dialog` / `weui-mask` | 额度弹窗、账号身份、访问令牌 | `QuotaDialog.vue` / `App.vue` |
| `weui-switch` / `weui-input` | 设置和额度表单 | 设置 / 额度弹窗 |
| `weui-toptips` | 错误提示和实时告警 toast | `App.vue` / `AlertPanel.vue` |
| `weui-loading` | 同步按钮 loading | `App.vue` |

`body[data-weui-theme="dark"]` 和项目 `data-theme="dark"` 在 `index.html`
中固定写死。WeUI 的 `--weui-BRAND-*`、`--weui-BG-*`、`--weui-FG-*` 变量
统一桥接到深空色板；不再提供浅色/深色切换。

## 视觉系统

- **颜色**：背景 `#000`，文本 `#f5f8f6`，muted `#9aa9a0`，电光绿
  `#28e87d` / `#07c160`，危险 `#ff5a4f`。
- **字体**：`web/src/assets/fonts/inter-latin-var.woff2` 内置 Inter 可变字体
  （400–800），中文回退到 PingFang SC / Microsoft YaHei。
- **布局**：顶部导航 + 居中 Hero + 1204px 深色玻璃控制台。
  - 控制台内：214px 侧栏 + 主区；主区包含顶栏、采集进度、5 格统计条、
    时段图 / 关键指标双栏、年度热力图、额度 / 告警 / 排行 / 构成 / 周报 / 联系人筛选。
- **光弧**：桌面端使用本地 `web/public/media/planet-rim.mp4`，通过
  `mix-blend-mode: screen` 叠加在星场上，并用 `hue-rotate(210deg)` 把原始紫色
  转为绿色；`web/public/media/panel-glow.png` 作为面板顶部辉光。
- **兜底**：手机 / 竖屏 / `prefers-reduced-motion` 下隐藏视频，由
  `SpaceBackdrop.vue` 的 canvas 绘制静态绿色行星弧和程序化星场。
- **规则**：天空区域的动态只来自视频；canvas 只在初始化 / 窗口尺寸变化时重绘，
  不写额外的星空动画。

## GSAP 动效

`web/src/motion.js` 统一注册 `ScrollTrigger` 与 `ScrollToPlugin`。

| 动效 | 实现 |
|------|------|
| 导航下滑入场 | `gsap.timeline` + `y / autoAlpha` |
| 标题逐行擦入 | `.hero-line-inner` `yPercent: 112` + `expo.out` |
| lede / 按钮 / 状态条错峰 | timeline stagger |
| 控制台面板上升 | `.product-panel` `y: 96` + `power4.out` |
| 侧栏、顶栏、采集卡、统计格 | timeline stagger |
| 图表 / 热力图 / 下方卡片 | `ScrollTrigger.batch` + stagger |
| 数字滚动 | `CountUp.vue` 中 `gsap.to` 数字对象 |
| 采集进度条 | `gsap.to(bar, { width })` |
| 额度 / 关键指标进度条 | `scaleX` 从 0 到 1 |
| 热力图方块 | 年份切换时 365 格 stagger 出现 |
| 额度弹窗 / 账号身份弹窗 | `back.out` 弹入 + 退出缩放 |
| 实时告警 toast | 右侧滑入、滑出 |
| 页面内平滑定位 | `ScrollToPlugin` + 固定导航偏移 |

`prefers-reduced-motion: reduce` 下跳过 GSAP 时间线、隐藏行星视频并关闭背景动效。

## 响应式

- **> 1080px**：完整顶部菜单 + 控制台左侧栏。
- **≤ 1080px**：顶部菜单收进菜单按钮；侧栏变成横向 chips。
- **≤ 900px**：Hero 标题拆成三行，统计条两列，图表 / 卡片单列，视频换成 canvas 光弧。
- 小于 620px 时按钮纵向排列，隐藏桌面 CTA / 头像，仅保留菜单入口。

## 本次重设计落点

- 深空黑 + 电光绿 + 冷白，替代原来的浅色 / 深色双主题
- 首屏行星光弧与星场；桌面视频、手机 canvas 兜底
- 1204px 深色玻璃控制台，顶部绿色辉光线
- 顶部营销导航 + 控制台内部功能侧栏
- 统计条、时段面积图、年度热力图、额度与告警卡片重新排版
- Inter 可变字体本地内置，无外部字体请求
- 继续使用 WeUI + GSAP，不引入 Vuetify / Naive UI / Inspira UI / motion-v
