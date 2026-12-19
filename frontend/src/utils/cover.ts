/**
 * 封面相关的共用逻辑。
 *
 * 后端存储的是 `cover_path`（本机绝对路径），响应里只给 `has_cover: boolean`，
 * 不暴露路径。浏览器/WebView 页面无法用本地路径当图片源，所以封面图片应当由
 * 后端按条目 id 提供 —— 约定的路由是 `GET /api/entries/{id}/cover`。
 *
 * **重要**：该读取路由目前后端尚未提供（见 docs/m6-deep-test-report-2026-12-10.md）。
 * 图片加载失败时组件会捕获 error 事件回退到首字渐变占位，不会出现破图。
 * 后端补上路由后，这里无需任何改动即可显示封面。
 */

/** 允许作为封面的图片扩展名 */
export const COVER_EXTENSIONS = ['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp'] as const

/** 用扩展名做一次宽松校验，避免把非图片文件设为封面 */
export function isImagePath(path: string): boolean {
  const ext = path.split('.').pop()?.toLowerCase() ?? ''
  return (COVER_EXTENSIONS as readonly string[]).includes(ext)
}

/**
 * 封面地址。带 `updated_at` 作为查询参数，
 * 换封面后 URL 变化，避免浏览器继续用旧图缓存。
 */
export function entryCoverUrl(entry: { id: number; updated_at: string }): string {
  return `/api/entries/${entry.id}/cover?v=${encodeURIComponent(entry.updated_at)}`
}
