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

import { listEntries, listEntryTags } from '../api/client'
import { entryTypeLabel } from '../constants/labels'
import type { Entry, EntryTag, EntryType, TagRef } from '../types/api'
import { describeApiError } from '../utils/error'

const props = defineProps<{
  selectedTags: TagRef[]
  tagRefs: TagRef[]
  keyword: string
  types: EntryType[]
  ratingMin: number | null
  refreshToken: number
}>()

const emit = defineEmits<{
  (e: 'show-detail', entry: Entry): void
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

interface DrillTagNeighbor {
  tag: TagRef
  rating: number | null
}

type DrillState =
  | { kind: 'entry'; entry: Entry; tags: DrillTagNeighbor[] }
  | { kind: 'tag'; tag: TagRef; entries: Entry[] }

interface HitTarget {
  type: 'origin' | 'reveal-tag' | 'entry'
  id: number
  x: number
  y: number
  r: number
  entry?: Entry
  tag?: TagRef
  /** 外圈条目命中的原点：多标签命中的条目会画在多条原点外圈，记住点的是哪一个 */
  originId?: number
}

interface FocusLabel {
  x: number
  y: number
  text: string
  color: string
  size: number
  weight: number
  /** 条目名称：在文字外绘制一圈圆角边框 */
  boxed?: boolean
  /** 条目名称：当前选中的条目标启用暖金色实心胶囊 */
  selected?: boolean
  /** 可选透明度；不填时沿用本次绘制的统一 alpha（聚焦动画用） */
  alpha?: number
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
const activeEntry = ref<Entry | null>(null)
const expandedEntryId = ref<number | null>(null)
const expandedOriginId = ref<number | null>(null)
const revealTags = ref<TagRef[]>([])
const revealLoading = ref(false)
const revealError = ref('')
const drill = ref<DrillState | null>(null)
const drillLoading = ref(false)
const drillError = ref('')
const drillTruncated = ref(false)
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
let revealSeq = 0
let drillSeq = 0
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
const detailEntry = computed<Entry | null>(() => {
  if (drill.value) {
    return drill.value.kind === 'entry' ? drill.value.entry : null
  }
  return activeEntry.value
})
const isInitialView = computed(
  () =>
    focusedOriginId.value === null &&
    activeEntry.value === null &&
    expandedEntryId.value === null &&
    drill.value === null,
)
const drillEmptyNote = computed(() => {
  const current = drill.value
  if (!current) {
    if (
      activeEntry.value &&
      expandedEntryId.value !== null &&
      !revealLoading.value &&
      revealTags.value.length === 0
    ) {
      return '这个条目没有其它标签'
    }
    return ''
  }
  if (current.kind === 'entry' && current.tags.length === 0) return '这个条目还没有标签'
  if (current.kind === 'tag' && current.entries.length === 0) {
    return '当前条件下没有含这个标签的条目'
  }
  return ''
})
const drillKindLabel = computed(() =>
  drill.value?.kind === 'entry' ? '条目视图' : '标签视图',
)
const drillCountLabel = computed(() => {
  const current = drill.value
  if (!current) return ''
  return current.kind === 'entry'
    ? `连接 ${current.tags.length} 个标签`
    : `连接 ${current.entries.length} 个条目`
})
const drillHint = computed(() =>
  drill.value?.kind === 'entry'
    ? '点击标签 → 该标签的全部条目'
    : '点击条目 → 该条目的全部标签',
)
const overviewHint = computed(() => {
  if (focusedOriginId.value !== null) return '已局部放大：再点原点或「返回初始视角」返回'
  if (expandedEntryId.value !== null && activeEntry.value) {
    return `已展开「${activeEntry.value.title}」的其它标签，点击新标签进入标签视图`
  }
  if (activeEntry.value) return '点击「查看详情」查看条目；点击外圈条目展开其它标签'
  return '点击原点局部放大 · 拖动旋转 · 滚轮缩放'
})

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
    reconcileOverviewState()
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

function clearRevealState(): void {
  activeEntry.value = null
  expandedEntryId.value = null
  expandedOriginId.value = null
  revealTags.value = []
  revealError.value = ''
  revealLoading.value = false
  revealSeq += 1
}

function clearInteractionState(): void {
  focusedOriginId.value = null
  clearRevealState()
  drill.value = null
  drillError.value = ''
  drillLoading.value = false
  drillTruncated.value = false
  drillSeq += 1
  viewTarget = null
}

function returnToInitial(): void {
  clearInteractionState()
  viewTarget = { yaw: 0.35, pitch: 0.18 }
  cam.userZoom = 1
  cam.zoomProgress = 0
  cam.focusAnim = 0
}

function focusDrillCamera(): void {
  focusedOriginId.value = null
  viewTarget = { yaw: Math.round(cam.yaw / Math.PI) * Math.PI, pitch: 0.02 }
  cam.userZoom = 1
  cam.zoomProgress = 0
  cam.focusAnim = 0
}

function reconcileOverviewState(): void {
  if (drill.value) return
  const active = activeEntry.value
  if (!active) return
  const stillIntersection = intersections.value.some((entry) => entry.id === active.id)
  const partial = partials.value.find((item) => item.entry.id === active.id)
  if (!stillIntersection && !partial) {
    clearRevealState()
    return
  }
  if (expandedEntryId.value !== null) {
    const outerPartial = props.selectedTags.length > 0 && partial !== undefined
    const anchorStillValid =
      expandedOriginId.value === null ||
      partial?.matchedOriginIds.includes(expandedOriginId.value) === true
    if (!outerPartial || !anchorStillValid || expandedEntryId.value !== active.id) {
      expandedEntryId.value = null
      expandedOriginId.value = null
      revealTags.value = []
      revealError.value = ''
      revealLoading.value = false
      revealSeq += 1
    }
  }
}

function tagRefForEntryTag(entryTag: EntryTag, index: number): TagRef {
  const known = props.tagRefs.find((tag) => tag.id === entryTag.tag_id)
  if (known) return known
  return {
    id: entryTag.tag_id,
    category_id: entryTag.category_id,
    name: entryTag.tag_name,
    color: FALLBACK_COLORS[index % FALLBACK_COLORS.length],
  }
}

async function loadRevealTags(entry: Entry): Promise<void> {
  const seq = ++revealSeq
  revealLoading.value = true
  revealError.value = ''
  try {
    const tags = await listEntryTags(entry.id)
    if (seq !== revealSeq || disposed) return
    if (activeEntry.value?.id !== entry.id || expandedEntryId.value !== entry.id) return
    const selected = new Set(props.selectedTags.map((tag) => tag.id))
    const extras: TagRef[] = []
    for (const [index, item] of tags.entries()) {
      if (selected.has(item.tag_id)) continue
      extras.push(tagRefForEntryTag(item, index))
    }
    revealTags.value = extras
  } catch (error) {
    if (seq !== revealSeq || disposed) return
    revealError.value = describeApiError(error, '无法展开其它标签')
  } finally {
    if (seq === revealSeq) {
      revealLoading.value = false
    }
  }
}

async function openTagView(tag: TagRef, resetView = true): Promise<void> {
  const seq = ++drillSeq
  drillError.value = ''
  drillLoading.value = true
  drillTruncated.value = false
  try {
    const page = await listEntries({
      q: props.keyword || undefined,
      type: props.types.length > 0 ? [...props.types] : undefined,
      tag_id: [tag.id],
      rating_min: props.ratingMin ?? undefined,
      sort: 'updated_desc',
      page: 1,
      page_size: PAGE_SIZE,
    })
    if (seq !== drillSeq || disposed) return
    drill.value = { kind: 'tag', tag, entries: page.items }
    drillTruncated.value = page.total > page.items.length
    if (resetView) focusDrillCamera()
  } catch (error) {
    if (seq !== drillSeq || disposed) return
    drillError.value = describeApiError(error, '无法展开标签')
  } finally {
    if (seq === drillSeq) {
      drillLoading.value = false
    }
  }
}

async function openEntryView(entry: Entry, resetView = true): Promise<void> {
  const seq = ++drillSeq
  drillError.value = ''
  drillLoading.value = true
  drillTruncated.value = false
  try {
    const tags = await listEntryTags(entry.id)
    if (seq !== drillSeq || disposed) return
    drill.value = {
      kind: 'entry',
      entry,
      tags: tags.map((tag, index) => ({
        tag: tagRefForEntryTag(tag, index),
        rating: tag.rating,
      })),
    }
    if (resetView) focusDrillCamera()
  } catch (error) {
    if (seq !== drillSeq || disposed) return
    drillError.value = describeApiError(error, '无法展开条目')
  } finally {
    if (seq === drillSeq) {
      drillLoading.value = false
    }
  }
}

async function refreshDrill(): Promise<void> {
  const current = drill.value
  if (!current) return
  if (current.kind === 'entry') {
    await openEntryView(current.entry, false)
  } else {
    await openTagView(current.tag, false)
  }
}

function startTagView(tag: TagRef): void {
  clearRevealState()
  if (focusedOriginId.value !== null) {
    setFocusedOrigin(null)
  }
  drillError.value = ''
  void openTagView(tag)
}

function startEntryView(entry: Entry): void {
  clearRevealState()
  drillError.value = ''
  void openEntryView(entry)
}

function handleOverviewEntryClick(entry: Entry, originId: number | null = null): void {
  if (focusedOriginId.value !== null) {
    setFocusedOrigin(null)
  }
  if (expandedEntryId.value === entry.id) {
    clearRevealState()
    return
  }
  const partial = partials.value.find((item) => item.entry.id === entry.id)
  // 外圈条目可能是只命中一个原点的「单标签条目」，也可能同时命中多个原点但
  // 没命中全部原点（仍属于局部条目）。两类都应能原地展开其它标签并进入钻取。
  const outerPartial = props.selectedTags.length > 0 && partial !== undefined
  if (outerPartial) {
    clearRevealState()
    activeEntry.value = entry
    expandedEntryId.value = entry.id
    expandedOriginId.value = originId ?? partial.matchedOriginIds[0] ?? null
    void loadRevealTags(entry)
    return
  }
  const wasActive = activeEntry.value?.id === entry.id
  clearRevealState()
  activeEntry.value = wasActive ? null : entry
}

function handleOverviewOriginClick(originId: number): void {
  const next = focusedOriginId.value === originId ? null : originId
  if (next !== null) {
    clearRevealState()
  }
  setFocusedOrigin(next)
}

function showDetail(): void {
  if (detailEntry.value) {
    emit('show-detail', detailEntry.value)
  }
}

watch(
  () =>
    [
      props.selectedTags.map((tag) => tag.id).join(','),
      props.keyword,
      props.types.join(','),
      props.ratingMin ?? '',
    ].join('|'),
  () => {
    clearInteractionState()
    void load()
  },
  { immediate: true },
)

watch(
  () => props.refreshToken,
  () => {
    void load()
    if (drill.value) {
      void refreshDrill()
    } else if (activeEntry.value && expandedEntryId.value !== null) {
      void loadRevealTags(activeEntry.value)
    }
  },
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

const LABEL_FONT = '"Inter", "Segoe UI", "Microsoft YaHei", sans-serif'
const LABEL_BOX_PAD_X = 9
const LABEL_BOX_PAD_Y = 5
const LABEL_BOX_RADIUS = 999
const ENTRY_LABEL_BORDER = '#F5B34A'

function roundedRectPath(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number): void {
  const radius = Math.min(r, w / 2, h / 2)
  ctx.beginPath()
  ctx.moveTo(x + radius, y)
  ctx.arcTo(x + w, y, x + w, y + h, radius)
  ctx.arcTo(x + w, y + h, x, y + h, radius)
  ctx.arcTo(x, y + h, x, y, radius)
  ctx.arcTo(x, y, x + w, y, radius)
  ctx.closePath()
}

function drawText(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  color: string,
  size = 11.5,
  weight = 500,
  boxed = false,
  alpha = 1,
  selected = false,
): void {
  ctx.save()
  ctx.font = `${weight} ${size}px ${LABEL_FONT}`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.globalAlpha = alpha
  if (boxed) {
    const textWidth = ctx.measureText(text).width
    roundedRectPath(
      ctx,
      x - textWidth / 2 - LABEL_BOX_PAD_X,
      y - size / 2 - LABEL_BOX_PAD_Y,
      textWidth + LABEL_BOX_PAD_X * 2,
      size + LABEL_BOX_PAD_Y * 2,
      LABEL_BOX_RADIUS,
    )
    if (selected) {
      // 参考最初版星图的选中效果：暖金实心胶囊 + 深色文字，让当前条目一眼可见。
      const fill = ctx.createLinearGradient(x, y - size / 2 - LABEL_BOX_PAD_Y, x, y + size / 2 + LABEL_BOX_PAD_Y)
      fill.addColorStop(0, '#FFE6AE')
      fill.addColorStop(0.55, '#F5B34A')
      fill.addColorStop(1, '#E99A35')
      ctx.shadowColor = 'rgba(245, 179, 74, 0.5)'
      ctx.shadowBlur = 12
      ctx.fillStyle = fill
      ctx.fill()
      ctx.shadowBlur = 0
      ctx.globalAlpha = alpha * 0.95
      ctx.strokeStyle = '#FFF1CC'
      ctx.lineWidth = 1.2
      ctx.stroke()
      ctx.globalAlpha = alpha
    } else {
      ctx.fillStyle = 'rgba(5, 10, 22, 0.9)'
      ctx.fill()
      // 条目统一用暖金描边，和星图里的条目节点一致；标签名仍不加框。
      ctx.globalAlpha = alpha * 0.86
      ctx.strokeStyle = ENTRY_LABEL_BORDER
      ctx.lineWidth = 1.25
      ctx.stroke()
      ctx.globalAlpha = alpha
    }
  }
  ctx.shadowColor = selected ? 'rgba(0, 0, 0, 0)' : 'rgba(0, 0, 0, 0.85)'
  ctx.shadowBlur = selected ? 0 : boxed ? 4 : 8
  ctx.fillStyle = selected ? '#1D150A' : color
  ctx.fillText(text, x, y)
  ctx.restore()
}

/** 给带边框的条目名留出足够的半径距离，避免暗色底框压住节点本身。 */
function boxedLabelOffset(
  ctx: CanvasRenderingContext2D,
  text: string,
  size: number,
  baseOffset: number,
  ux: number,
  uy: number,
): number {
  ctx.save()
  ctx.font = `500 ${size}px ${LABEL_FONT}`
  const textWidth = ctx.measureText(text).width
  ctx.restore()
  const halfWidth = textWidth / 2 + LABEL_BOX_PAD_X
  const halfHeight = size / 2 + LABEL_BOX_PAD_Y
  const support = Math.abs(ux) * halfWidth + Math.abs(uy) * halfHeight
  return Math.max(baseOffset, support + 14)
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
    ctx.font = `${label.weight} ${label.size}px ${LABEL_FONT}`
    const textWidth = ctx.measureText(label.text).width
    const boxed = label.boxed === true
    const effectiveAlpha = label.alpha ?? alpha
    const halfWidth = textWidth / 2 + (boxed ? LABEL_BOX_PAD_X : 0)
    const halfHeight = boxed ? label.size / 2 + LABEL_BOX_PAD_Y : 8
    const step = boxed ? Math.max(24, halfHeight * 2 + 4) : 16
    let x = Math.max(halfWidth + 12, Math.min(w - halfWidth - 12, label.x))
    let y = Math.max(halfHeight + 6, Math.min(h - halfHeight - 10, label.y))
    for (let iter = 0; iter < 10; iter += 1) {
      const box = {
        x1: x - halfWidth - 4,
        x2: x + halfWidth + 4,
        y1: y - halfHeight,
        y2: y + halfHeight,
      }
      const hit = placed.some(
        (p) => !(box.x2 < p.x1 || box.x1 > p.x2 || box.y2 < p.y1 || box.y1 > p.y2),
      )
      if (!hit) {
        break
      }
      y += step
      if (y > h - halfHeight - 10) {
        y = Math.max(halfHeight + 6, label.y - step * (iter + 1))
      }
    }
    placed.push({
      x1: x - halfWidth - 4,
      x2: x + halfWidth + 4,
      y1: y - halfHeight,
      y2: y + halfHeight,
    })
    drawText(ctx, label.text, x, y, label.color, label.size, label.weight, boxed, effectiveAlpha, label.selected === true)
    ctx.restore()
  }
}

function paintTagNode(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  color: string,
  orbR: number,
  emphasis = false,
): void {
  ctx.save()
  const halo = ctx.createRadialGradient(x, y, orbR * 0.4, x, y, orbR * 4.2)
  halo.addColorStop(0, color + (emphasis ? '66' : '44'))
  halo.addColorStop(1, color + '00')
  ctx.fillStyle = halo
  ctx.beginPath()
  ctx.arc(x, y, orbR * 4.2, 0, Math.PI * 2)
  ctx.fill()
  ctx.restore()

  ctx.save()
  ctx.strokeStyle = color
  ctx.globalAlpha = emphasis ? 0.55 : 0.22
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.arc(x, y, orbR + (emphasis ? 9 : 6), 0, Math.PI * 2)
  ctx.stroke()
  ctx.restore()

  ctx.save()
  ctx.shadowColor = color
  ctx.shadowBlur = emphasis ? 24 : 16
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.arc(x, y, orbR, 0, Math.PI * 2)
  ctx.fill()
  ctx.restore()
}

function paintEntryGlow(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  r: number,
  selected = false,
): void {
  ctx.save()
  ctx.shadowColor = '#F5B34A'
  ctx.shadowBlur = selected ? 22 : 14
  ctx.fillStyle = selected ? '#FFD08A' : '#F5B34A'
  ctx.beginPath()
  ctx.arc(x, y, r, 0, Math.PI * 2)
  ctx.fill()
  ctx.restore()
}

function cycleRadii(w: number, h: number): { rx: number; ry: number } {
  const unit = 560 / 520
  return {
    rx: Math.max(70, Math.min((w * 0.28) / unit, 360)),
    ry: Math.max(70, Math.min((h * 0.28) / unit, 360)),
  }
}

function layoutCycle(
  count: number,
  w: number,
  h: number,
): { x: number; y: number; z: number }[] {
  if (count <= 0) return []
  const { rx, ry } = cycleRadii(w, h)
  const rings = count <= 12 ? 1 : Math.min(4, Math.ceil(count / 12))
  const perRing = Math.ceil(count / rings)
  const positions: { x: number; y: number; z: number }[] = []
  for (let i = 0; i < count; i += 1) {
    const ring = Math.min(rings - 1, Math.floor(i / perRing))
    const start = ring * perRing
    const ringCount = Math.min(perRing, count - start)
    const angle = -Math.PI / 2 + ((i - start) / ringCount) * Math.PI * 2
    const factor = rings === 1 ? 1 : 0.6 + (0.4 * ring) / (rings - 1)
    positions.push({
      x: Math.cos(angle) * rx * factor,
      y: Math.sin(angle) * ry * factor,
      z: 0,
    })
  }
  return positions
}

function drawDrillScene(
  ctx: CanvasRenderingContext2D,
  state: DrillState,
  w: number,
  h: number,
): void {
  const camera = { x: 0, y: 0, z: 0, scale: cam.userZoom }
  const center = project3D(0, 0, 0, w, h, camera)
  const scale = Math.min(1.25, Math.max(0.85, center.scale))
  const neighbors = state.kind === 'entry' ? state.tags : state.entries
  const positions = layoutCycle(neighbors.length, w, h)

  // 淡轨道圈
  const radii = cycleRadii(w, h)
  ctx.save()
  ctx.strokeStyle = 'rgba(148, 197, 255, 0.065)'
  ctx.lineWidth = 1
  for (const factor of [0.58, 1]) {
    ctx.beginPath()
    for (let a = 0; a <= 72; a += 1) {
      const theta = (a / 72) * Math.PI * 2
      const p = project3D(
        Math.cos(theta) * radii.rx * factor,
        Math.sin(theta) * radii.ry * factor,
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

  const labels: FocusLabel[] = []
  if (state.kind === 'entry') {
    const centerColor = '#F5B34A'
    state.tags.forEach((item, index) => {
      const p = positions[index]
      if (!p) return
      const proj = project3D(p.x, p.y, p.z, w, h, camera)
      const color = item.tag.color || FALLBACK_COLORS[index % FALLBACK_COLORS.length]
      ctx.save()
      ctx.strokeStyle = color
      ctx.globalAlpha = 0.4
      ctx.lineWidth = 1.05
      ctx.beginPath()
      ctx.moveTo(center.sx, center.sy)
      ctx.lineTo(proj.sx, proj.sy)
      ctx.stroke()
      ctx.restore()
    })
    state.tags.forEach((item, index) => {
      const p = positions[index]
      if (!p) return
      const proj = project3D(p.x, p.y, p.z, w, h, camera)
      const color = item.tag.color || FALLBACK_COLORS[index % FALLBACK_COLORS.length]
      paintTagNode(ctx, proj.sx, proj.sy, color, 9 * scale)
      const dx = proj.sx - center.sx
      const dy = proj.sy - center.sy
      const len = Math.hypot(dx, dy) || 1
      const score = item.rating === null ? '' : ` · ${item.rating} 分`
      labels.push({
        x: proj.sx + (dx / len) * 24,
        y: proj.sy + (dy / len) * 24,
        text: `${item.tag.name}${score}`,
        color: '#E6EDF7',
        size: 11.2,
        weight: 500,
      })
      hitTargets.push({
        type: 'origin',
        id: item.tag.id,
        x: proj.sx,
        y: proj.sy,
        r: 9 * scale + 12,
        tag: item.tag,
      })
    })
    paintEntryGlow(ctx, center.sx, center.sy, 10.5 * scale, true)
    labels.unshift({
      x: center.sx,
      y: center.sy + 36,
      text: state.entry.title,
      color: '#FFFFFF',
      size: 14,
      weight: 650,
      boxed: true,
      selected: true,
    })
  } else {
    const centerColor = state.tag.color || FALLBACK_COLORS[0]
    state.entries.forEach((entry, index) => {
      const p = positions[index]
      if (!p) return
      const proj = project3D(p.x, p.y, p.z, w, h, camera)
      ctx.save()
      ctx.strokeStyle = centerColor
      ctx.globalAlpha = 0.33
      ctx.lineWidth = 1
      ctx.beginPath()
      ctx.moveTo(center.sx, center.sy)
      ctx.lineTo(proj.sx, proj.sy)
      ctx.stroke()
      ctx.restore()
    })
    state.entries.forEach((entry, index) => {
      const p = positions[index]
      if (!p) return
      const proj = project3D(p.x, p.y, p.z, w, h, camera)
      paintEntryGlow(ctx, proj.sx, proj.sy, 5.8 * scale)
      const dx = proj.sx - center.sx
      const dy = proj.sy - center.sy
      const len = Math.hypot(dx, dy) || 1
      const ux = dx / len
      const uy = dy / len
      const labelOffset = boxedLabelOffset(ctx, entry.title, 11.2, 24, ux, uy)
      labels.push({
        x: proj.sx + ux * labelOffset,
        y: proj.sy + uy * labelOffset,
        text: entry.title,
        color: '#E6EDF7',
        size: 11.2,
        weight: 500,
        boxed: true,
      })
      hitTargets.push({
        type: 'entry',
        id: entry.id,
        x: proj.sx,
        y: proj.sy,
        r: 18,
        entry,
      })
    })
    paintTagNode(ctx, center.sx, center.sy, centerColor, 13 * scale, true)
    labels.unshift({
      x: center.sx,
      y: center.sy + 38,
      text: state.tag.name,
      color: '#FFFFFF',
      size: 15,
      weight: 650,
    })
  }

  drawCollisionLabels(ctx, labels, w, h, 1)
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
  const focused = focusedOriginId.value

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
  } else if (
    !cam.dragging &&
    focused === null &&
    drill.value === null &&
    activeEntry.value === null &&
    expandedEntryId.value === null
  ) {
    cam.yaw += dt * 0.009
  }

  const originsNow = origins.value
  const activeEntryId = activeEntry.value?.id ?? null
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

  if (drill.value) {
    hitTargets = []
    drawDrillScene(ctx, drill.value, w, h)
    return
  }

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
          originId: node.tid,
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

    if (node.entry.id === activeEntryId) {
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
      const ux = dxl / dl
      const uy = dyl / dl
      const labelOffset = boxedLabelOffset(ctx, node.entry.title, 10.5, 21, ux, uy)
      focusLabels.push({
        x: node.proj.sx + ux * labelOffset,
        y: node.proj.sy + uy * labelOffset,
        text: node.entry.title,
        color: node.entry.id === activeEntryId ? '#FFE2B0' : '#E6EDF7',
        size: 10.5,
        weight: 500,
        boxed: true,
        selected: node.entry.id === activeEntryId,
      })
      hitTargets.push({
        type: 'entry',
        id: node.entry.id,
        x: node.proj.sx,
        y: node.proj.sy,
        r: 18,
        entry: node.entry,
        originId: node.tid,
      })
    } else {
      hitTargets.push({
        type: 'entry',
        id: node.entry.id,
        x: node.proj.sx,
        y: node.proj.sy,
        r: 8,
        entry: node.entry,
        originId: node.tid,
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
  // 交集条目标题与其他条目名共用同一套碰撞布局，避免相邻的圆角边框互相压叠。
  const interLabels: FocusLabel[] = []
  for (const iNode of interNodes) {
    const isSel = iNode.entry.id === activeEntryId
    ctx.save()
    ctx.shadowColor = '#F5B34A'
    ctx.shadowBlur = isSel ? 22 : 14
    ctx.fillStyle = isSel ? '#FFD08A' : '#F5B34A'
    ctx.beginPath()
    ctx.arc(iNode.proj.sx, iNode.proj.sy, isSel ? 7 : 5.4, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()

    const labelBelow = intersections.value.length > 1 && iNode.idx % 2 === 1
    interLabels.push({
      x: iNode.proj.sx,
      y: iNode.proj.sy + (labelBelow ? 26 : -25),
      text: iNode.entry.title,
      color: isSel ? '#FFE2B0' : '#E6EDF7',
      size: 11.5,
      weight: isSel ? 650 : 500,
      boxed: true,
      selected: isSel,
      alpha: 1,
    })
    hitTargets.push({
      type: 'entry',
      id: iNode.entry.id,
      x: iNode.proj.sx,
      y: iNode.proj.sy,
      r: 20,
      entry: iNode.entry,
    })
  }

  // 初始星图里点开单标签外圈条目后，在它旁边展开该条目的其它标签
  const revealLabels: FocusLabel[] = []
  if (expandedEntryId.value !== null && activeEntry.value) {
    const active = activeEntry.value
    const activeTarget =
      hitTargets.find(
        (target) =>
          target.type === 'entry' &&
          target.id === active.id &&
          (expandedOriginId.value === null || target.originId === expandedOriginId.value),
      ) ??
      hitTargets.find((target) => target.type === 'entry' && target.id === active.id)
    if (activeTarget) {
      paintEntryGlow(ctx, activeTarget.x, activeTarget.y, 6.2, true)
      revealLabels.push({
        x: activeTarget.x,
        y: activeTarget.y + 30,
        text: active.title,
        color: '#FFE2B0',
        size: 12,
        weight: 650,
        boxed: true,
        selected: true,
      })

      const count = revealTags.value.length
      if (count > 0) {
        const baseAngle = Math.atan2(activeTarget.y - h / 2, activeTarget.x - w / 2)
        const step = count > 1 ? Math.min(0.62, 1.35 / (count - 1)) : 0
        const radius = 86
        revealTags.value.forEach((tag, index) => {
          const offset = count > 1 ? (index - (count - 1) / 2) * step : 0
          const angle = baseAngle + offset
          const x = Math.max(70, Math.min(w - 70, activeTarget.x + Math.cos(angle) * radius))
          const y = Math.max(74, Math.min(h - 84, activeTarget.y + Math.sin(angle) * radius))
          const color = tag.color || FALLBACK_COLORS[index % FALLBACK_COLORS.length]
          ctx.save()
          ctx.strokeStyle = color
          ctx.globalAlpha = 0.62
          ctx.lineWidth = 1.2
          ctx.beginPath()
          ctx.moveTo(activeTarget.x, activeTarget.y)
          ctx.lineTo(x, y)
          ctx.stroke()
          ctx.restore()
          paintTagNode(ctx, x, y, color, 9)
          revealLabels.push({
            x,
            y: y + 26,
            text: tag.name,
            color: '#FFFFFF',
            size: 11.5,
            weight: 600,
          })
          hitTargets.push({
            type: 'reveal-tag',
            id: tag.id,
            x,
            y,
            r: 21,
            tag,
          })
        })
      }
    }
  }

  drawCollisionLabels(ctx, [...interLabels, ...focusLabels], w, h, cam.focusAnim)
  if (revealLabels.length > 0) {
    drawCollisionLabels(ctx, revealLabels, w, h, 1)
  }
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
  if (drill.value) {
    if (!target) return
    if (drill.value.kind === 'entry') {
      if (target.type === 'origin' && target.tag) {
        startTagView(target.tag)
      }
    } else if (drill.value.kind === 'tag' && target.entry) {
      startEntryView(target.entry)
    }
    return
  }
  if (!target) {
    if (focusedOriginId.value !== null) {
      setFocusedOrigin(null)
    }
    return
  }
  if (target.type === 'origin') {
    handleOverviewOriginClick(target.id)
  } else if (target.type === 'reveal-tag' && target.tag) {
    startTagView(target.tag)
  } else if (target.entry) {
    handleOverviewEntryClick(target.entry, target.originId ?? null)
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

    <div v-if="drillLoading" class="overlay loading">
      正在展开…
    </div>

    <div v-else-if="drillError" class="overlay error">
      <p>{{ drillError }}</p>
      <button class="overlay-btn" type="button" @click="returnToInitial">
        返回初始视角
      </button>
    </div>

    <template v-else-if="drill">
      <div class="hud-top">
        <span class="stat"><b>{{ drillKindLabel }}</b></span>
        <span class="stat">{{ drillCountLabel }}</span>
        <span v-if="drillTruncated" class="stat warn">仅显示前 {{ PAGE_SIZE }} 条</span>
        <button
          v-if="drill.kind === 'entry'"
          class="detail-btn"
          type="button"
          @click="showDetail"
        >
          查看详情
        </button>
      </div>
      <button class="reset-btn" type="button" @click="returnToInitial">返回初始视角</button>
      <div class="hud-bottom">
        <div class="legend">
          <span class="lg"><i style="color: #f5b34a; background: #f5b34a" />条目节点：{{ drill.kind === 'tag' ? '点击查看该条目的全部标签' : '当前条目' }}</span>
          <span class="lg"><i style="color: #38bdf8; background: #38bdf8" />标签节点：{{ drill.kind === 'entry' ? '点击查看该标签的全部条目' : '当前标签' }}</span>
        </div>
        <span class="mesh-hint">{{ drillHint }}</span>
      </div>
      <div v-if="drillEmptyNote" class="drill-note">{{ drillEmptyNote }}</div>
    </template>

    <template v-else>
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
          <span class="stat">初始星图</span>
          <span class="stat">交集 <b>{{ intersections.length }}</b></span>
          <span class="stat">局部 <b>{{ partials.length }}</b></span>
          <span v-if="expandedEntryId !== null && activeEntry" class="stat expanded">
            已展开：<b>{{ activeEntry.title }}</b>
          </span>
          <span v-else-if="activeEntry" class="stat">
            已选中：<b>{{ activeEntry.title }}</b>
          </span>
          <span v-if="revealLoading" class="stat">正在展开…</span>
          <span v-if="revealError" class="stat warn">{{ revealError }}</span>
          <span v-if="truncated" class="stat warn">每个标签/体裁仅显示前 {{ PAGE_SIZE }} 条</span>
          <button v-if="detailEntry" class="detail-btn" type="button" @click="showDetail">
            查看详情
          </button>
        </div>
        <button v-if="!isInitialView" class="reset-btn" type="button" @click="returnToInitial">
          返回初始视角
        </button>
        <div class="hud-bottom">
          <div class="legend">
            <span class="lg"><i style="color: #f5b34a; background: #f5b34a" />交集节点：符合全部所选条件（可点击）</span>
            <span class="lg"><i style="color: #38bdf8; background: #38bdf8" />外圈光点：仅命中部分条件（放大后显示名字）</span>
            <span class="lg"><i style="color: #a78bfa; background: #a78bfa" />标签 / 体裁原点：点击局部放大</span>
            <span v-if="expandedEntryId !== null" class="lg"><i style="color: #34d399; background: #34d399" />新显示标签：点击进入标签视图</span>
          </div>
          <span class="mesh-hint">{{ overviewHint }}</span>
        </div>
        <div v-if="drillEmptyNote" class="drill-note">{{ drillEmptyNote }}</div>
      </template>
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

.stat.expanded {
  color: #f5c97a;
  border-color: rgb(245 197 122 / 35%);
}

.detail-btn {
  pointer-events: auto;
  margin-left: 2px;
  padding: 3px 11px;
  border: 1px solid rgb(125 211 252 / 45%);
  border-radius: 999px;
  background: rgb(56 189 248 / 16%);
  color: #bfe8ff;
  font-family: inherit;
  font-size: 11px;
  cursor: pointer;
}

.detail-btn:hover {
  background: rgb(56 189 248 / 28%);
}

.drill-note {
  position: absolute;
  left: 50%;
  bottom: 70px;
  transform: translateX(-50%);
  padding: 4px 12px;
  border: 1px solid rgb(148 163 184 / 22%);
  border-radius: 999px;
  background: rgb(5 10 22 / 76%);
  color: #b7c6dc;
  font-size: 11px;
  pointer-events: none;
  white-space: nowrap;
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
