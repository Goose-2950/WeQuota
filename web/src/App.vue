<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, account as accountStore, auth } from './api'
import Icon from './components/Icon.vue'
import QuotaCards from './components/QuotaCards.vue'
import RankingBoard from './components/RankingBoard.vue'
import TimeSeriesPanel from './components/TimeSeriesPanel.vue'
import TypePie from './components/TypePie.vue'
import ReportPanel from './components/ReportPanel.vue'
import AlertPanel from './components/AlertPanel.vue'
import SettingsPanel from './components/SettingsPanel.vue'
import QuotaDialog from './components/QuotaDialog.vue'
import KeyMetricsPanel from './components/KeyMetricsPanel.vue'
import MessageHeatmap from './components/MessageHeatmap.vue'
import CollectionProgress from './components/CollectionProgress.vue'
import CountUp from './components/CountUp.vue'
import SpaceBackdrop from './components/SpaceBackdrop.vue'
import { gsap, ScrollTrigger, reduceMotion, scrollToTarget } from './motion'

const appRoot = ref(null)
const identityDialog = ref(null)
let introCtx = null
let refreshTimer = null
let refreshTriggerTimer = null
let spyRaf = 0

const summary = ref({ tokens: 0, messages: 0, peers: 0, alerts: 0, top_peer: null })
const ranking = ref([])
const usage = ref([])
const types = ref([])
const version = ref('')
const selectedPeer = ref('')
const days = ref(7)
const error = ref('')
const accounts = ref([])
const accountId = ref('')
const collector = ref(null)
const view = ref('dashboard')
const showIdentity = ref(false)
const avatarFailed = ref(false)
const merging = ref(false)
const mergeError = ref('')
const selectedAccounts = ref([])
const editing = ref(null)
const drawerOpen = ref(false)
const peerOptions = ref([])
const needToken = ref(false)
const tokenInput = ref('')
const tokenError = ref('')
const query = ref('')
const searchInput = ref(null)
const activeNav = ref('overview')
const syncing = ref(false)
const syncNote = ref('')
const syncStatus = ref(null)
const mobileNavOpen = ref(false)
const navScrolled = ref(false)
const peerListEl = ref(null)
const peerScrollTop = ref(0)
const PEER_ROW_HEIGHT = 46
const PEER_VIEWPORT = 330
let statusTimer = null

const topNav = [
  { id: 'overview', label: '概览' },
  { id: 'timeseries', label: '时段' },
  { id: 'frequency', label: '频率' },
  { id: 'quota', label: '额度' },
  { id: 'ranking', label: '联系人' }
]

const RANGES = [
  { key: 1, label: '今日' },
  { key: 7, label: '近 7 天' },
  { key: 30, label: '近 30 天' }
]

const primaryNav = [
  { id: 'overview', label: '概览', icon: 'grid' },
  { id: 'timeseries', label: '时段分析', icon: 'chart' },
  { id: 'frequency', label: '消息频率', icon: 'calendar' },
  { id: 'quota', label: '额度', icon: 'wallet' },
  { id: 'alerts', label: '提醒', icon: 'bell' },
  { id: 'ranking', label: '联系人', icon: 'users' },
  { id: 'report', label: '报表', icon: 'report' }
]

const secondaryNav = [
  { id: 'service', label: '采集状态', icon: 'shield' },
  { id: 'settings', label: '设置', icon: 'settings' },
  { id: 'account', label: '账号', icon: 'users' }
]

const rangeLabel = computed(() => RANGES.find((item) => item.key === days.value)?.label || '')
const activeLabel = computed(() => {
  if (view.value === 'settings') return '设置'
  if (activeNav.value === 'account') return '账号'
  return [...primaryNav, ...secondaryNav].find((item) => item.id === activeNav.value)?.label || '概览'
})
const glowSrc = `${import.meta.env.BASE_URL}media/panel-glow.png`

const currentAccount = computed(() => {
  const hit = accounts.value.find((item) => item.account_id === accountId.value)
  return hit || {
    account_id: accountId.value,
    display_name: '',
    wechat_id: accountId.value,
    avatar_url: '',
    stable_id: '',
    messages: 0
  }
})
const accountName = computed(() =>
  currentAccount.value.display_name || currentAccount.value.account_id || '未选择账号'
)
const accountWechatId = computed(() =>
  currentAccount.value.wechat_id || currentAccount.value.account_id || '未获取'
)
const accountInitial = computed(() =>
  (currentAccount.value.display_name || currentAccount.value.account_id || 'W').slice(0, 1).toUpperCase()
)
const accountAliases = computed(() => {
  const stable = currentAccount.value.stable_id
  if (!stable) return []
  return accounts.value.filter((item) => item.stable_id === stable)
})
const mergeTarget = computed(() => {
  const group = accountAliases.value
  if (!group.length) return null
  return [...group].sort((a, b) => {
    const byMessage = String(b.last_message_at || '').localeCompare(String(a.last_message_at || ''))
    if (byMessage) return byMessage
    const bySync = String(b.last_sync_at || '').localeCompare(String(a.last_sync_at || ''))
    if (bySync) return bySync
    const byUpdated = String(b.updated_at || '').localeCompare(String(a.updated_at || ''))
    if (byUpdated) return byUpdated
    return Number(b.messages || 0) - Number(a.messages || 0)
  })[0]
})

const selectedName = computed(() => {
  const hit = ranking.value.find((r) => r.peer_id === selectedPeer.value)
  if (hit) return hit.peer_name || hit.peer_id
  const peer = peerOptions.value.find((p) => p.peer_id === selectedPeer.value)
  return peer ? peer.peer_name || peer.peer_id : selectedPeer.value
})

const filteredRanking = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return ranking.value
  return ranking.value.filter((item) =>
    `${item.peer_name || ''} ${item.peer_id || ''}`.toLowerCase().includes(q)
  )
})

const filteredPeers = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return peerOptions.value
  return peerOptions.value.filter((item) =>
    `${item.peer_name || ''} ${item.peer_id || ''}`.toLowerCase().includes(q)
  )
})

const filteredUsage = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return usage.value
  return usage.value.filter((item) =>
    `${item.peer_name || ''} ${item.peer_id || ''}`.toLowerCase().includes(q)
  )
})

const peerWindowStart = computed(() =>
  Math.max(0, Math.floor(peerScrollTop.value / PEER_ROW_HEIGHT) - 3)
)
const peerWindowItems = computed(() => {
  const start = peerWindowStart.value
  const count = Math.ceil(PEER_VIEWPORT / PEER_ROW_HEIGHT) + 7
  return filteredPeers.value.slice(start, start + count).map((peer, index) => ({
    ...peer,
    _top: (start + index) * PEER_ROW_HEIGHT
  }))
})
const peerTotalHeight = computed(() => filteredPeers.value.length * PEER_ROW_HEIGHT)

const kpis = computed(() => [
  { label: 'Token 总量', number: Number(summary.value.tokens || 0), numeric: true, hint: rangeLabel.value, tone: 'accent' },
  { label: '消息数', number: Number(summary.value.messages || 0), numeric: true, hint: '当前统计区间', tone: 'accent' },
  { label: '活跃联系人', number: Number(summary.value.peers || 0), numeric: true, hint: '有消息往来的联系人', tone: 'accent' },
  {
    label: '消耗最高',
    value: summary.value.top_peer?.peer_name || summary.value.top_peer?.peer_id || '—',
    numeric: false,
    hint: '当前区间 TOP 1',
    compact: true,
    tone: 'accent'
  },
  {
    label: '提醒次数',
    number: Number(summary.value.alerts || 0),
    numeric: true,
    hint: summary.value.alerts ? '有额度需要关注' : '全部额度正常',
    tone: summary.value.alerts ? 'danger' : 'accent'
  }
])

const collectorTone = computed(() => {
  const state = syncStatus.value?.status || collector.value?.worker?.status
  return { running: 'ok', sleeping: 'warn', error: 'danger' }[state] || 'off'
})

const collectorLabel = computed(() => {
  const c = collector.value
  if (!c) return '采集器未连接'
  const mode = c.mode === 'demo' ? '示例数据' : 'wechat-cli'
  const state = syncStatus.value?.status || c.worker?.status
  const text = { running: '采集中', sleeping: '微信未登录，休眠', error: '采集异常', idle: '待启动' }[state] || '待启动'
  return `${mode} / ${text}`
})

const collectorNavText = computed(() => {
  const worker = syncStatus.value || collector.value?.worker
  const state = worker?.status
  if (state === 'sleeping') return '休眠'
  if (state === 'error') return '异常'
  if (worker?.progress?.stage === 'checking') return '检查中'
  if (state === 'running') return '采集中'
  return '待启动'
})

watch(accountId, () => { avatarFailed.value = false })

watch(view, async (value) => {
  if (value !== 'dashboard') {
    introCtx?.revert()
    window.scrollTo({ top: 0, behavior: 'auto' })
    return
  }
  await nextTick()
  animateDashboard()
  onScroll()
})

watch(showIdentity, async (open) => {
  if (open) {
    mergeError.value = ''
    selectedAccounts.value = []
    await nextTick()
    if (!reduceMotion() && identityDialog.value) {
      gsap.fromTo(
        identityDialog.value,
        { y: 18, scale: 0.94, autoAlpha: 0 },
        { y: 0, scale: 1, autoAlpha: 1, duration: 0.34, ease: 'back.out(1.5)' }
      )
    }
  }
})

