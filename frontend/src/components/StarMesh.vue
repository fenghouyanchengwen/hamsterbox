<script setup lang="ts">
/**
 * 多标签立体星图（Canvas 2D + 手写 3D 投影）。
 *
 * 数据：按左侧已选标签逐个取候选条目（GET /api/entries?tag_id=...），
 * 再在前端分流成「完全匹配（交集）」与「局部关联（外圈）」，不新增后端接口。
 *
 * 交互沿用设计原型：
 * - 匀速自转，拖动旋转、滚轮缩放；
 * - 点击标签/体裁原点局部放大，相机转到接近平铺的正面视角，避免外圈条目互相遮挡；
 * - 点击交集节点或放大后的外圈条目，选中条目交给右侧详情栏。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { listEntries } from '../api/client'
import { entryTypeLabel } from '../constants/labels'
import type { Entry, EntryType, TagRef } from '../types/api'
import { describeApiError } from '../utils/error'

const props = defineProps<{
  selectedTags: TagRef[]
  selectedEntryId: number | null
  keyword: string
  types: EntryType[]
  ratingMin: number | null
  refreshToken: number
}>()

const emit = defineEmits<{
  (e: 'select', entry: Entry): void
}>()

interface PartialEntry {
  entry: Entry
  matchedOriginIds: number[]
}

interface Origin {
  id: number
  name: string
  color: string
}

interface HitTarget {
  type: 'origin' | 'entry'
  id: number
  x: number
  y: number
  r: number
  entry?: Entry
}

interface FocusLabel {
  x: number
  y: number
  text: string
  color: string
  size: number
  weight: number
}

const FALLBACK_COLORS = ['#38BDF8', '#FB7185', '#A78BFA', '#34D399', '#F59E0B', '#F472B6', '#60A5FA']
const PAGE_SIZE = 200
/** 体裁（entry.type）没有后端颜色，给每个类型固定一个星图颜色；负 id 避免与标签 id 冲突 */
const TYPE_ORIGIN_IDS: Record<EntryType, number> = {
  game: -1,
  book: -2,
  video: -3,
  audio: -4,
  image: -5,
  model: -6,
  other: -7,
}
const TYPE_COLORS: Record<EntryType, string> = {
  game: '#38BDF8',
  book: '#A78BFA',
  video: '#FB7185',
  audio: '#34D399',
  image: '#F59E0B',
  model: '#F472B6',
  other: '#94A3B8',
}

const intersections = ref<Entry[]>([])
const partials = ref<PartialEntry[]>([])
const loading = ref(false)
const errorMessage = ref('')
const truncated = ref(false)
const focusedOriginId = ref<number | null>(null)
const canvasRef = ref<HTMLCanvasElement | null>(null)

/** 画布动画状态不放进 Vue 响应式，避免 60fps 触发组件更新 */
const cam = {
  yaw: 0.35,
  pitch: 0.18,
  zoomProgress: 0,
  focusAnim: 0,
  userZoom: 1,
  dragging: false,
  dragMoved: false,
  lastX: 0,
  lastY: 0,
  lastFrame: 0,
}

let viewTarget: { yaw: number; pitch: number } | null = null
let hitTargets: HitTarget[] = []
let loadSeq = 0
let rafId = 0
let disposed = false

/**
 * 星图原点：优先用已选标签；没有标签时用已选体裁（entry.type）。
 * 这样只勾选体裁筛选时也能进入星图；两者同时选时，体裁仍作为候选过滤器。
 */
const origins = computed<Origin[]>(() => {
  if (props.selectedTags.length > 0) {
    return props.selectedTags.map((tag, index) => ({
      id: tag.id,
      name: tag.name,
      color: tagColor(tag, index),
    }))
  }
  return props.types.map((type) => ({
    id: TYPE_ORIGIN_IDS[type],
    name: entryTypeLabel(type),
    color: TYPE_COLORS[type],
  }))
})
const hasOrigins = computed(() => origins.value.length > 0)
const hasData = computed(() => intersections.value.length > 0 || partials.value.length > 0)
const showLoading = computed(() => loading.value && !hasData.value)
const showEmptyResult = computed(
  () => hasOrigins.value && !loading.value && !errorMessage.value && !hasData.value,
)

