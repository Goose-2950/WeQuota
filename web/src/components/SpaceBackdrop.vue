<script setup>
/**
 * 深空背景：静态星场 + 绿色行星边缘。
 * 桌面端由本地 4s 循环视频提供脉冲与光带（仅屏幕混合，不加代码动画）；
 * 视频未就绪、移动端或 reduced-motion 时，退回 canvas 绘制的静态行星弧。
 */
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

const starsCanvas = ref(null)
const rimCanvas = ref(null)
const videoEl = ref(null)
const useVideo = ref(false)
const videoReady = ref(false)
const videoFailed = ref(false)

const videoSrc = `${import.meta.env.BASE_URL}media/planet-rim.mp4`
let desktopQuery = null
let motionQuery = null
let raf = 0
let resizeObserver = null

function mulberry32(seed) {
  let a = seed >>> 0
  return function random() {
    a += 0x6d2b79f5
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function fitCanvas(canvas) {
  if (!canvas) return null
  const width = window.innerWidth
  const height = window.innerHeight
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  canvas.width = Math.round(width * dpr)
  canvas.height = Math.round(height * dpr)
  canvas.style.width = `${width}px`
  canvas.style.height = `${height}px`
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  return { ctx, width, height }
}

function drawStars() {
  const fitted = fitCanvas(starsCanvas.value)
  if (!fitted) return
  const { ctx, width, height } = fitted
  ctx.clearRect(0, 0, width, height)

  const random = mulberry32(Math.round(width * 17 + height * 31))
  const count = Math.min(920, Math.max(150, Math.round((width * height) / 2500)))
  ctx.globalCompositeOperation = 'source-over'

  for (let i = 0; i < count; i += 1) {
    const x = random() * width
    const y = random() * height
    const r = random() < 0.86 ? 0.3 + random() * 0.75 : 0.9 + random() * 1.25
    const alpha = 0.16 + random() * 0.7
    const green = random() < 0.22
    ctx.beginPath()
    ctx.fillStyle = green
      ? `rgba(158, 255, 202, ${alpha * 0.86})`
      : `rgba(255, 255, 255, ${alpha})`
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fill()
    if (r > 1.55) {
      ctx.beginPath()
      ctx.fillStyle = `rgba(190, 255, 218, ${alpha * 0.1})`
      ctx.arc(x, y, r * 4.5, 0, Math.PI * 2)
      ctx.fill()
    }
  }
}

function drawRim() {
  const fitted = fitCanvas(rimCanvas.value)
  if (!fitted) return
  const { ctx, width, height } = fitted
  ctx.clearRect(0, 0, width, height)

  const random = mulberry32(Math.round(width * 13 + height * 7) + 607)
  const rimY = Math.max(128, Math.min(height * 0.28, width * 0.125))
  const cx = width / 2
  const radius = Math.max(width * 1.14, 420)
  const cy = rimY - radius
  const span = Math.min(Math.PI * 0.45, Math.asin(Math.min(width / 2 / radius, 0.96)) + 0.03)
  const start = Math.PI / 2 - span
  const end = Math.PI / 2 + span

  ctx.save()
  ctx.globalCompositeOperation = 'lighter'

  // 弧形外的柔和绿色大气
  const haze = ctx.createRadialGradient(cx, rimY, 0, cx, rimY, width * 0.62)
  haze.addColorStop(0, 'rgba(25, 255, 121, 0.15)')
  haze.addColorStop(0.28, 'rgba(10, 210, 96, 0.07)')
  haze.addColorStop(1, 'rgba(0, 0, 0, 0)')
  ctx.fillStyle = haze
  ctx.fillRect(0, 0, width, Math.min(height, rimY + width * 0.16))

  const stripe = ctx.createLinearGradient(0, 0, width, 0)
  stripe.addColorStop(0, 'rgba(20, 180, 94, 0.02)')
  stripe.addColorStop(0.12, 'rgba(77, 255, 158, 0.62)')
  stripe.addColorStop(0.5, 'rgba(214, 255, 232, 0.98)')
  stripe.addColorStop(0.88, 'rgba(77, 255, 158, 0.62)')
  stripe.addColorStop(1, 'rgba(20, 180, 94, 0.02)')

  const passes = [
    { width: 86, alpha: 0.045, blur: 88, color: 'rgba(20, 255, 118, 1)' },
    { width: 46, alpha: 0.09, blur: 54, color: 'rgba(28, 255, 126, 1)' },
    { width: 20, alpha: 0.2, blur: 30, color: 'rgba(70, 255, 150, 1)' },
    { width: 7, alpha: 0.58, blur: 18, color: 'rgba(132, 255, 188, 1)' },
    { width: 2.2, alpha: 1, blur: 8, color: 'rgba(220, 255, 236, 1)' }
  ]

  for (const pass of passes) {
    ctx.beginPath()
    ctx.arc(cx, cy, radius, start, end)
    ctx.lineWidth = pass.width
    ctx.lineCap = 'round'
    ctx.strokeStyle = pass.color
    ctx.globalAlpha = pass.alpha
    ctx.shadowBlur = pass.blur
    ctx.shadowColor = 'rgba(39, 255, 131, 0.9)'
    ctx.stroke()
  }

  // 等离子涟漪：沿弧偏移的细碎光带
  ctx.shadowBlur = 12
  ctx.shadowColor = 'rgba(56, 255, 143, 0.65)'
  ctx.strokeStyle = stripe
  ctx.lineCap = 'round'
  ctx.setLineDash([1, 13])
  for (let index = 1; index <= 4; index += 1) {
    ctx.beginPath()
    ctx.arc(cx, cy, radius + index * 3.4, start, end)
    ctx.lineWidth = index % 2 ? 1.4 : 0.8
    ctx.globalAlpha = 0.2 - index * 0.025
    ctx.stroke()
  }
  ctx.setLineDash([])

  // 从弧面射出的光带
  for (let index = 0; index < 18; index += 1) {
    const x = width * (0.03 + random() * 0.94)
    const angle = Math.acos(Math.max(-1, Math.min(1, (x - cx) / radius)))
    const pointY = cy + radius * Math.sin(angle)
    if (pointY > rimY + 34) continue
    const length = 50 + random() * 250
    const outerX = x + Math.cos(angle) * length
    const outerY = pointY + Math.sin(angle) * length
    const line = ctx.createLinearGradient(x, pointY, outerX, outerY)
    line.addColorStop(0, `rgba(118, 255, 183, ${0.16 + random() * 0.4})`)
    line.addColorStop(0.45, `rgba(41, 255, 132, ${0.08 + random() * 0.18})`)
    line.addColorStop(1, 'rgba(0, 0, 0, 0)')
    ctx.beginPath()
    ctx.moveTo(x, pointY)
    ctx.lineTo(outerX, outerY)
    ctx.lineWidth = random() < 0.2 ? 1.8 : 0.8
    ctx.strokeStyle = line
    ctx.globalAlpha = 1
    ctx.shadowBlur = random() < 0.2 ? 12 : 3
    ctx.stroke()
  }

  // 附着在弧面附近的光尘
  for (let index = 0; index < 210; index += 1) {
    const x = width * (0.02 + random() * 0.96)
    const angle = Math.acos(Math.max(-1, Math.min(1, (x - cx) / radius)))
    const arcY = cy + radius * Math.sin(angle)
    const y = arcY + (random() - 0.34) * 94
    const size = random() < 0.82 ? 0.5 + random() * 1.1 : 1.4 + random() * 1.4
    const alpha = 0.1 + random() * 0.55
    ctx.beginPath()
    ctx.fillStyle = random() < 0.3
      ? `rgba(190, 255, 217, ${alpha})`
      : `rgba(55, 235, 135, ${alpha * 0.75})`
    ctx.arc(x, y, size, 0, Math.PI * 2)
    ctx.fill()
  }

  // 弧线下方的一层反射光
  const reflect = ctx.createLinearGradient(0, rimY - 8, 0, rimY + 130)
  reflect.addColorStop(0, 'rgba(116, 255, 177, 0.11)')
  reflect.addColorStop(0.24, 'rgba(25, 220, 105, 0.05)')
  reflect.addColorStop(1, 'rgba(0, 0, 0, 0)')
  ctx.globalAlpha = 1
  ctx.shadowBlur = 0
  ctx.fillStyle = reflect
  ctx.fillRect(0, rimY - 8, width, 138)

  ctx.restore()
}

function drawAll() {
  drawStars()
  drawRim()
}

function queueDraw() {
  if (raf) return
  raf = window.requestAnimationFrame(() => {
    raf = 0
    drawAll()
  })
}

async function tryPlay() {
  await nextTick()
  const video = videoEl.value
  if (!video) return
  video.muted = true
  try {
    await video.play()
  } catch {
    /* 浏览器可能因节能策略拒绝自动播放；静态 canvas 继续兜底 */
  }
}

function syncMode() {
  const wantsVideo = Boolean(
    desktopQuery?.matches &&
    !motionQuery?.matches &&
    !videoFailed.value
  )
  useVideo.value = wantsVideo
  if (!wantsVideo) {
    videoReady.value = false
    videoEl.value?.pause()
  } else {
    tryPlay()
  }
}

function onVideoCanPlay() {
  videoReady.value = true
}

function onVideoError() {
  videoFailed.value = true
  videoReady.value = false
  useVideo.value = false
}

onMounted(() => {
  desktopQuery = window.matchMedia('(min-width: 901px) and (orientation: landscape)')
  motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
  desktopQuery.addEventListener?.('change', syncMode)
  motionQuery.addEventListener?.('change', syncMode)
  syncMode()
  drawAll()
  resizeObserver = new ResizeObserver(queueDraw)
  resizeObserver.observe(document.documentElement)
})

onBeforeUnmount(() => {
  desktopQuery?.removeEventListener?.('change', syncMode)
  motionQuery?.removeEventListener?.('change', syncMode)
  resizeObserver?.disconnect()
  if (raf) window.cancelAnimationFrame(raf)
  videoEl.value?.pause()
})
</script>

<template>
  <div class="space-backdrop" aria-hidden="true">
    <canvas ref="starsCanvas" class="space-stars"></canvas>
    <canvas
      ref="rimCanvas"
      class="space-rim"
      :class="{ 'is-hidden': videoReady }"
    ></canvas>
    <video
      v-if="useVideo"
      ref="videoEl"
      class="space-video"
      :class="{ 'is-ready': videoReady }"
      :src="videoSrc"
      muted
      autoplay
      loop
      playsinline
      preload="auto"
      disablepictureinpicture
      @canplay="onVideoCanPlay"
      @error="onVideoError"
    ></video>
    <div class="space-vignette"></div>
    <div class="space-grain"></div>
  </div>
</template>

<style scoped>
.space-backdrop {
  position: fixed;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  background: #000;
  pointer-events: none;
}

.space-stars,
.space-rim,
.space-video {
  position: absolute;
  inset: 0;
}

.space-stars {
  width: 100%;
  height: 100%;
}

.space-rim {
  width: 100%;
  height: 100%;
  transition: opacity 0.8s ease;
}

.space-rim.is-hidden {
  opacity: 0;
}

.space-video {
  top: 0;
  right: auto;
  bottom: auto;
  left: 50%;
  width: min(100vw, 1920px);
  height: auto;
  transform: translateX(-50%);
  opacity: 0;
  object-fit: contain;
  mix-blend-mode: screen;
  filter: hue-rotate(210deg) saturate(1.28) brightness(1.12) contrast(1.03);
  transition: opacity 0.8s ease;
}

.space-video.is-ready {
  opacity: 0.94;
}

.space-vignette {
  position: absolute;
  inset: 0;
  background:
    linear-gradient(180deg, rgba(0, 0, 0, 0.08) 0%, rgba(0, 0, 0, 0) 34%, rgba(0, 0, 0, 0.42) 84%, #000 100%),
    radial-gradient(ellipse 90% 60% at 50% 0%, transparent 30%, rgba(0, 0, 0, 0.56) 100%);
}

.space-grain {
  position: absolute;
  inset: 0;
  opacity: 0.035;
  background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 180 180' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='0.7'/%3E%3C/svg%3E");
  background-size: 180px 180px;
  mix-blend-mode: soft-light;
}

@media (max-width: 900px), (orientation: portrait) {
  .space-video {
    display: none;
  }
}
</style>