function animateDashboard() {
  if (!appRoot.value) return
  introCtx?.revert()
  introCtx = gsap.context(() => {
    if (reduceMotion()) return
    const tl = gsap.timeline({ defaults: { ease: 'power3.out' } })
    tl.from('.site-nav', { y: -22, autoAlpha: 0, duration: 0.65 }, 0)
      .from('.hero-kicker', { y: 14, autoAlpha: 0, duration: 0.55 }, 0.12)
      .from('.hero-line-inner', {
        yPercent: 112,
        rotate: 1.2,
        duration: 1.08,
        stagger: 0.11,
        ease: 'expo.out'
      }, 0.24)
      .from('.hero-lede', { y: 18, autoAlpha: 0, duration: 0.7 }, 0.64)
      .from('.hero-actions > *', { y: 16, autoAlpha: 0, duration: 0.55, stagger: 0.08 }, 0.78)
      .from('.hero-meta > *', { y: 10, autoAlpha: 0, duration: 0.45, stagger: 0.045 }, 0.92)
      .from('.hero-hint', { autoAlpha: 0, duration: 0.5 }, 1.02)
      .from('.product-panel', { y: 96, autoAlpha: 0, duration: 1.15, ease: 'power4.out' }, 0.6)
      .from(
        '.panel-brand, .panel-search, .panel-nav-item, .side-promo, .panel-user, .sidebar-foot',
        { y: 12, autoAlpha: 0, duration: 0.4, stagger: 0.022, ease: 'power2.out' },
        1.0
      )
      .from('.product-topbar', { y: 10, autoAlpha: 0, duration: 0.5 }, 1.08)
      .from('.collect-card', { y: 16, autoAlpha: 0, duration: 0.5 }, 1.16)
      .from('.stat-cell', { y: 18, autoAlpha: 0, duration: 0.5, stagger: 0.055 }, 1.22)

    ScrollTrigger.batch('.feature-grid > *, #frequency, .dashboard-grid > div, .product-foot', {
      start: 'top 94%',
      once: true,
      onEnter: (batch) => gsap.fromTo(
        batch,
        { y: 24, autoAlpha: 0 },
        { y: 0, autoAlpha: 1, duration: 0.55, stagger: 0.07, ease: 'power2.out', overwrite: true }
      )
    })
  }, appRoot.value)
  ScrollTrigger.refresh()
}

function onScroll() {
  navScrolled.value = window.scrollY > 16
  if (spyRaf) return
  spyRaf = window.requestAnimationFrame(() => {
    spyRaf = 0
    updateActiveSection()
  })
}

function updateActiveSection() {
  if (view.value !== 'dashboard') return
  const probe = window.innerHeight * 0.3
  let current = 'overview'
  for (const id of ['timeseries', 'frequency', 'quota', 'ranking']) {
    const el = document.getElementById(id)
    if (el && el.getBoundingClientRect().top <= probe) current = id
  }
  if (current !== activeNav.value) activeNav.value = current
}

function focusSearchInput() {
  mobileNavOpen.value = false
  if (view.value !== 'dashboard') view.value = 'dashboard'
  nextTick(() => {
    const input = searchInput.value
    const rect = input?.getBoundingClientRect()
    if (!rect || rect.top < 76 || rect.bottom > window.innerHeight) {
      scrollToTarget(document.getElementById('console'), 76)
    }
    input?.focus({ preventScroll: true })
  })
}

function onKeydown(event) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    focusSearchInput()
  }
  if (event.key === 'Escape' && mobileNavOpen.value) mobileNavOpen.value = false
}

async function mergeAliases() {
  const stable = currentAccount.value.stable_id
  if (!stable || accountAliases.value.length < 2) return
  const latest = mergeTarget.value
  const ok = window.confirm(
    `将 ${accountAliases.value.length} 个同身份账号合并到最新账号「${latest?.display_name || latest?.account_id}」？\n\n` +
    '合并会迁移消息、额度、提醒和游标，并写入别名记录；合并前请确认这些账号确实是同一份聊天记录。'
  )
  if (!ok) return
  merging.value = true
  mergeError.value = ''
  try {
    const result = await api.mergeAccounts({
      stable_id: stable,
      target_account_id: latest?.account_id || null
    })
    accountId.value = result.target
    await loadAccounts()
    await loadAll()
    showIdentity.value = false
    syncNote.value = `已合并 ${result.merged.length} 个历史别名`
  } catch (e) {
    mergeError.value = String(e.message || e)
  } finally {
    merging.value = false
  }
}

async function mergeSelected() {
  if (selectedAccounts.value.length < 2) return
  const ok = window.confirm(
    `将选中的 ${selectedAccounts.value.length} 个账号合并到其中最新活跃的账号？\n\n` +
    '请确认它们确实是同一份微信聊天记录；合并会迁移消息、额度、提醒和游标。'
  )
  if (!ok) return
  merging.value = true
  mergeError.value = ''
  try {
    const result = await api.mergeAccounts({ account_ids: selectedAccounts.value })
    accountId.value = result.target
    selectedAccounts.value = []
    await loadAccounts()
    await loadAll()
    showIdentity.value = false
    syncNote.value = `已合并 ${result.merged.length} 个历史别名`
  } catch (e) {
    mergeError.value = String(e.message || e)
  } finally {
    merging.value = false
  }
}

function onPeerScroll(event) {
  peerScrollTop.value = event.target.scrollTop
}

watch(query, () => {
  peerScrollTop.value = 0
  if (peerListEl.value) peerListEl.value.scrollTop = 0
})

async function loadAll() {
  error.value = ''
  const handleError = (e) => {
    if (e && e.status === 401) {
      needToken.value = true
      tokenError.value = '访问令牌无效或已失效'
      return
    }
    if (!error.value) error.value = String(e?.message || e)
  }
  // 各模块独立更新：大通讯录慢返回时，概览数字不必等它。
  await Promise.all([
    api.summary(days.value)
      .then((s) => { summary.value = s })
      .catch(handleError),
    api.ranking(days.value, 10)
      .then((r) => { ranking.value = r.items || [] })
      .catch(handleError),
    api.usage()
      .then((u) => { usage.value = u.items || [] })
      .catch(handleError),
    api.byType(days.value, selectedPeer.value)
      .then((t) => { types.value = t.items || [] })
      .catch(handleError),
    api.collectorStatus()
      .then((c) => { if (c) collector.value = c })
      .catch(() => { /* 采集状态不影响其它模块 */ }),
    api.peers()
      .then((p) => { peerOptions.value = p.items || [] })
      .catch(() => { /* 联系人列表失败时保留上一次结果 */ })
  ])
}

async function loadAccounts() {
  try {
    const data = await api.accounts()
    accounts.value = data.items || []
    if (!accountId.value) {
      accountId.value = data.default || (accounts.value[0] && accounts.value[0].account_id) || ''
    }
    accountStore.set(accountId.value)
  } catch (e) {
    if (e && e.status === 401) needToken.value = true
  }
}

async function loadSyncStatus() {
  try {
    syncStatus.value = await api.syncStatus()
  } catch {
    /* 采集状态不影响大屏其它模块 */
  }
}

function submitToken() {
  const token = tokenInput.value.trim()
  if (!token) {
    tokenError.value = '请输入访问令牌'
    return
  }
  auth.set(token)
  needToken.value = false
  tokenError.value = ''
  error.value = ''
  loadAccounts()
  loadAll()
}

function switchAccount() {
  accountStore.set(accountId.value)
  selectedPeer.value = ''
  loadAll()
}

function selectPeer(row) {
  selectedPeer.value = selectedPeer.value === row.peer_id ? '' : row.peer_id
  loadAll()
}

function clearPeer() {
  selectedPeer.value = ''
  loadAll()
}

function openEdit(item) {
  editing.value = item
  drawerOpen.value = true
}

function openAdd() {
  editing.value = null
  drawerOpen.value = true
}

async function onQuotaSaved() {
  await loadAll()
}

function go(target) {
  mobileNavOpen.value = false
  if (target === 'account') {
    activeNav.value = 'account'
    showIdentity.value = true
    return
  }
  if (target === 'settings') {
    view.value = 'settings'
    activeNav.value = 'settings'
    return
  }
  if (view.value !== 'dashboard') view.value = 'dashboard'
  activeNav.value = target
  nextTick(() => {
    const el = document.getElementById(target === 'overview' ? 'console' : target)
    scrollToTarget(el, target === 'overview' ? 76 : 92)
  })
}

function closeSettings() {
  view.value = 'dashboard'
  activeNav.value = 'overview'
  window.scrollTo({ top: 0, behavior: 'auto' })
}

async function runSync() {
  if (syncing.value) return
  syncing.value = true
  syncNote.value = ''
  try {
    const result = await api.syncRun()
    if (result?.error) {
      syncNote.value = result.error
    } else {
      syncNote.value = `已同步，新增 ${result?.inserted ?? 0} 条`
    }
    await loadAccounts()
    await loadAll()
  } catch (e) {
    syncNote.value = String(e.message || e)
  } finally {
    syncing.value = false
    window.setTimeout(() => { syncNote.value = '' }, 5000)
  }
}