function mulberry32(seed: number): () => number {
  return () => {
    seed |= 0
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const stars = (() => {
  const rnd = mulberry32(20261216)
  return Array.from({ length: 320 }, () => ({
    x: rnd(),
    y: rnd(),
    r: 0.35 + rnd() * 1.25,
    a: 0.16 + rnd() * 0.52,
    depth: 0.25 + rnd() * 0.75,
    phase: rnd() * Math.PI * 2,
    speed: 0.35 + rnd() * 1.1,
  }))
})()

function tagColor(tag: TagRef, index: number): string {
  return tag.color || FALLBACK_COLORS[index % FALLBACK_COLORS.length]
}

async function load(): Promise<void> {
  const seq = ++loadSeq
  errorMessage.value = ''
  truncated.value = false
  const currentOrigins = origins.value
  const tagMode = props.selectedTags.length > 0

  if (currentOrigins.length === 0) {
    intersections.value = []
    partials.value = []
    loading.value = false
    return
  }

  loading.value = true
  intersections.value = []
  partials.value = []

  try {
    const pages = await Promise.all(
      currentOrigins.map((origin, index) =>
        listEntries({
          q: props.keyword || undefined,
          type: tagMode
            ? props.types.length > 0
              ? [...props.types]
              : undefined
            : [props.types[index]],
          tag_id: tagMode ? [origin.id] : undefined,
          rating_min: props.ratingMin ?? undefined,
          sort: 'updated_desc',
          page: 1,
          page_size: PAGE_SIZE,
        }),
      ),
    )
    if (seq !== loadSeq || disposed) {
      return
    }

    // 同一个条目可能同时命中多个标签原点；按出现顺序去重
    const meta = new Map<number, { entry: Entry; matchedOriginIds: number[] }>()
    for (let i = 0; i < currentOrigins.length; i += 1) {
      const origin = currentOrigins[i]
      const page = pages[i]
      if (page.total > page.items.length) {
        truncated.value = true
      }
      for (const entry of page.items) {
        const existing = meta.get(entry.id)
        if (existing) {
          if (!existing.matchedOriginIds.includes(origin.id)) {
            existing.matchedOriginIds.push(origin.id)
          }
        } else {
          meta.set(entry.id, { entry, matchedOriginIds: [origin.id] })
        }
      }
    }

    const nextIntersections: Entry[] = []
    const nextPartials: PartialEntry[] = []
    for (const item of meta.values()) {
      if (item.matchedOriginIds.length === currentOrigins.length) {
        nextIntersections.push(item.entry)
      } else {
        nextPartials.push(item)
      }
    }
    intersections.value = nextIntersections
    partials.value = nextPartials
  } catch (error) {
    if (seq !== loadSeq || disposed) {
      return
    }
    intersections.value = []
    partials.value = []
    errorMessage.value = describeApiError(error, '无法加载星图数据')
  } finally {
    if (seq === loadSeq) {
      loading.value = false
    }
  }
}

function setFocusedOrigin(next: number | null): void {
  focusedOriginId.value = next
  if (next !== null) {
    // 聚焦时转到接近平铺（正对 XY 平面）的视角，并把俯仰压平，避免外圈条目互相遮挡
    viewTarget = { yaw: Math.round(cam.yaw / Math.PI) * Math.PI, pitch: 0.02 }
  } else {
    viewTarget = null
  }
}

function resetFocus(): void {
  setFocusedOrigin(null)
}

watch(
  () =>
    [
      props.selectedTags.map((tag) => tag.id).join(','),
      props.keyword,
      props.types.join(','),
      props.ratingMin ?? '',
      props.refreshToken,
    ].join('|'),
  () => {
    if (
      focusedOriginId.value !== null &&
      !origins.value.some((origin) => origin.id === focusedOriginId.value)
    ) {
      setFocusedOrigin(null)
    }
    void load()
  },
  { immediate: true },
)

function project3D(
  x: number,
  y: number,
  z: number,
  w: number,
  h: number,
  camera: { x: number; y: number; z: number; scale: number },
) {
  const cosY = Math.cos(cam.yaw)
  const sinY = Math.sin(cam.yaw)
  const cosX = Math.cos(cam.pitch)
  const sinX = Math.sin(cam.pitch)
  const dx = x - camera.x
  const dy = y - camera.y
  const dz = z - camera.z
  const x1 = dx * cosY - dz * sinY
  const z1 = dx * sinY + dz * cosY
  const y2 = dy * cosX - z1 * sinX
  const z2 = dy * sinX + z1 * cosX
  const fov = 560 * camera.scale
  const s = fov / Math.max(140, 520 + z2)
  return { sx: w / 2 + x1 * s, sy: h / 2 + y2 * s, scale: s, depth: z2 }
}

function drawText(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  color: string,
  size = 11.5,
  weight = 500,
): void {
  ctx.save()
  ctx.font = `${weight} ${size}px "Inter", "Segoe UI", "Microsoft YaHei", sans-serif`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.shadowColor = 'rgba(0, 0, 0, 0.85)'
  ctx.shadowBlur = 8
  ctx.fillStyle = color
  ctx.fillText(text, x, y)
  ctx.restore()
}

function drawCollisionLabels(
  ctx: CanvasRenderingContext2D,
  labels: FocusLabel[],
  w: number,
  h: number,
  alpha: number,
): void {
  const placed: { x1: number; x2: number; y1: number; y2: number }[] = []
  for (const label of labels) {
    ctx.save()
    ctx.font = `${label.weight} ${label.size}px "Inter", "Segoe UI", "Microsoft YaHei", sans-serif`
    const textWidth = ctx.measureText(label.text).width
    let x = Math.max(textWidth / 2 + 12, Math.min(w - textWidth / 2 - 12, label.x))
    let y = Math.max(14, Math.min(h - 18, label.y))
    for (let iter = 0; iter < 10; iter += 1) {
      const box = {
        x1: x - textWidth / 2 - 4,
        x2: x + textWidth / 2 + 4,
        y1: y - 8,
        y2: y + 8,
      }
      const hit = placed.some(
        (p) => !(box.x2 < p.x1 || box.x1 > p.x2 || box.y2 < p.y1 || box.y1 > p.y2),
      )
      if (!hit) {
        break
      }
      y += 16
      if (y > h - 18) {
        y = Math.max(12, label.y - 16 * (iter + 1))
      }
    }
    placed.push({
      x1: x - textWidth / 2 - 4,
      x2: x + textWidth / 2 + 4,
      y1: y - 8,
      y2: y + 8,
    })
    ctx.globalAlpha = alpha
    drawText(ctx, label.text, x, y, label.color, label.size, label.weight)
    ctx.restore()
  }
}

function drawMesh(nowMs: number): void {
  const canvas = canvasRef.value
  if (!canvas) {
    return
  }
  const rect = canvas.getBoundingClientRect()
  if (rect.width < 10 || rect.height < 10) {
    return
  }
  const dpr = window.devicePixelRatio || 1
  if (
    canvas.width !== Math.round(rect.width * dpr) ||
    canvas.height !== Math.round(rect.height * dpr)
  ) {
    canvas.width = Math.round(rect.width * dpr)
    canvas.height = Math.round(rect.height * dpr)
  }
  const ctx = canvas.getContext('2d')
  if (!ctx) {
    return
  }
  const w = rect.width
  const h = rect.height
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

  const dt = Math.min(0.05, (nowMs - (cam.lastFrame || nowMs)) / 1000)
  cam.lastFrame = nowMs
  const t = nowMs * 0.001

  // 视角：聚焦时平滑转到接近平铺的正面视角；全景时缓慢自转
  if (viewTarget && !cam.dragging) {
    const dyaw = viewTarget.yaw - cam.yaw
    const dpitch = viewTarget.pitch - cam.pitch
    cam.yaw += dyaw * 0.07
    cam.pitch += dpitch * 0.07
    if (Math.abs(dyaw) < 0.003 && Math.abs(dpitch) < 0.003) {
      cam.yaw = viewTarget.yaw
      cam.pitch = viewTarget.pitch
      viewTarget = null
    }
  } else if (!cam.dragging && focusedOriginId.value === null) {
    cam.yaw += dt * 0.009
  }

  const originsNow = origins.value
  const focused = focusedOriginId.value
  const selectedId = props.selectedEntryId
  const originColorById = new Map(originsNow.map((origin) => [origin.id, origin.color]))
  const colorOf = (originId: number): string =>
    originColorById.get(originId) ?? FALLBACK_COLORS[0]

  // 背景
  const bg = ctx.createLinearGradient(0, 0, 0, h)
  bg.addColorStop(0, '#05070f')
  bg.addColorStop(0.55, '#080d1b')
  bg.addColorStop(1, '#04060d')
  ctx.fillStyle = bg
  ctx.fillRect(0, 0, w, h)

  // 星云
  let neb = ctx.createRadialGradient(w * 0.22, h * 0.32, 10, w * 0.22, h * 0.32, w * 0.5)
  neb.addColorStop(0, 'rgba(56, 189, 248, 0.10)')
  neb.addColorStop(1, 'rgba(56, 189, 248, 0)')
  ctx.fillStyle = neb
  ctx.fillRect(0, 0, w, h)
  neb = ctx.createRadialGradient(w * 0.78, h * 0.7, 10, w * 0.78, h * 0.7, w * 0.48)
  neb.addColorStop(0, 'rgba(167, 139, 250, 0.09)')
  neb.addColorStop(1, 'rgba(167, 139, 250, 0)')
  ctx.fillStyle = neb
  ctx.fillRect(0, 0, w, h)

  // 三层视差星场
  for (const star of stars) {
    let x = (star.x + cam.yaw * 0.1 * star.depth + t * 0.0022 * star.depth) % 1
    let y = (star.y + cam.pitch * 0.06 * star.depth) % 1
    if (x < 0) x += 1
    if (y < 0) y += 1
    const alpha = star.a * (0.62 + 0.38 * Math.sin(t * star.speed + star.phase))
    ctx.globalAlpha = alpha
    ctx.fillStyle = star.depth > 0.8 ? '#cfe6ff' : '#e8f1ff'
    ctx.beginPath()
    ctx.arc(x * w, y * h, star.r * (0.7 + star.depth * 0.6), 0, Math.PI * 2)
    ctx.fill()
  }
  ctx.globalAlpha = 1

  const targetZoom = focused !== null ? 1 : 0
  cam.zoomProgress += (targetZoom - cam.zoomProgress) * 0.12
  const targetFocus = focused !== null ? 1 : 0
  cam.focusAnim += (targetFocus - cam.focusAnim) * 0.1

  const tagRadius = originsNow.length <= 2 ? 120 : 145
  const tagPositions: Record<number, { x: number; y: number; z: number }> = {}
  originsNow.forEach((origin, index) => {
    const angle = (index / originsNow.length) * Math.PI * 2 - Math.PI / 2
    const zWave = Math.sin(index * 1.9 + t * 0.4) * 38
    tagPositions[origin.id] = {
      x: Math.cos(angle) * tagRadius,
      y: Math.sin(angle) * tagRadius * 0.85,
      z: zWave,
    }
  })

  let camera = { x: 0, y: 0, z: 0, scale: cam.userZoom }
  if (focused !== null && tagPositions[focused]) {
    const fp = tagPositions[focused]
    camera = {
      x: fp.x * 0.55 * cam.zoomProgress,
      y: fp.y * 0.55 * cam.zoomProgress,
      z: fp.z * 0.35 * cam.zoomProgress,
      scale: cam.userZoom * (1 + 0.2 * cam.zoomProgress),
    }
  }

  // 极淡轨道环，提供三维层次
  ctx.save()
  ctx.strokeStyle = 'rgba(148, 197, 255, 0.065)'
  ctx.lineWidth = 1
  for (const ringR of [92, 172, 252]) {
    ctx.beginPath()
    for (let a = 0; a <= 72; a += 1) {
      const theta = (a / 72) * Math.PI * 2
      const p = project3D(
        Math.cos(theta) * ringR,
        Math.sin(theta) * ringR * 0.85,
        0,
        w,
        h,
        camera,
      )
      if (a === 0) ctx.moveTo(p.sx, p.sy)
      else ctx.lineTo(p.sx, p.sy)
    }
    ctx.stroke()
  }
  ctx.restore()

  hitTargets = []

  // 交集节点
  const interNodes = intersections.value.map((entry, index) => {
    const spread =
      intersections.value.length === 1
        ? 0
        : (index - (intersections.value.length - 1) / 2) * 62
    const p3 = {
      x: spread,
      y: (index % 2 === 0 ? -1 : 1) * (intersections.value.length > 2 ? 26 : 17) + Math.sin(t + index) * 4,
      z: (index - 1) * 18,
    }
    return { entry, idx: index, proj: project3D(p3.x, p3.y, p3.z, w, h, camera) }
  })

  // 外圈光点：按命中的原点分组
  const partialsByOrigin = new Map<number, Entry[]>()
  for (const origin of originsNow) {
    partialsByOrigin.set(origin.id, [])
  }
  for (const item of partials.value) {
    for (const originId of item.matchedOriginIds) {
      partialsByOrigin.get(originId)?.push(item.entry)
    }
  }

  const outerNodes: {
    tid: number
    entry: Entry
    isFocused: boolean
    originProj: { sx: number; sy: number; scale: number; depth: number }
    proj: { sx: number; sy: number; scale: number; depth: number }
  }[] = []
  originsNow.forEach((originItem) => {
    const origin = tagPositions[originItem.id]
    if (!origin) return
    const len = Math.hypot(origin.x, origin.y) || 1
    const baseAngle = Math.atan2(origin.y / len, origin.x / len)
    const list = partialsByOrigin.get(originItem.id) ?? []
    const isFocused = focused === originItem.id
    list.forEach((entry, index) => {
      const fanSpread =
        list.length === 1 ? 0 : (index - (list.length - 1) / 2) * (isFocused ? 0.44 : 0.34)
      const angle = baseAngle + fanSpread
      const rayLen = isFocused ? 64 + (index % 2) * 20 : 56 + (index % 2) * 22
      const p3 = {
        x: origin.x + Math.cos(angle) * rayLen,
        y: origin.y + Math.sin(angle) * rayLen * 0.9,
        z: origin.z + ((index % 3) - 1) * 26,
      }
      outerNodes.push({
        tid: originItem.id,
        entry,
        isFocused,
        originProj: project3D(origin.x, origin.y, origin.z, w, h, camera),
        proj: project3D(p3.x, p3.y, p3.z, w, h, camera),
      })
    })
  })

  // 外圈连线：选中标签时像星座线一样展开
  const focusLabels: FocusLabel[] = []
  for (const node of outerNodes) {
    const color = colorOf(node.tid)
    const alpha = node.isFocused ? 0.34 * cam.focusAnim : 0.07
    if (alpha < 0.01) {
      if (!node.isFocused) {
        hitTargets.push({
          type: 'entry',
          id: node.entry.id,
          x: node.proj.sx,
          y: node.proj.sy,
          r: 8,
          entry: node.entry,
        })
      }
      continue
    }
    const progress = node.isFocused ? cam.focusAnim : 1
    const x2 = node.originProj.sx + (node.proj.sx - node.originProj.sx) * progress
    const y2 = node.originProj.sy + (node.proj.sy - node.originProj.sy) * progress
    ctx.save()
    ctx.strokeStyle = color
    ctx.globalAlpha = alpha
    ctx.lineWidth = 0.9
    ctx.beginPath()
    ctx.moveTo(node.originProj.sx, node.originProj.sy)
    ctx.lineTo(x2, y2)
    ctx.stroke()
    ctx.restore()

    const nodeAlpha = node.isFocused ? cam.focusAnim : 0.55
    ctx.save()
    ctx.globalAlpha = nodeAlpha
    ctx.fillStyle = node.isFocused ? '#FFFFFF' : color
    ctx.shadowColor = color
    ctx.shadowBlur = node.isFocused ? 10 : 5
    ctx.beginPath()
    ctx.arc(node.proj.sx, node.proj.sy, node.isFocused ? 4 : 2.5, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()

    if (node.entry.id === selectedId) {
      ctx.save()
      ctx.strokeStyle = 'rgba(245, 179, 74, 0.9)'
      ctx.lineWidth = 1.2
      ctx.beginPath()
      ctx.arc(node.proj.sx, node.proj.sy, 7, 0, Math.PI * 2)
      ctx.stroke()
      ctx.restore()
    }

    if (node.isFocused) {
      const dxl = node.proj.sx - node.originProj.sx
      const dyl = node.proj.sy - node.originProj.sy
      const dl = Math.hypot(dxl, dyl) || 1
      focusLabels.push({
        x: node.proj.sx + (dxl / dl) * 21,
        y: node.proj.sy + (dyl / dl) * 21,
        text: node.entry.title,
        color: node.entry.id === selectedId ? '#FFE2B0' : '#E6EDF7',
        size: 10.5,
        weight: 500,
      })
      hitTargets.push({
        type: 'entry',
        id: node.entry.id,
        x: node.proj.sx,
        y: node.proj.sy,
        r: 18,
        entry: node.entry,
      })
    } else {
      hitTargets.push({
        type: 'entry',
        id: node.entry.id,
        x: node.proj.sx,
        y: node.proj.sy,
        r: 8,
        entry: node.entry,
      })
    }
  }

  // 原点 -> 交集节点的细线
  for (const iNode of interNodes) {
    for (const originItem of originsNow) {
      const origin = tagPositions[originItem.id]
      if (!origin) continue
      const tp = project3D(origin.x, origin.y, origin.z, w, h, camera)
      const isFocused = focused === originItem.id
      ctx.save()
      ctx.strokeStyle = colorOf(originItem.id)
      ctx.globalAlpha = isFocused ? 0.3 : 0.13
      ctx.lineWidth = isFocused ? 1.2 : 0.9
      ctx.beginPath()
      ctx.moveTo(tp.sx, tp.sy)
      ctx.lineTo(iNode.proj.sx, iNode.proj.sy)
      ctx.stroke()
      ctx.restore()
    }
  }

  // 标签 / 体裁原点（发光球 + 薄环）
  originsNow.forEach((originItem) => {
    const origin = tagPositions[originItem.id]
    if (!origin) return
    const color = colorOf(originItem.id)
    const tp = project3D(origin.x, origin.y, origin.z, w, h, camera)
    const isFocused = focused === originItem.id
    const scale = Math.min(1.25, Math.max(0.85, tp.scale))
    const orbR = (isFocused ? 12 : 9) * scale

    ctx.save()
    const halo = ctx.createRadialGradient(tp.sx, tp.sy, orbR * 0.4, tp.sx, tp.sy, orbR * 4.2)
    halo.addColorStop(0, color + (isFocused ? '66' : '44'))
    halo.addColorStop(1, color + '00')
    ctx.fillStyle = halo
    ctx.beginPath()
    ctx.arc(tp.sx, tp.sy, orbR * 4.2, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()

    ctx.save()
    ctx.strokeStyle = color
    ctx.globalAlpha = isFocused ? 0.55 : 0.22
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.arc(tp.sx, tp.sy, orbR + (isFocused ? 9 : 6), 0, Math.PI * 2)
    ctx.stroke()
    ctx.restore()

    ctx.save()
    ctx.shadowColor = color
    ctx.shadowBlur = isFocused ? 24 : 16
    ctx.fillStyle = color
    ctx.beginPath()
    ctx.arc(tp.sx, tp.sy, orbR, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()

    drawText(
      ctx,
      originItem.name,
      tp.sx,
      tp.sy + orbR + 16,
      isFocused ? '#FFFFFF' : '#D9E6F7',
      12.5,
      600,
    )
    hitTargets.push({ type: 'origin', id: originItem.id, x: tp.sx, y: tp.sy, r: orbR + 12 })
  })

  // 交集节点
  for (const iNode of interNodes) {
    const isSel = iNode.entry.id === selectedId
    ctx.save()
    ctx.shadowColor = '#F5B34A'
    ctx.shadowBlur = isSel ? 22 : 14
    ctx.fillStyle = isSel ? '#FFD08A' : '#F5B34A'
    ctx.beginPath()
    ctx.arc(iNode.proj.sx, iNode.proj.sy, isSel ? 7 : 5.4, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()

    const labelBelow = intersections.value.length > 1 && iNode.idx % 2 === 1
    drawText(
      ctx,
      iNode.entry.title,
      iNode.proj.sx,
      iNode.proj.sy + (labelBelow ? 17 : -16),
      isSel ? '#FFE2B0' : '#E6EDF7',
      11.5,
      isSel ? 650 : 500,
    )
    hitTargets.push({
      type: 'entry',
      id: iNode.entry.id,
      x: iNode.proj.sx,
      y: iNode.proj.sy,
      r: 20,
      entry: iNode.entry,
    })
  }

  drawCollisionLabels(ctx, focusLabels, w, h, cam.focusAnim)
}

function findTarget(clientX: number, clientY: number): HitTarget | null {
  const canvas = canvasRef.value
  if (!canvas) {
    return null
  }
  const rect = canvas.getBoundingClientRect()
  const mx = clientX - rect.left
  const my = clientY - rect.top
  for (let i = hitTargets.length - 1; i >= 0; i -= 1) {
    const target = hitTargets[i]
    if (Math.hypot(mx - target.x, my - target.y) <= target.r) {
      return target
    }
  }
  return null
}

function onPointerDown(ev: PointerEvent): void {
  const canvas = canvasRef.value
  if (!canvas) return
  cam.dragging = true
  cam.dragMoved = false
  cam.lastX = ev.clientX
  cam.lastY = ev.clientY
  viewTarget = null // 用户拖动时接管视角
  try {
    canvas.setPointerCapture(ev.pointerId)
  } catch {
    // 某些环境下不支持 pointer capture，忽略即可
  }
  canvas.style.cursor = 'grabbing'
}

function onPointerMove(ev: PointerEvent): void {
  const canvas = canvasRef.value
  if (!canvas) return
  if (cam.dragging) {
    const dx = ev.clientX - cam.lastX
    const dy = ev.clientY - cam.lastY
    if (Math.hypot(dx, dy) > 3) {
      cam.dragMoved = true
    }
    cam.yaw += dx * 0.008
    cam.pitch = Math.max(-0.75, Math.min(0.75, cam.pitch + dy * 0.008))
    cam.lastX = ev.clientX
    cam.lastY = ev.clientY
  } else {
    canvas.style.cursor = findTarget(ev.clientX, ev.clientY) ? 'pointer' : 'grab'
  }
}

function onPointerUp(ev: PointerEvent): void {
  const canvas = canvasRef.value
  if (!canvas || !cam.dragging) return
  cam.dragging = false
  canvas.style.cursor = 'grab'
  if (cam.dragMoved) {
    return
  }
  const target = findTarget(ev.clientX, ev.clientY)
  if (!target) {
    if (focusedOriginId.value !== null) {
      setFocusedOrigin(null)
    }
    return
  }
  if (target.type === 'origin') {
    setFocusedOrigin(focusedOriginId.value === target.id ? null : target.id)
  } else if (target.entry) {
    emit('select', target.entry)
  }
}

function onPointerCancel(): void {
  cam.dragging = false
  if (canvasRef.value) {
    canvasRef.value.style.cursor = 'grab'
  }
}

function onWheel(ev: WheelEvent): void {
  ev.preventDefault()
  cam.userZoom = Math.max(0.75, Math.min(1.6, cam.userZoom * (1 - ev.deltaY * 0.001)))
}

let boundCanvas: HTMLCanvasElement | null = null

function loop(now: number): void {
  drawMesh(now)
  if (!disposed) {
    rafId = requestAnimationFrame(loop)
  }
}

onMounted(() => {
  disposed = false
  boundCanvas = canvasRef.value
  if (boundCanvas) {
    boundCanvas.addEventListener('pointerdown', onPointerDown)
    boundCanvas.addEventListener('pointermove', onPointerMove)
    boundCanvas.addEventListener('pointerup', onPointerUp)
    boundCanvas.addEventListener('pointercancel', onPointerCancel)
    boundCanvas.addEventListener('wheel', onWheel, { passive: false })
  }
  rafId = requestAnimationFrame(loop)
})

onBeforeUnmount(() => {
  disposed = true
  loadSeq += 1
  cancelAnimationFrame(rafId)
  if (boundCanvas) {
    boundCanvas.removeEventListener('pointerdown', onPointerDown)
    boundCanvas.removeEventListener('pointermove', onPointerMove)
    boundCanvas.removeEventListener('pointerup', onPointerUp)
    boundCanvas.removeEventListener('pointercancel', onPointerCancel)
    boundCanvas.removeEventListener('wheel', onWheel)
    boundCanvas = null
  }
})
</script>

<template>
  <section class="star-mesh" aria-label="多标签立体星图">
    <canvas
      ref="canvasRef"
      class="mesh-canvas"
      aria-label="立体星图：点击原点放大，拖动旋转，滚轮缩放"
    />

    <div v-if="!hasOrigins" class="overlay empty">
      <p class="empty-title">请先选择标签或体裁</p>
      <p class="empty-sub">
        星图以所选标签或体裁为原点，展示全部匹配（交集）与局部关联的条目。
      </p>
    </div>

    <div v-else-if="errorMessage" class="overlay error">
      <p>{{ errorMessage }}</p>
      <button class="overlay-btn" type="button" @click="load">重试</button>
    </div>

    <div v-else-if="showLoading" class="overlay loading">
      正在构建星图…
    </div>

    <div v-else-if="showEmptyResult" class="overlay empty">
      <p class="empty-title">当前条件下没有匹配的条目</p>
      <p class="empty-sub">试试在左侧减少标签或体裁，或放宽搜索与评分筛选。</p>
    </div>

    <template v-if="hasOrigins && !errorMessage && hasData">
      <div class="hud-top">
        <span class="stat">交集 <b>{{ intersections.length }}</b></span>
        <span class="stat">局部 <b>{{ partials.length }}</b></span>
        <span v-if="truncated" class="stat warn">每个标签/体裁仅显示前 {{ PAGE_SIZE }} 条</span>
      </div>
      <button
        v-if="focusedOriginId !== null"
        class="reset-btn"
        type="button"
        @click="resetFocus"
      >
        还原全景
      </button>
      <div class="hud-bottom">
        <div class="legend">
          <span class="lg"><i style="color: #f5b34a; background: #f5b34a" />交集节点：符合全部所选条件（可点击）</span>
          <span class="lg"><i style="color: #38bdf8; background: #38bdf8" />外圈光点：仅命中部分条件（放大后显示名字）</span>
          <span class="lg"><i style="color: #a78bfa; background: #a78bfa" />标签 / 体裁原点：点击局部放大</span>
        </div>
        <span class="mesh-hint">
          {{
            focusedOriginId !== null
              ? '已局部放大：再点原点或「还原全景」返回'
              : '点击原点局部放大 · 拖动旋转 · 滚轮缩放'
          }}
        </span>
      </div>
    </template>
  </section>
</template>

<style scoped>
.star-mesh {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  border: 1px solid rgb(148 163 184 / 18%);
  border-radius: 14px;
  background: #05070f;
  color: #e6edf7;
}

.mesh-canvas {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
  cursor: grab;
  touch-action: none;
}

.mesh-canvas:active {
  cursor: grabbing;
}

.overlay {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 24px;
  text-align: center;
  background: rgb(5 7 15 / 78%);
  color: #dce8f8;
  font-size: 13px;
}

.overlay.loading {
  pointer-events: none;
}

.empty-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}

.empty-sub {
  margin: 0;
  max-width: 420px;
  color: #8ea0bd;
  font-size: 12px;
  line-height: 1.7;
}

.overlay-btn {
  padding: 6px 14px;
  border: 1px solid rgb(148 163 184 / 30%);
  border-radius: 9px;
  background: rgb(148 163 184 / 8%);
  color: #dce8f8;
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
}

.hud-top {
  position: absolute;
  top: 14px;
  left: 16px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  pointer-events: none;
  font-size: 11px;
  color: #8ea0bd;
}

.stat {
  padding: 3px 9px;
  border: 1px solid rgb(148 163 184 / 20%);
  border-radius: 999px;
  background: rgb(5 10 22 / 70%);
}

.stat b {
  color: #e6edf7;
  font-weight: 600;
}

.stat.warn {
  color: #f5c97a;
  border-color: rgb(245 197 122 / 30%);
}

.reset-btn {
  position: absolute;
  top: 12px;
  right: 16px;
  padding: 5px 11px;
  border: 1px solid rgb(148 163 184 / 30%);
  border-radius: 9px;
  background: rgb(5 10 22 / 82%);
  color: #dce8f8;
  font-family: inherit;
  font-size: 11px;
  cursor: pointer;
}

.reset-btn:hover {
  border-color: rgb(125 211 252 / 60%);
}

.hud-bottom {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 18px 14px;
  pointer-events: none;
  font-size: 10.5px;
  color: #8ea0bd;
  background: linear-gradient(to top, rgb(4 7 16 / 94%), rgb(4 7 16 / 0%));
}

.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.lg {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.lg i {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  box-shadow: 0 0 8px currentColor;
}

.mesh-hint {
  color: #93cff6;
}
</style>
