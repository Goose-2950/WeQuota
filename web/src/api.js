/** 统一的数据访问层：同源调用 FastAPI（前端由 FastAPI 静态托管）。 */
const base = ''
const TOKEN_KEY = 'wequota_token'

/** 访问令牌：配置了 app.auth_token 后由大屏提示输入，存本地。 */
export const auth = {
  get: () => {
    try {
      return localStorage.getItem(TOKEN_KEY) || ''
    } catch {
      return ''
    }
  },
  set: (token) => {
    try {
      const value = String(token || '').trim()
      if (value) localStorage.setItem(TOKEN_KEY, value)
      else localStorage.removeItem(TOKEN_KEY)
    } catch {
      /* 隐私模式等无法写入时忽略，本次会话仍可手动重试 */
    }
  }
}

/** 当前查看的微信号（多账号隔离）；由 App.vue 的账号切换器写入。 */
let currentAccount = ''

class HttpError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'HttpError'
    this.status = status
  }
}

function authHeaders(extra = {}) {
  const token = auth.get()
  return token ? { ...extra, Authorization: `Bearer ${token}` } : extra
}

export const account = {
  get: () => currentAccount,
  set: (id) => {
    currentAccount = id || ''
  }
}

function withAccount(url) {
  if (!currentAccount) return url
  return url + (url.includes('?') ? '&' : '?') + 'account_id=' + encodeURIComponent(currentAccount)
}

async function getJSON(url) {
  const res = await fetch(base + withAccount(url), { headers: authHeaders() })
  if (!res.ok) throw new HttpError(`${url} → HTTP ${res.status}`, res.status)
  return res.json()
}

async function sendJSON(url, method, body) {
  const res = await fetch(base + url, {
    method,
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: body === undefined ? undefined : JSON.stringify(body)
  })
  if (!res.ok) throw new HttpError(`${url} → HTTP ${res.status}`, res.status)
  return res.json()
}

async function postJSON(url, body) {
  return sendJSON(url, 'POST', body)
}

export const api = {
  health: () => getJSON('/api/health'),

  // 多微信号 / 采集器（M7）
  accounts: () => getJSON('/api/accounts'),
  refreshProfile: (accountId = '') =>
    postJSON(`/api/accounts/refresh-profile${accountId ? `?account_id=${encodeURIComponent(accountId)}` : ''}`),
  mergeAccounts: (payload) => postJSON('/api/accounts/merge', {
    confirm: true,
    ...payload
  }),
  collectorStatus: () => getJSON('/api/collector/status'),
  syncStatus: () => getJSON('/api/sync/status'),
  syncRun: () => postJSON('/api/sync/run'),

  usage: () => getJSON('/api/quota/usage'),
  rules: () => getJSON('/api/quota/rules'),
  setRule: (rule) => sendJSON('/api/quota/rules', 'PUT', {
    ...rule,
    account_id: rule.account_id || currentAccount || undefined
  }),
  deleteRule: (peerId) => sendJSON(withAccount(`/api/quota/rules/${encodeURIComponent(peerId)}`), 'DELETE'),
  peers: () => getJSON('/api/peers'),

  // M11 大屏设置
  settings: () => getJSON('/api/settings'),
  saveSettings: (values) => sendJSON('/api/settings', 'PUT', { values }),
  testEmail: (values) => postJSON('/api/settings/test-email', values ? { values } : {}),

  transcribeStatus: () => getJSON('/api/transcribe/status'),
  downloadModel: () => postJSON('/api/transcribe/download'),

  summary: (days = 7) => getJSON(`/api/stats/summary?days=${days}`),
  ranking: (days = 7, limit = 20) => getJSON(`/api/stats/ranking?days=${days}&limit=${limit}`),
  timeseries: (bucket = 'hour', days = 1, peerId = '') =>
    getJSON(`/api/stats/timeseries?bucket=${bucket}&days=${days}${peerId ? `&peer_id=${peerId}` : ''}`),
  heatmap: (year = '') =>
    getJSON(`/api/stats/heatmap${year ? `?year=${year}` : ''}`),
  byType: (days = 7, peerId = '') =>
    getJSON(`/api/stats/by-type?days=${days}${peerId ? `&peer_id=${peerId}` : ''}`),
  report: (period = 'week', peerId = '') =>
    getJSON(`/api/stats/report?period=${period}${peerId ? `&peer_id=${peerId}` : ''}`),

  alerts: (limit = 30, accountId = '') =>
    getJSON(`/api/alerts?limit=${limit}${accountId ? `&account_id=${encodeURIComponent(accountId)}` : ''}`),
  alertStatus: () => getJSON('/api/alerts/status'),
  wsTicket: () => postJSON('/api/ws-ticket')
}

/** 连接告警 WebSocket：连上先收到历史回放，之后实时推送。
 *
 * 鉴权用一次性短票据（POST /api/ws-ticket），不把长期 token 放进 URL，
 * 避免访问日志/浏览器历史泄漏。未启用鉴权时直接连接。
 */
export function connectAlerts(onMessage, onStatus, accountId = '') {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  let ws = null
  let closed = false
  let retry = 0

  function queryString(params) {
    const qs = new URLSearchParams(params).toString()
    return qs ? `?${qs}` : ''
  }

  async function ticket() {
    if (!auth.get()) return ''
    try {
      const res = await api.wsTicket()
      return res?.ticket || ''
    } catch {
      return ''
    }
  }

  async function open() {
    if (closed) return
    const params = {}
    const t = await ticket()
    if (t) params.ticket = t
    const acct = accountId || account.get()
    if (acct) params.account_id = acct
    if (closed) return
    ws = new WebSocket(`${proto}://${location.host}/ws/alerts${queryString(params)}`)
    ws.onopen = () => {
      retry = 0
      onStatus?.('connected')
    }
    ws.onmessage = (e) => {
      try {
        onMessage?.(JSON.parse(e.data))
      } catch {
        /* 忽略非法报文 */
      }
    }
    ws.onclose = () => {
      onStatus?.('disconnected')
      if (closed) return
      retry = Math.min(retry + 1, 6)
      setTimeout(open, 1000 * retry)
    }
    ws.onerror = () => ws?.close()
  }

  open()
  return () => {
    closed = true
    ws?.close()
  }
}