const drawerPeers = computed(() => {
  const has = new Set(usage.value.map((u) => u.peer_id))
  const rest = peerOptions.value.filter((p) => !has.has(p.peer_id))
  return rest.length ? rest : peerOptions.value
})

onMounted(async () => {
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('resize', onScroll)
  await nextTick()
  animateDashboard()
  onScroll()
  await loadAccounts()
  loadAll()
  loadSyncStatus()
  statusTimer = window.setInterval(loadSyncStatus, 3000)
  refreshTriggerTimer = window.setTimeout(() => ScrollTrigger.refresh(), 600)
  refreshTimer = window.setInterval(loadAll, 60_000)
  api.health()
    .then((data) => { version.value = data.version })
    .catch(() => { /* 版本号不影响大屏 */ })
})

onBeforeUnmount(() => {
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('resize', onScroll)
  if (refreshTimer) window.clearInterval(refreshTimer)
  if (statusTimer) window.clearInterval(statusTimer)
  if (refreshTriggerTimer) window.clearTimeout(refreshTriggerTimer)
  if (spyRaf) window.cancelAnimationFrame(spyRaf)
  introCtx?.revert()
})
</script>

<template>
  <div ref="appRoot" class="app-shell">
    <SpaceBackdrop />

    <header class="site-nav" :class="{ 'is-scrolled': navScrolled }">
      <div class="nav-inner">
        <button class="nav-brand" aria-label="回到概览" @click="go('overview')">
          <span class="brand-mark"><Icon name="bolt" :size="15" /></span>
          <span class="brand-word">WeQuota</span>
        </button>

        <nav class="nav-menu" aria-label="主导航">
          <button
            v-for="item in topNav"
            :key="item.id"
            :class="{ active: activeNav === item.id }"
            @click="go(item.id)"
          >
            {{ item.label }}
          </button>
        </nav>

        <div class="nav-actions">
          <button class="nav-icon-btn nav-search-btn" aria-label="搜索联系人" @click="focusSearchInput">
            <Icon name="search" :size="16" />
          </button>
          <button class="btn-primary nav-cta" :disabled="syncing" @click="runSync">
            <span v-if="syncing" class="weui-loading"></span>
            <Icon v-else name="refresh" :size="14" />
            <span>{{ syncing ? '同步中' : '同步数据' }}</span>
          </button>
          <button class="nav-icon-btn nav-menu-btn" aria-label="打开菜单" @click="mobileNavOpen = true">
            <Icon name="menu" :size="18" />
          </button>
          <button class="top-avatar" :aria-label="`账号 ${accountName}`" @click="showIdentity = true">
            {{ accountInitial }}
          </button>
        </div>
      </div>
    </header>

    <div v-if="mobileNavOpen" class="mobile-nav-mask" @click.self="mobileNavOpen = false">
      <div class="mobile-nav-panel" role="dialog" aria-modal="true" aria-label="主导航">
        <div class="mobile-nav-head">
          <span class="nav-brand">
            <span class="brand-mark"><Icon name="bolt" :size="15" /></span>
            <span class="brand-word">WeQuota</span>
          </span>
          <button class="nav-icon-btn" aria-label="关闭菜单" @click="mobileNavOpen = false">
            <Icon name="close" :size="17" />
          </button>
        </div>
        <div class="mobile-nav-links">
          <button v-for="item in primaryNav" :key="item.id" @click="go(item.id)">
            <span class="mobile-nav-icon"><Icon :name="item.icon" :size="17" /></span>
            <strong>{{ item.label }}</strong>
            <Icon name="chevron" :size="14" />
          </button>
          <button v-for="item in secondaryNav" :key="item.id" @click="go(item.id)">
            <span class="mobile-nav-icon"><Icon :name="item.icon" :size="17" /></span>
            <strong>{{ item.label }}</strong>
            <Icon name="chevron" :size="14" />
          </button>
        </div>
        <div class="mobile-nav-foot">
          <span><i class="live-dot" :class="collectorTone"></i>{{ collectorLabel }}</span>
          <span>数据不出本机</span>
        </div>
        <button class="btn-primary mobile-nav-cta" @click="go('overview')">
          <Icon name="arrow-down" :size="15" />
          进入控制台
        </button>
      </div>
    </div>

    <main v-if="view === 'dashboard'" class="site-main">
      <section class="hero">
        <div class="hero-inner">
          <span class="hero-kicker">
            <i class="kicker-dot"></i>
            LOCAL FIRST · WECHAT TOKEN INTELLIGENCE
          </span>
          <h1 class="hero-title">
            <span class="hero-line">
              <span class="hero-line-inner">
                <em>WeQuota</em><span class="hero-seg"> 让每一段对话</span>
              </span>
            </span>
            <span class="hero-line">
              <span class="hero-line-inner">都算得清<span class="hero-dot">.</span></span>
            </span>
          </h1>
          <p class="hero-lede">
            本地优先的微信 Token 用量大屏。无需上传，没有延迟——只读取解密副本，
            把每一段对话折算成可度量的 Token，实时呈现在这台电脑上。
          </p>
          <div class="hero-actions">
            <button class="btn-primary hero-btn" @click="go('overview')">
              进入控制台
              <Icon name="arrow-down" :size="16" />
            </button>
            <button class="btn-dark hero-btn" @click="go('timeseries')">
              查看趋势
              <Icon name="chart" :size="15" />
            </button>
          </div>
          <div class="hero-meta">
            <span class="hero-meta-item">
              <i class="live-dot" :class="collectorTone"></i>{{ collectorNavText }}
            </span>
            <span class="hero-meta-item">{{ Number(summary.messages || 0).toLocaleString() }} 条消息</span>
            <span class="hero-meta-item">{{ Number(summary.peers || 0).toLocaleString() }} 位联系人</span>
            <span class="hero-meta-item"><Icon name="lock" :size="12" /> 数据不出本机</span>
          </div>
        </div>
        <div class="hero-hint" aria-hidden="true">
          <span>SCROLL TO CONSOLE</span>
          <i></i>
        </div>
      </section>

      <section id="console" class="product-panel" aria-label="WeQuota 数据控制台">
        <div class="panel-glow" aria-hidden="true">
          <img :src="glowSrc" alt="" />
        </div>

        <div class="product-shell">
          <aside class="product-sidebar" aria-label="控制台侧栏">
            <div class="panel-brand">
              <span class="brand-mark small"><Icon name="bolt" :size="13" /></span>
              <span class="panel-brand-copy">
                <strong>WeQuota</strong>
                <small>LOCAL CONSOLE</small>
              </span>
              <span class="panel-brand-tools">
                <span class="panel-live" :title="collectorLabel">
                  <i class="live-dot" :class="collectorTone"></i>
                </span>
                <button class="panel-gear" aria-label="打开设置" @click="go('settings')">
                  <Icon name="settings" :size="13" />
                </button>
              </span>
            </div>

            <label class="panel-search">
              <Icon name="search" :size="14" />
              <input
                ref="searchInput"
                v-model="query"
                type="search"
                placeholder="搜索联系人…"
                aria-label="搜索联系人"
              />
              <kbd>⌘K</kbd>
            </label>

            <nav class="panel-nav" aria-label="控制台导航">
              <div class="panel-nav-label">工作台</div>
              <button
                v-for="item in primaryNav"
                :key="item.id"
                class="panel-nav-item"
                :class="{ active: activeNav === item.id }"
                @click="go(item.id)"
              >
                <Icon :name="item.icon" :size="16" />
                <span>{{ item.label }}</span>
                <span v-if="item.id === 'alerts' && summary.alerts" class="panel-nav-badge">
                  {{ summary.alerts }}
                </span>
              </button>

              <div class="panel-nav-label panel-nav-gap">管理</div>
              <button
                v-for="item in secondaryNav"
                :key="item.id"
                class="panel-nav-item"
                :class="{ active: activeNav === item.id }"
                @click="go(item.id)"
              >
                <Icon :name="item.icon" :size="16" />
                <span>{{ item.label }}</span>
                <span v-if="item.id === 'service'" class="panel-nav-status">
                  <i class="live-dot" :class="collectorTone"></i>{{ collectorNavText }}
                </span>
              </button>
            </nav>

            <div class="side-promo">
              <span class="promo-kicker">WEQUOTA PRO</span>
              <strong>全程本地</strong>
              <p>只读解密副本，不上传聊天。所有分析都留在这台电脑。</p>
              <button class="promo-btn" @click="go('settings')">
                打开设置
                <Icon name="arrow-up-right" :size="12" />
              </button>
            </div>

            <button id="account" class="panel-user" @click="showIdentity = true">
              <span class="panel-user-avatar">{{ accountInitial }}</span>
              <span class="panel-user-copy">
                <strong>{{ accountName }}</strong>
                <small>本地工作区</small>
              </span>
              <i class="live-dot" :class="collectorTone"></i>
            </button>

            <div class="sidebar-foot">
              <span>v{{ version || '0.1.0' }}</span>
              <span>LOCAL FIRST</span>
            </div>
          </aside>

          <div class="product-main">
            <div class="product-topbar">
              <div class="topbar-left">
                <span class="topbar-kicker">CONTROL ROOM</span>
                <Icon name="chevron" :size="11" />
                <strong>{{ activeLabel }}</strong>
                <span v-if="syncNote" class="sync-chip">{{ syncNote }}</span>
              </div>

              <div class="topbar-actions">
                <div class="range-switch" role="group" aria-label="统计区间">
                  <button
                    v-for="r in RANGES"
                    :key="r.key"
                    :class="{ active: days === r.key }"
                    @click="days = r.key; loadAll()"
                  >
                    {{ r.label }}
                  </button>
                </div>

                <select
                  v-if="accounts.length"
                  v-model="accountId"
                  class="account-select"
                  aria-label="切换微信号"
                  @change="switchAccount"
                >
                  <option v-for="a in accounts" :key="a.account_id" :value="a.account_id">
                    {{ a.display_name || a.account_id }}
                  </option>
                </select>

                <button class="panel-icon-btn" aria-label="搜索联系人" @click="focusSearchInput">
                  <Icon name="search" :size="14" />
                </button>

                <button class="panel-sync-btn" :disabled="syncing" @click="runSync">
                  <span v-if="syncing" class="weui-loading"></span>
                  <Icon v-else name="refresh" :size="13" />
                  <span>{{ syncing ? '同步中' : '同步' }}</span>
                </button>

                <button class="topbar-avatar" :aria-label="`账号 ${accountName}`" @click="showIdentity = true">
                  {{ accountInitial }}
                </button>
              </div>
            </div>

            <div class="product-content">
              <div v-if="error" class="weui-toptips weui-toptips_warn app-toptips">接口异常：{{ error }}</div>

              <CollectionProgress />

              <section id="overview" class="stat-strip" aria-label="关键统计">
                <div v-for="k in kpis" :key="k.label" class="stat-cell" :class="`tone-${k.tone}`">
                  <span class="stat-label">{{ k.label }}</span>
                  <CountUp v-if="k.numeric" :value="k.number" class="stat-value" />
                  <b v-else class="stat-value compact">{{ k.value }}</b>
                  <span class="stat-foot">
                    <i class="stat-dot"></i>
                    {{ k.hint }}
                  </span>
                </div>
              </section>

              <section class="feature-grid">
                <div id="timeseries" class="feature-main">
                  <TimeSeriesPanel :peer-id="selectedPeer" :peer-name="selectedName" />
                </div>
                <div id="metrics" class="feature-side">
                  <KeyMetricsPanel :summary="summary" :usage="usage" :collector="collector" />
                </div>
              </section>

              <section id="frequency" class="calendar-section">
                <MessageHeatmap :account-id="accountId" />
              </section>

              <section class="dashboard-grid">
                <div id="quota" class="span-7">
                  <QuotaCards :items="filteredUsage" @edit="openEdit" @add="openAdd" />
                </div>
                <div id="alerts" class="span-5">
                  <AlertPanel :account-id="accountId" />
                </div>

                <div id="ranking" class="span-7">
                  <RankingBoard :items="filteredRanking" @click="selectPeer" />
                </div>
                <div id="types" class="span-5">
                  <TypePie :items="types" />
                </div>

                <div id="report" class="span-7">
                  <ReportPanel :peer-id="selectedPeer" />
                </div>
                <div id="peers" class="span-5">
                  <div class="weui-panel peer-picker">
                    <div class="weui-panel__hd">
                      <div>
                        <strong>联系人筛选</strong>
                        <span class="panel-sub">全部联系人 · 虚拟滚动</span>
                      </div>
                      <span class="weui-badge weui-badge_plain">{{ filteredPeers.length.toLocaleString() }} 人</span>
                    </div>
                    <div class="weui-panel__bd">
                      <button
                        class="weui-btn weui-btn_mini"
                        :class="selectedPeer === '' ? 'weui-btn_primary' : 'weui-btn_default'"
                        @click="clearPeer"
                      >
                        全部联系人
                      </button>
                      <div v-if="!filteredPeers.length" class="empty">
                        {{ query ? '没有匹配的联系人' : '暂无联系人数据' }}
                      </div>
                      <div v-else ref="peerListEl" class="peer-list" @scroll="onPeerScroll">
                        <div class="peer-list-inner" :style="{ height: `${peerTotalHeight}px` }">
                          <button
                            v-for="p in peerWindowItems"
                            :key="p.peer_id"
                            class="peer-item"
                            :class="{ active: selectedPeer === p.peer_id }"
                            :style="{ top: `${p._top}px` }"
                            @click="selectPeer(p)"
                          >
                            <span class="peer-avatar">{{ (p.peer_name || p.peer_id).slice(0, 1).toUpperCase() }}</span>
                            <span class="peer-name">{{ p.peer_name || p.peer_id }}</span>
                            <span class="peer-count num">{{ p.messages }} 条</span>
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <footer class="product-foot">
                <span>WEQUOTA · LOCAL-FIRST WECHAT QUOTA</span>
                <span>不上传聊天 · 不接管微信</span>
                <span>v{{ version || '0.1.0' }}</span>
              </footer>
            </div>
          </div>
        </div>
      </section>
    </main>

    <main v-else class="settings-stage">
      <div class="settings-aura" aria-hidden="true"></div>
      <SettingsPanel
        page
        :open="view === 'settings'"
        @close="closeSettings"
        @saved="loadAll"
      />
    </main>

    <QuotaDialog
      :open="drawerOpen"
      :item="editing"
      :peers="drawerPeers"
      @close="drawerOpen = false"
      @saved="onQuotaSaved"
    />

    <div v-if="showIdentity" class="app-dialog-mask" @click.self="showIdentity = false">
      <div ref="identityDialog" class="weui-dialog identity-dialog">
        <div class="weui-dialog__hd">
          <strong class="weui-dialog__title">账号身份</strong>
        </div>
        <div class="weui-dialog__bd">
          <div class="identity-head">
            <span class="account-avatar large">
              <img
                v-if="currentAccount.avatar_url && !avatarFailed"
                :src="currentAccount.avatar_url"
                :alt="accountName"
                @error="avatarFailed = true"
              />
              <span v-else>{{ accountInitial }}</span>
            </span>
            <div>
              <h3>{{ accountName }}</h3>
              <p>微信号 {{ accountWechatId }}</p>
              <p>账号 ID {{ currentAccount.account_id }}</p>
            </div>
          </div>

          <div class="weui-cells identity-cells">
            <div class="weui-cell">
              <div class="weui-cell__bd">稳定身份</div>
              <div class="weui-cell__ft identity-code">{{ currentAccount.stable_id || '尚未检测到' }}</div>
            </div>
          </div>

          <p class="identity-note">
            微信号可以修改，但本机微信数据目录中的 wxid 通常是稳定的。WeQuota 优先用这个稳定身份识别同一份聊天记录；
            检测到同身份别名后，可在此确认合并。合并只会在你点击按钮后执行。
          </p>

          <div v-if="accountAliases.length > 1" class="identity-aliases">
            <p>检测到 {{ accountAliases.length }} 个同身份账号，合并目标：</p>
            <strong>{{ mergeTarget?.display_name || mergeTarget?.account_id }}</strong>
            <div class="identity-alias-list">
              <span v-for="a in accountAliases" :key="a.account_id" class="weui-badge weui-badge_plain">
                {{ a.account_id }}{{ a.account_id === mergeTarget?.account_id ? '（最新）' : '' }}
              </span>
            </div>
          </div>

          <div v-if="accounts.length > 1" class="identity-manual weui-cells weui-cells_checkbox">
            <div class="identity-manual-head">
              <strong>手动选择同一账号的别名</strong>
              <small>选择两个或更多，合并到其中最新活跃的账号</small>
            </div>
            <label v-for="a in accounts" :key="a.account_id" class="weui-cell weui-check__label identity-check">
              <span class="weui-cell__hd">
                <input v-model="selectedAccounts" class="weui-check" type="checkbox" :value="a.account_id" />
                <i class="weui-icon-checked"></i>
              </span>
              <span class="weui-cell__bd">
                <strong>{{ a.display_name || a.account_id }}</strong>
                <small>{{ a.account_id }}</small>
              </span>
              <span class="weui-cell__ft">{{ a.messages }} 条</span>
            </label>
            <button
              class="weui-btn weui-btn_primary weui-btn_block identity-merge-btn"
              :disabled="selectedAccounts.length < 2 || merging"
              @click="mergeSelected"
            >
              {{ merging ? '合并中…' : '合并选中账号' }}
            </button>
          </div>

          <p v-if="mergeError" class="identity-error">{{ mergeError }}</p>

          <div class="identity-actions">
            <button class="weui-btn weui-btn_default" @click="showIdentity = false">关闭</button>
            <button
              v-if="accountAliases.length > 1"
              class="weui-btn weui-btn_primary"
              :disabled="merging"
              @click="mergeAliases"
            >
              {{ merging ? '合并中…' : '合并到最新账号' }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <div v-if="needToken" class="app-dialog-mask">
      <div class="weui-dialog auth-dialog">
        <div class="weui-dialog__hd">
          <strong class="weui-dialog__title">需要访问令牌</strong>
        </div>
        <div class="weui-dialog__bd">
          <p class="auth-copy">服务端已启用鉴权。请输入 <code>config.json</code> → <code>app.auth_token</code> 配置的令牌。</p>
          <div class="weui-cells">
            <div class="weui-cell">
              <div class="weui-cell__bd">
                <input
                  v-model="tokenInput"
                  type="password"
                  class="weui-input"
                  placeholder="访问令牌"
                  autocomplete="current-password"
                  @keyup.enter="submitToken"
                />
              </div>
            </div>
          </div>
          <p v-if="tokenError" class="auth-err">{{ tokenError }}</p>
          <button class="weui-btn weui-btn_primary weui-btn_block auth-submit" @click="submitToken">确定</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.app-shell {
  position: relative;
  min-height: 100vh;
  isolation: isolate;
}

.site-main {
  position: relative;
  z-index: 2;
}

/* ---------- top nav ---------- */
.site-nav {
  position: fixed;
  inset: 0 0 auto;
  z-index: 50;
  border-bottom: 1px solid transparent;
  transition: background-color 0.28s ease, border-color 0.28s ease, backdrop-filter 0.28s ease;
}
.site-nav::before {
  position: absolute;
  inset: 0;
  content: '';
  pointer-events: none;
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.66), rgba(0, 0, 0, 0));
}
.site-nav.is-scrolled {
  border-bottom-color: rgba(255, 255, 255, 0.06);
  background: rgba(0, 0, 0, 0.66);
  backdrop-filter: blur(18px) saturate(1.15);
}
.site-nav.is-scrolled::before { opacity: 0; }

