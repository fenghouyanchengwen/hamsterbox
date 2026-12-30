/**
 * 封面相关的共用逻辑。
 *
 * 后端已改为「副本式封面」：上传的图片字节由后端校验格式（PNG / JPEG / WebP，
 * 按文件头魔数判断，不看扩展名）、限制大小（5 MiB）后存放在软件数据目录，
 * 条目记录托管副本的路径；读取统一走 `GET /api/entries/{id}/cover`。
 *
 * 写入走 `PUT /api/entries/{id}/cover`（请求体是原始图片字节），清除走 `DELETE`。
 * 上传接口返回最新的 `EntryRead`，其中 `updated_at` 会刷新，因此拿它做缓存版本号。
 *
 * 注意：列表接口的 `EntryListItem` 目前**不含** `has_cover`（只有详情与写入响应有）。
 * 所以这里把 `has_cover === undefined` 视为"未知"——先尝试加载图片，失败（404）
 * 再回退占位，并把该条目记进内存里的"已知无封面"集合，避免同一会话反复请求。
 * 等后端给列表项补上 `has_cover` 后，已知为 false 的条目就不再发探测请求了。
 */

/** 单张封面的上限，与后端 `MAX_COVER_BYTES` 一致 */
export const COVER_MAX_BYTES = 5 * 1024 * 1024

/** 允许的 MIME 类型（后端按魔数判断，这里只用于提前拦明显不对的文件） */
export const COVER_MIME_TYPES = ['image/png', 'image/jpeg', 'image/webp'] as const

export interface CoverLike {
  id: number
  updated_at: string
  /** 列表项不含该字段；详情/写入响应里有 */
  has_cover?: boolean
}

/** 本会话内已确认没有封面的条目（用于避免重复探测 404） */
const knownMissing = new Set<number>()

/** 图片加载失败时调用，记下这个条目没有封面 */
export function markCoverMissing(entryId: number): void {
  knownMissing.add(entryId)
}

/** 上传封面成功后调用，清掉"没有封面"的记忆 */
export function forgetCoverMissing(entryId: number): void {
  knownMissing.delete(entryId)
}

/** 是否应尝试加载封面图：明确没有 → 否；未知或明确有 → 是（除非已知缺失） */
export function shouldLoadCover(entry: CoverLike): boolean {
  if (entry.has_cover === false) {
    return false
  }
  return !knownMissing.has(entry.id)
}

/**
 * 封面地址。`updated_at` 参与查询串：换封面或清除后该值变化，
 * 避免浏览器/WebView 继续用旧图缓存（后端同时发 ETag + no-cache）。
 */
export function entryCoverUrl(entry: CoverLike): string {
  return `/api/entries/${entry.id}/cover?v=${encodeURIComponent(entry.updated_at)}`
}

/**
 * 无封面时的稳定占位渐变。
 * 色相由条目 id 决定，饱和度与明度通过全局主题 CSS 变量控制，
 * 切换深色或暖栗松果主题时自动匹配明暗质感，不会出现刺眼白块。
 */
export function entryCoverGradient(entryId: number): string {
  const hue = (entryId * 47) % 360
  const endHue = (hue + 40) % 360
  return `linear-gradient(135deg, hsl(${hue}, var(--cover-sat-start), var(--cover-light-start)), hsl(${endHue}, var(--cover-sat-end), var(--cover-light-end)))`
}