.nav-inner {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  width: min(1400px, 100%);
  height: 76px;
  margin: 0 auto;
  padding: 0 30px;
}

.nav-brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text);
  text-align: left;
}
.brand-mark {
  display: grid;
  place-items: center;
  width: 31px;
  height: 31px;
  flex: 0 0 31px;
  border: 1px solid rgba(180, 255, 211, 0.36);
  border-radius: 10px;
  background: linear-gradient(145deg, #5cffa5 0%, #13d96d 46%, #04a14e 100%);
  color: #03160b;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.4),
    0 0 24px rgba(40, 232, 125, 0.28);
}
.brand-mark.small {
  width: 28px;
  height: 28px;
  flex-basis: 28px;
  border-radius: 9px;
}
.brand-word {
  font-size: 16.5px;
  font-weight: 700;
  letter-spacing: -0.04em;
}

.nav-menu {
  position: absolute;
  top: 50%;
  left: 50%;
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 4px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.032);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
  transform: translate(-50%, -50%);
  backdrop-filter: blur(16px);
}
.nav-menu button {
  height: 30px;
  padding: 0 14px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 500;
  white-space: nowrap;
  transition: color 0.18s ease, background-color 0.18s ease, border-color 0.18s ease;
}
.nav-menu button:hover { color: var(--text); }
.nav-menu button.active {
  border-color: rgba(255, 255, 255, 0.09);
  background: rgba(255, 255, 255, 0.075);
  color: var(--text);
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.18);
}

.nav-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}
.nav-icon-btn {
  display: inline-grid;
  place-items: center;
  width: 36px;
  height: 36px;
  padding: 0;
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.035);
  color: var(--muted);
  transition: color 0.18s ease, border-color 0.18s ease, background-color 0.18s ease, box-shadow 0.18s ease;
}
.nav-icon-btn:hover {
  border-color: rgba(126, 255, 180, 0.34);
  background: rgba(40, 232, 125, 0.08);
  color: var(--text);
  box-shadow: 0 0 18px rgba(40, 232, 125, 0.14);
}
.nav-menu-btn { display: none; }

.top-avatar,
.topbar-avatar {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  padding: 0;
  border: 1px solid rgba(180, 255, 211, 0.3);
  border-radius: 50%;
  background: linear-gradient(145deg, #4aff9b, #0bc564 60%, #058b43);
  color: #03170b;
  font-size: 11px;
  font-weight: 750;
  box-shadow: 0 0 18px rgba(40, 232, 125, 0.16);
}
.top-avatar:hover,
.topbar-avatar:hover { filter: brightness(1.08); box-shadow: 0 0 24px rgba(40, 232, 125, 0.28); }

.btn-primary,
.btn-dark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  height: 38px;
  padding: 0 18px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 650;
  letter-spacing: -0.005em;
  white-space: nowrap;
  transition: transform 0.18s ease, filter 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease, background-color 0.18s ease;
}
.btn-primary {
  border: 1px solid rgba(190, 255, 219, 0.3);
  background: linear-gradient(180deg, #47f695 0%, #16d76c 54%, #06b65c 100%);
  color: #03170b;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.4),
    0 8px 26px rgba(12, 220, 106, 0.2);
}
.btn-primary:hover {
  filter: brightness(1.07);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.45),
    0 0 26px rgba(40, 232, 125, 0.38),
    0 12px 34px rgba(12, 220, 106, 0.22);
  transform: translateY(-1px);
}
.btn-primary:active { transform: translateY(0); filter: brightness(0.98); }
.btn-primary[disabled] { opacity: 0.6; transform: none; }
.btn-dark {
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(255, 255, 255, 0.045);
  color: var(--text);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.05);
}
.btn-dark:hover {
  border-color: rgba(126, 255, 180, 0.34);
  background: rgba(40, 232, 125, 0.075);
  box-shadow: 0 0 24px rgba(40, 232, 125, 0.14);
  transform: translateY(-1px);
}

/* ---------- hero ---------- */
.hero {
  position: relative;
  z-index: 2;
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 100%;
  min-height: clamp(560px, 68vh, 690px);
  padding: clamp(148px, 17vh, 195px) 24px 38px;
}
.hero-inner {
  position: relative;
  z-index: 1;
  width: min(1120px, 100%);
  text-align: center;
}
.hero-kicker {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 27px;
  padding: 0 13px;
  border: 1px solid rgba(126, 255, 180, 0.3);
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.48);
  color: #c8ffdf;
  font-size: 9.5px;
  font-weight: 550;
  letter-spacing: 0.16em;
  box-shadow:
    0 8px 26px rgba(0, 0, 0, 0.34),
    inset 0 0 24px rgba(40, 232, 125, 0.055);
  backdrop-filter: blur(10px);
}
.kicker-dot {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 10px rgba(40, 232, 125, 0.9);
}
.hero-title {
  margin: 20px 0 0;
  color: #fff;
  font-family: var(--font-display);
  font-size: clamp(44px, 5.9vw, 86px);
  font-weight: 800;
  line-height: 0.98;
  letter-spacing: -0.058em;
}
.hero-line {
  display: block;
  overflow: hidden;
  padding-bottom: 0.06em;
  margin-bottom: -0.01em;
}
.hero-line-inner {
  display: block;
  transform-origin: 0 100%;
  will-change: transform;
}
.hero-title em {
  font-style: normal;
  color: transparent;
  background: linear-gradient(180deg, #f6fff9 0%, #b4ffd0 36%, #39ed86 68%, #04a653 100%);
  background-clip: text;
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  filter: drop-shadow(0 0 26px rgba(40, 232, 125, 0.16));
}
.hero-dot {
  color: var(--accent);
  text-shadow: 0 0 26px rgba(40, 232, 125, 0.65);
}
.hero-lede {
  max-width: 730px;
  margin: 22px auto 0;
  color: #a7b5ac;
  font-size: clamp(13px, 1.05vw, 15.5px);
  line-height: 1.8;
  letter-spacing: 0.006em;
  text-wrap: pretty;
}
.hero-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  margin-top: 30px;
}
.hero-btn {
  height: 46px;
  padding: 0 22px;
  font-size: 13px;
}
.hero-meta {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 21px;
  flex-wrap: wrap;
  margin-top: 26px;
  color: #9aa9a0;
  font-size: 10.5px;
  letter-spacing: 0.02em;
}
.hero-meta-item {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}
.hero-hint {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  margin-top: auto;
  padding-top: 28px;
  color: #5d6c62;
  font-size: 8px;
  letter-spacing: 0.2em;
}
.hero-hint i {
  width: 1px;
  height: 32px;
  background: linear-gradient(180deg, rgba(40, 232, 125, 0.55), transparent);
}

.live-dot {
  width: 5px;
  height: 5px;
  flex: 0 0 5px;
  border-radius: 50%;
  background: #65736a;
}
.live-dot.ok { background: var(--accent); box-shadow: 0 0 10px rgba(40, 232, 125, 0.7); }
.live-dot.warn { background: var(--warn); box-shadow: 0 0 10px rgba(245, 185, 76, 0.5); }
.live-dot.danger { background: var(--danger); box-shadow: 0 0 10px rgba(255, 90, 79, 0.5); }
.live-dot.off { background: #637168; }

/* ---------- product panel ---------- */
.product-panel {
  position: relative;
  z-index: 3;
  width: min(1204px, calc(100vw - 56px));
  margin: 0 auto;
  border: 1px solid rgba(255, 255, 255, 0.105);
  border-bottom: 0;
  border-radius: 14px 14px 0 0;
  background:
    radial-gradient(ellipse 70% 26% at 50% 0%, rgba(40, 232, 125, 0.05), transparent 70%),
    linear-gradient(180deg, rgba(12, 22, 16, 0.86) 0%, rgba(4, 9, 6, 0.93) 22%, rgba(3, 7, 5, 0.96) 100%);
  box-shadow:
    0 0 0 1px rgba(40, 232, 125, 0.035),
    0 36px 90px rgba(0, 0, 0, 0.56),
    0 0 140px rgba(20, 220, 107, 0.055);
  backdrop-filter: blur(24px) saturate(1.15);
}
.product-panel::before {
  position: absolute;
  z-index: 2;
  top: -1.5px;
  right: 6%;
  left: 6%;
  height: 2px;
  border-radius: 999px;
  content: '';
  pointer-events: none;
  background: linear-gradient(90deg, transparent, rgba(57, 245, 136, 0.54) 16%, #effff5 50%, rgba(57, 245, 136, 0.54) 84%, transparent);
  box-shadow:
    0 0 10px rgba(40, 232, 125, 1),
    0 0 32px rgba(40, 232, 125, 0.68),
    0 0 80px rgba(40, 232, 125, 0.3);
}
.product-panel::after {
  position: absolute;
  z-index: 0;
  top: -96px;
  left: 50%;
  width: 72%;
  height: 150px;
  content: '';
  pointer-events: none;
  background: radial-gradient(ellipse at center, rgba(40, 232, 125, 0.2), rgba(40, 232, 125, 0.05) 45%, transparent 74%);
  filter: blur(18px);
  transform: translateX(-50%);
}
.panel-glow {
  position: absolute;
  z-index: 0;
  top: -58px;
  left: 50%;
  width: 92%;
  height: 112px;
  overflow: hidden;
  transform: translateX(-50%);
  opacity: 1;
  filter: hue-rotate(210deg) saturate(1.85) brightness(1.3);
  mix-blend-mode: screen;
  pointer-events: none;
}
.panel-glow img {
  width: 100%;
  height: 100%;
  object-fit: fill;
}
.product-shell {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: 214px minmax(0, 1fr);
  min-height: 800px;
  border-radius: inherit;
}

/* ---------- sidebar ---------- */
.product-sidebar {
  position: sticky;
  top: 92px;
  display: flex;
  flex-direction: column;
  align-self: start;
  max-height: calc(100vh - 108px);
  overflow-y: auto;
  padding: 18px 12px 14px;
  border-right: 1px solid rgba(255, 255, 255, 0.07);
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.018), transparent 34%);
  scrollbar-width: none;
}
.product-sidebar::-webkit-scrollbar { display: none; }

.panel-brand {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 4px 6px 16px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.panel-brand-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.1;
}
.panel-brand-copy strong { color: var(--text); font-size: 14.5px; font-weight: 700; letter-spacing: -0.035em; }
.panel-brand-copy small { margin-top: 4px; color: #69786e; font-size: 7.5px; letter-spacing: 0.16em; }
.panel-brand-tools { display: inline-flex; align-items: center; gap: 6px; margin-left: auto; }
.panel-live { display: inline-flex; }
.panel-gear {
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.03);
  color: #7d8c82;
  transition: color 0.16s ease, border-color 0.16s ease, background-color 0.16s ease;
}
.panel-gear:hover {
  border-color: rgba(126, 255, 180, 0.28);
  background: rgba(40, 232, 125, 0.08);
  color: var(--accent);
}

.panel-search {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 34px;
  margin: 14px 4px 2px;
  padding: 0 9px;
  border: 1px solid rgba(255, 255, 255, 0.075);
  border-radius: 9px;
  background: rgba(255, 255, 255, 0.028);
  color: #6f7e74;
  transition: border-color 0.18s ease, background-color 0.18s ease;
}
.panel-search:focus-within {
  border-color: rgba(126, 255, 180, 0.28);
  background: rgba(40, 232, 125, 0.045);
}
.panel-search input {
  min-width: 0;
  flex: 1;
  border: 0;
  outline: 0;
  background: transparent;
  color: var(--text);
  font-size: 11px;
}
.panel-search input::placeholder { color: #66746b; }
.panel-search kbd {
  padding: 2px 4px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 4px;
  color: #66746b;
  font-family: var(--font-sans);
  font-size: 7.5px;
  white-space: nowrap;
}

.panel-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-top: 6px;
}
.panel-nav-label {
  padding: 14px 9px 6px;
  color: #5e6c63;
  font-size: 7.5px;
  font-weight: 600;
  letter-spacing: 0.18em;
  text-transform: uppercase;
}
.panel-nav-gap { margin-top: 8px; }
.panel-nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  height: 34px;
  padding: 0 9px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: #93a299;
  font-size: 12px;
  text-align: left;
  white-space: nowrap;
  transition: color 0.16s ease, background-color 0.16s ease, border-color 0.16s ease;
}
.panel-nav-item svg { flex: 0 0 auto; color: #718177; transition: color 0.16s ease; }
.panel-nav-item:hover {
  background: rgba(255, 255, 255, 0.035);
  color: var(--text);
}
.panel-nav-item.active {
  border-color: rgba(126, 255, 180, 0.16);
  background: linear-gradient(90deg, rgba(40, 232, 125, 0.14), rgba(40, 232, 125, 0.025));
  color: #f2fff7;
  box-shadow: inset 0 0 24px rgba(40, 232, 125, 0.055);
}
.panel-nav-item.active svg { color: var(--accent); }
.panel-nav-item.active::before {
  position: absolute;
  top: 50%;
  left: -1px;
  width: 2px;
  height: 14px;
  border-radius: 2px;
  content: '';
  background: var(--accent);
  box-shadow: 0 0 10px rgba(40, 232, 125, 0.8);
  transform: translateY(-50%);
}
.panel-nav-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 17px;
  height: 17px;
  margin-left: auto;
  padding: 0 5px;
  border-radius: 999px;
  background: rgba(255, 90, 79, 0.18);
  color: #ffb3ad;
  font-size: 8.5px;
  font-weight: 650;
}
.panel-nav-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: auto;
  color: #6d7c72;
  font-size: 8.5px;
}
.panel-nav-status .live-dot { width: 4px; height: 4px; flex-basis: 4px; }

.side-promo {
  position: relative;
  margin: 20px 4px 0;
  padding: 13px 13px 12px;
  overflow: hidden;
  border: 1px solid rgba(126, 255, 180, 0.14);
  border-radius: 12px;
  background:
    radial-gradient(circle at 16% 0%, rgba(40, 232, 125, 0.16), transparent 58%),
    rgba(255, 255, 255, 0.025);
}
.side-promo::after {
  position: absolute;
  right: -24px;
  bottom: -42px;
  width: 94px;
  height: 94px;
  border-radius: 50%;
  content: '';
  background: radial-gradient(circle, rgba(40, 232, 125, 0.15), transparent 68%);
  pointer-events: none;
}
.promo-kicker {
  display: block;
  color: #7dffb3;
  font-size: 7.5px;
  font-weight: 650;
  letter-spacing: 0.16em;
}
.side-promo strong { display: block; margin-top: 7px; color: var(--text); font-size: 14px; font-weight: 700; letter-spacing: -0.025em; }
.side-promo p { margin: 6px 0 10px; color: #8b9b91; font-size: 9.5px; line-height: 1.6; }
.promo-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 27px;
  padding: 0 9px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 7px;
  background: rgba(255, 255, 255, 0.055);
  color: var(--text);
  font-size: 9px;
  font-weight: 600;
  transition: border-color 0.16s ease, background-color 0.16s ease, box-shadow 0.16s ease;
}
.promo-btn:hover {
  border-color: rgba(126, 255, 180, 0.3);
  background: rgba(40, 232, 125, 0.1);
  box-shadow: 0 0 16px rgba(40, 232, 125, 0.12);
}

.panel-user {
  display: flex;
  align-items: center;
  gap: 9px;
  width: calc(100% - 8px);
  margin: 14px 4px 0;
  padding: 9px 8px;
  border: 1px solid rgba(255, 255, 255, 0.07);
  border-radius: 9px;
  background: rgba(255, 255, 255, 0.022);
  color: var(--text);
  text-align: left;
  transition: border-color 0.16s ease, background-color 0.16s ease;
}
.panel-user:hover { border-color: rgba(126, 255, 180, 0.24); background: rgba(40, 232, 125, 0.045); }
.panel-user-avatar {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  border-radius: 8px;
  background: linear-gradient(145deg, #4aff9b, #0bc564 60%, #058b43);
  color: #03170b;
  font-size: 10px;
  font-weight: 750;
}
.panel-user-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.2;
}
.panel-user-copy strong {
  overflow: hidden;
  color: var(--text);
  font-size: 10px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.panel-user-copy small { margin-top: 2px; color: #6f7e74; font-size: 8px; }
.panel-user > .live-dot { margin-left: auto; }

.sidebar-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 11px 7px 0;
  color: #5f6d64;
  font-size: 7.5px;
  letter-spacing: 0.08em;
}

/* ---------- product main / topbar ---------- */
.product-main {
  display: flex;
  min-width: 0;
  flex-direction: column;
}
.product-topbar {
  position: sticky;
  top: 76px;
  z-index: 12;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  min-height: 62px;
  padding: 10px 22px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.07);
  border-radius: 0 14px 0 0;
  background: rgba(5, 11, 7, 0.72);
  backdrop-filter: blur(20px) saturate(1.15);
}
.topbar-left {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  color: #6d7c72;
  font-size: 8.5px;
  letter-spacing: 0.12em;
  white-space: nowrap;
}
.topbar-left strong {
  overflow: hidden;
  color: var(--text);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.01em;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.topbar-kicker { color: #5f6d64; }
.sync-chip {
  margin-left: 6px;
  padding: 4px 8px;
  border: 1px solid rgba(126, 255, 180, 0.18);
  border-radius: 999px;
  background: rgba(40, 232, 125, 0.07);
  color: #a9ffcb;
  font-size: 9px;
  letter-spacing: 0;
  white-space: nowrap;
}
.topbar-actions {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-left: auto;
  min-width: 0;
}
.range-switch {
  display: flex;
  align-items: center;
  gap: 1px;
  padding: 3px;
  border: 1px solid rgba(255, 255, 255, 0.075);
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.22);
}
.range-switch button {
  height: 25px;
  padding: 0 9px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  color: #77867d;
  font-size: 9.5px;
  white-space: nowrap;
  transition: color 0.16s ease, background-color 0.16s ease, border-color 0.16s ease;
}
.range-switch button:hover { color: var(--text); }
.range-switch button.active {
  border-color: rgba(126, 255, 180, 0.16);
  background: rgba(40, 232, 125, 0.12);
  color: #c8ffde;
  font-weight: 600;
}
.account-select {
  max-width: 128px;
  height: 30px;
  padding: 0 8px;
  border: 1px solid rgba(255, 255, 255, 0.075);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.03);
  color: var(--text);
  font-size: 9.5px;
  outline: 0;
}
.panel-icon-btn {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  padding: 0;
  border: 1px solid rgba(255, 255, 255, 0.075);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.03);
  color: #839289;
  transition: color 0.16s ease, border-color 0.16s ease, background-color 0.16s ease;
}
.panel-icon-btn:hover { border-color: rgba(126, 255, 180, 0.26); background: rgba(40, 232, 125, 0.07); color: var(--text); }
.panel-sync-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 12px;
  border: 1px solid rgba(190, 255, 219, 0.24);
  border-radius: 999px;
  background: linear-gradient(180deg, #3bf08b, #0ec766);
  color: #03170b;
  font-size: 10px;
  font-weight: 650;
  white-space: nowrap;
  box-shadow: 0 0 16px rgba(40, 232, 125, 0.16);
  transition: filter 0.16s ease, box-shadow 0.16s ease;
}
.panel-sync-btn:hover { filter: brightness(1.08); box-shadow: 0 0 24px rgba(40, 232, 125, 0.3); }
.panel-sync-btn .weui-loading { width: 12px; height: 12px; margin: 0; }
.topbar-avatar { width: 30px; height: 30px; flex-basis: 30px; font-size: 10px; }

/* ---------- content ---------- */
.product-content {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 22px;
}
.product-content :deep(.collect-card) { margin-bottom: 0; }
.app-toptips {
  display: block;
  position: static;
  width: 100%;
  margin-bottom: 0;
  border-radius: 10px;
  text-align: left;
}

.stat-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.075);
  border-radius: 12px;
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.032), rgba(255, 255, 255, 0.008)),
    rgba(4, 10, 6, 0.48);
}
.stat-cell {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 16px 17px 14px;
  border-right: 1px solid rgba(255, 255, 255, 0.06);
  transition: background-color 0.18s ease;
}
.stat-cell:last-child { border-right: 0; }
.stat-cell:hover { background: rgba(40, 232, 125, 0.035); }
.stat-cell::after {
  position: absolute;
  right: 17px;
  bottom: 0;
  left: 17px;
  height: 1px;
  content: '';
  opacity: 0;
  background: linear-gradient(90deg, transparent, rgba(40, 232, 125, 0.6), transparent);
  transition: opacity 0.18s ease;
}
.stat-cell:hover::after { opacity: 1; }
.stat-label {
  overflow: hidden;
  color: #8d9c93;
  font-size: 9.5px;
  letter-spacing: 0.02em;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.stat-value {
  display: block;
  margin: 5px 0 4px;
  overflow: hidden;
  color: #f8fffa;
  font-size: clamp(23px, 2.3vw, 29px);
  font-weight: 700;
  line-height: 1.08;
  letter-spacing: -0.045em;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.stat-value.compact { font-size: 17px; letter-spacing: -0.03em; }
.stat-cell:first-child .stat-value { color: #c9ffdf; text-shadow: 0 0 24px rgba(40, 232, 125, 0.13); }
.stat-foot {
  display: flex;
  align-items: center;
  gap: 5px;
  overflow: hidden;
  color: #66756c;
  font-size: 8.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.stat-dot {
  width: 4px;
  height: 4px;
  flex: 0 0 4px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 8px rgba(40, 232, 125, 0.55);
}
.stat-cell.tone-danger .stat-dot { background: var(--danger); box-shadow: 0 0 8px rgba(255, 90, 79, 0.55); }
.stat-cell.tone-danger .stat-value { color: #ffd0cc; }

.feature-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.58fr) minmax(280px, 0.82fr);
  gap: 18px;
  align-items: stretch;
}
.feature-main,
.feature-side,
.calendar-section { min-width: 0; }
.feature-grid > div > :deep(.weui-panel) { height: 100%; }

.dashboard-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 18px;
  align-items: stretch;
}
.dashboard-grid > div { min-width: 0; }
.dashboard-grid > div > :deep(.weui-panel) { height: 100%; }
.span-5 { grid-column: span 5; }
.span-7 { grid-column: span 7; }

.peer-picker { margin: 0; }
.peer-list {
  position: relative;
  height: 330px;
  margin-top: 10px;
  overflow-y: auto;
  border: 1px solid rgba(255, 255, 255, 0.07);
  border-radius: 10px;
  background: rgba(0, 0, 0, 0.2);
}
.peer-list-inner { position: relative; }
.peer-item {
  position: absolute;
  left: 0;
  right: 0;
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  height: 46px;
  padding: 0 10px;
  border: 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.055);
  background: transparent;
  color: var(--text);
  text-align: left;
}
.peer-item:hover { background: rgba(255, 255, 255, 0.035); }
.peer-item.active { background: rgba(40, 232, 125, 0.11); color: #d6ffe7; }
.peer-avatar {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  border-radius: 7px;
  background: rgba(255, 255, 255, 0.055);
  color: #8d9c93;
  font-size: 9px;
  font-weight: 700;
}
.peer-item.active .peer-avatar { background: linear-gradient(145deg, #4aff9b, #0bc564); color: #03170b; }
.peer-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.peer-count { color: #65736a; font-size: 9px; white-space: nowrap; }

.product-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 4px 2px 8px;
  border-top: 1px solid rgba(255, 255, 255, 0.055);
  color: #59675e;
  font-size: 7.5px;
  letter-spacing: 0.12em;
}

/* ---------- settings ---------- */
.settings-stage {
  position: relative;
  z-index: 2;
  width: min(1180px, calc(100vw - 48px));
  margin: 0 auto;
  padding: 112px 0 48px;
}
.settings-stage::before {
  position: absolute;
  top: 84px;
  left: 8%;
  right: 8%;
  height: 1px;
  content: '';
  background: linear-gradient(90deg, transparent, rgba(40, 232, 125, 0.45), transparent);
  box-shadow: 0 0 26px rgba(40, 232, 125, 0.25);
}
.settings-aura {
  position: absolute;
  z-index: -1;
  top: 40px;
  left: 50%;
  width: 70%;
  height: 160px;
  background: radial-gradient(ellipse, rgba(40, 232, 125, 0.1), transparent 70%);
  transform: translateX(-50%);
  pointer-events: none;
}

/* ---------- mobile nav ---------- */
.mobile-nav-mask {
  position: fixed;
  inset: 0;
  z-index: 70;
  padding: 12px;
  overscroll-behavior: contain;
  background: rgba(0, 0, 0, 0.72);
  backdrop-filter: blur(14px);
  animation: mask-in 0.24s ease both;
}
.mobile-nav-panel {
  width: min(430px, 100%);
  max-height: calc(100vh - 24px);
  margin-left: auto;
  overflow-y: auto;
  padding: 16px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 16px;
  background:
    radial-gradient(circle at 10% 0%, rgba(40, 232, 125, 0.09), transparent 42%),
    #061008;
  box-shadow: 0 30px 80px rgba(0, 0, 0, 0.7);
  animation: nav-in 0.28s cubic-bezier(0.22, 1, 0.36, 1) both;
}
.mobile-nav-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.07);
}
.mobile-nav-links {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 12px 0;
}
.mobile-nav-links button {
  display: flex;
  align-items: center;
  gap: 11px;
  width: 100%;
  min-height: 43px;
  padding: 0 10px;
  border: 1px solid transparent;
  border-radius: 9px;
  background: transparent;
  color: #b6c4bb;
  text-align: left;
}
.mobile-nav-links button:hover,
.mobile-nav-links button:active {
  border-color: rgba(126, 255, 180, 0.14);
  background: rgba(40, 232, 125, 0.07);
  color: var(--text);
}
.mobile-nav-links button strong { flex: 1; font-size: 13px; font-weight: 550; }
.mobile-nav-links button > svg { color: #5f6d64; }
.mobile-nav-icon {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  border: 1px solid rgba(255, 255, 255, 0.075);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.03);
  color: #8d9c93;
}
.mobile-nav-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 4px 14px;
  border-top: 1px solid rgba(255, 255, 255, 0.07);
  color: #718077;
  font-size: 9px;
}
.mobile-nav-foot span { display: inline-flex; align-items: center; gap: 6px; }
.mobile-nav-cta { width: 100%; height: 44px; }

@keyframes mask-in { from { opacity: 0; } }
@keyframes nav-in { from { opacity: 0; transform: translateX(16px) scale(0.98); } }

/* ---------- identity / auth dialogs ---------- */
.app-dialog-mask {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(0, 0, 0, 0.72);
  backdrop-filter: blur(10px);
}
.identity-dialog {
  display: flex;
  width: min(580px, 100%);
  max-height: calc(100vh - 40px);
  flex-direction: column;
  text-align: left;
}
.identity-dialog .weui-dialog__bd { overflow-y: auto; }
.identity-head { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
.identity-head h3 { margin-bottom: 4px; font-size: 18px; }
.identity-head p { margin: 2px 0; color: var(--muted); font-size: 11px; }
.identity-cells { margin-bottom: 12px; }
.identity-code { max-width: 60%; overflow-wrap: anywhere; text-align: right; }
.identity-note { margin: 12px 0; color: var(--muted); font-size: 11px; line-height: 1.7; }
.identity-aliases { margin-bottom: 14px; color: var(--muted); font-size: 11px; }
.identity-aliases p { margin: 0 0 4px; }
.identity-aliases strong { color: var(--text); font-size: 12px; }
.identity-alias-list { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.identity-manual {
  margin: 14px 0;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: rgba(255, 255, 255, 0.025);
}
.identity-manual-head { display: flex; flex-direction: column; gap: 3px; margin-bottom: 4px; }
.identity-manual-head strong { color: var(--text); font-size: 12px; }
.identity-manual-head small { color: var(--muted); font-size: 10px; }
.identity-check { padding: 8px 0; }
.identity-check::before { border-top-color: var(--border); }
.identity-check .weui-cell__bd { display: flex; flex-direction: column; }
.identity-check .weui-cell__bd strong { color: var(--text); font-size: 11px; }
.identity-check .weui-cell__bd small { color: var(--faint); font-size: 10px; }
.identity-check .weui-check:checked + .weui-icon-checked { color: var(--accent); }
.identity-merge-btn { margin-top: 10px; }
.identity-error { color: var(--danger); font-size: 11px; }
.identity-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
.account-avatar {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  overflow: hidden;
  border-radius: 11px;
  background: rgba(40, 232, 125, 0.12);
  color: #c8ffde;
  font-size: 15px;
  font-weight: 750;
}
.account-avatar.large { width: 46px; height: 46px; border-radius: 13px; font-size: 18px; }
.account-avatar img { width: 100%; height: 100%; object-fit: cover; }
.auth-dialog { width: min(420px, 100%); text-align: left; }
.auth-copy { margin: 0 0 12px; color: var(--muted); font-size: 12px; line-height: 1.7; }
.auth-copy code { padding: 1px 5px; border-radius: 4px; background: rgba(255, 255, 255, 0.06); color: var(--text); }
.auth-err { margin: 8px 0 0; color: var(--danger); font-size: 11px; }
.auth-submit { margin-top: 14px; }

/* ---------- responsive ---------- */
@media (max-height: 980px) {
  .hero-hint { display: none; }
  .hero { padding-bottom: 26px; }
}

@media (max-width: 1240px) {
  .nav-inner { padding: 0 22px; }
  .product-panel { width: min(1204px, calc(100vw - 40px)); }
  .product-content { padding: 18px; }
  .product-topbar { padding: 10px 18px; }
}

@media (max-width: 1080px) {
  .nav-menu { display: none; }
  .nav-menu-btn { display: inline-grid; }
  .nav-search-btn { display: none; }
  .product-panel { width: calc(100vw - 32px); }
  .product-shell { grid-template-columns: minmax(0, 1fr); }
  .product-sidebar {
    position: static;
    max-height: none;
    overflow: visible;
    padding: 16px;
    border-right: 0;
    border-bottom: 1px solid rgba(255, 255, 255, 0.07);
  }
  .panel-brand { padding: 2px 4px 12px; }
  .panel-search { max-width: 380px; margin: 12px 4px 4px; }
  .panel-nav {
    flex-direction: row;
    flex-wrap: wrap;
    gap: 5px;
    padding-top: 8px;
  }
  .panel-nav-label { display: none; }
  .panel-nav-item {
    width: auto;
    height: 29px;
    padding: 0 10px;
    border-color: rgba(255, 255, 255, 0.07);
    background: rgba(255, 255, 255, 0.025);
    font-size: 10.5px;
  }
  .panel-nav-item.active::before { display: none; }
  .panel-nav-badge { min-width: 15px; height: 15px; }
  .side-promo,
  .panel-user,
  .sidebar-foot { display: none; }
  .product-topbar { top: 76px; }
  .feature-grid { grid-template-columns: minmax(0, 1fr); }
  .feature-side { min-height: 0; }
}

@media (max-width: 900px) {
  .nav-inner { height: 62px; padding: 0 16px; }
  .brand-word { font-size: 15px; }
  .nav-cta { height: 34px; padding: 0 13px; }
  .nav-cta span:last-child { display: none; }
  .top-avatar { width: 32px; height: 32px; flex-basis: 32px; }
  .hero {
    min-height: 600px;
    padding: 124px 18px 42px;
  }
  .hero-title { font-size: clamp(43px, 9vw, 66px); }
  .hero-seg { display: block; }
  .hero-lede { max-width: 560px; font-size: 13px; }
  .hero-actions { margin-top: 26px; }
  .hero-meta { gap: 12px 18px; font-size: 10px; }
  .hero-hint { display: none; }
  .product-panel {
    width: calc(100vw - 20px);
    border-radius: 14px 14px 0 0;
  }
  .product-shell { min-height: 0; }
  .product-topbar {
    top: 62px;
    flex-wrap: wrap;
    gap: 8px;
    padding: 10px 14px;
    border-radius: 0;
  }
  .topbar-left { width: 100%; }
  .topbar-kicker { display: none; }
  .topbar-actions { width: 100%; margin-left: 0; flex-wrap: wrap; }
  .range-switch { flex: 1; min-width: 0; justify-content: center; }
  .range-switch button { flex: 1; padding: 0 4px; }
  .account-select { display: none; }
  .product-content { padding: 14px; gap: 14px; }
  .stat-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .stat-cell { border-right: 1px solid rgba(255, 255, 255, 0.06); border-bottom: 1px solid rgba(255, 255, 255, 0.06); }
  .stat-cell:nth-child(2n) { border-right: 0; }
  .stat-cell:nth-last-child(-n + 1) { border-bottom: 0; }
  .stat-cell:last-child { grid-column: span 2; border-right: 0; }
  .dashboard-grid { grid-template-columns: minmax(0, 1fr); gap: 14px; }
  .span-5,
  .span-7 { grid-column: span 1; }
  .settings-stage { width: calc(100vw - 24px); padding-top: 88px; }
  .settings-stage::before { top: 70px; }
}

@media (max-width: 620px) {
  .nav-inner { gap: 10px; }
  .nav-actions { gap: 6px; }
  .nav-cta { display: none; }
  .top-avatar { display: none; }
  .hero { min-height: 560px; padding: 112px 16px 34px; }
  .hero-kicker { height: 24px; padding: 0 10px; font-size: 8px; letter-spacing: 0.12em; }
  .hero-title { margin-top: 17px; font-size: clamp(38px, 11vw, 54px); letter-spacing: -0.06em; }
  .hero-lede { margin-top: 18px; font-size: 12.5px; line-height: 1.75; }
  .hero-actions { flex-direction: column; width: 100%; max-width: 300px; gap: 8px; }
  .hero-btn { width: 100%; height: 43px; }
  .hero-meta { margin-top: 22px; gap: 10px 16px; }
  .product-panel { width: calc(100vw - 12px); border-radius: 12px 12px 0 0; }
  .product-sidebar { padding: 13px 12px; }
  .panel-search { max-width: none; }
  .panel-nav { flex-wrap: nowrap; overflow-x: auto; padding-bottom: 2px; scrollbar-width: none; }
  .panel-nav::-webkit-scrollbar { display: none; }
  .panel-nav-item { flex: 0 0 auto; }
  .product-topbar { padding: 9px 12px; }
  .topbar-left { gap: 5px; }
  .topbar-left strong { font-size: 10px; }
  .sync-chip { max-width: 150px; overflow: hidden; text-overflow: ellipsis; }
  .topbar-avatar { display: none; }
  .product-content { padding: 12px; gap: 12px; }
  .stat-cell { padding: 13px 13px 12px; }
  .stat-value { font-size: 23px; }
  .stat-value.compact { font-size: 15px; }
  .feature-grid,
  .dashboard-grid { gap: 12px; }
  .product-foot { font-size: 7px; }
  .settings-stage { width: calc(100vw - 16px); padding-top: 80px; }
}
</style>
