/**
 * 与后端契约一一对应的类型定义。
 *
 * 唯一来源：
 * - backend/app/api/README.md          （接口索引）
 * - docs/api/entries-resources.md      （条目与资源契约）
 * - docs/tag-rating-contract.md        （标签与评分契约 v1）
 * - backend/app/domain/*.py            （Pydantic 模型，字段名的最终依据）
 *
 * 契约变了先改那三份文档，再改这里，最后改组件。
 */

/* ------------------------------------------------------------------ */
/* 基础枚举与常量                                                      */
/* ------------------------------------------------------------------ */

/**
 * 条目类型。领域模型使用英文稳定值，界面显示中文由 constants/labels.ts 负责。
 * 来源：backend/app/domain/entry.py 的 EntryType。
 */
export type EntryType =
  | 'game'
  | 'book'
  | 'video'
  | 'audio'
  | 'image'
  | 'model'
  | 'other'

/**
 * 条目生命周期。
 * library 正常条目；temporary 是分享时派生的隐藏条目，不出现在列表和检索里；
 * removed 是从库中移出、在回收站里的条目（同样不出现在列表和检索里）。
 */
export type LifecycleState = 'library' | 'temporary' | 'removed'

/** 资源可用性。missing 表示数据库有记录但磁盘文件不在了。 */
export type ResourceAvailability = 'present' | 'missing'

/** 排序方式，对应 GET /api/entries 的 sort 参数。 */
export type SortKey = 'updated_desc' | 'created_desc' | 'title_asc' | 'rating_desc'

/** 多标签匹配方式，对应 tag_mode 参数。 */
export type TagMode = 'and' | 'or'

/**
 * 评分区间：null 或 1 至 10 的整数。
 * 契约已从早期的 1 至 5 改为 1 至 10，见 docs/tag-rating-contract.md §2.5。
 */
export const RATING_MIN = 1
export const RATING_MAX = 10

/** 系统"未分类标签"分类的固定标识 */
export const SYSTEM_KEY_UNCATEGORIZED = 'uncategorized'

/* ------------------------------------------------------------------ */
/* 实体                                                                */
/* ------------------------------------------------------------------ */

export interface Entry {
  id: number
  /** 跨设备分享标识，UUID。分享包用它识别"同一条目" */
  share_id: string
  title: string
  /** 主类型（= types 的第一项） */
  type: EntryType
  /**
   * 全部体裁（多体裁，去重，1–7 项）。
   * 后端 `EntryRead` 总是返回；列表接口的 `EntryListItem` 也带该字段。
   * 旧数据 / 测试桩可能没有，因此可选，使用时回退到 [type]。
   */
  types?: EntryType[]
  description: string | null
  /** 条目整体评价，最多 10000 字符；通过 PATCH /api/entries/{id} 的 review 更新 */
  review: string | null
  /** temporary 是分享时派生的隐藏条目，不出现在列表与检索里 */
  lifecycle_state: LifecycleState
  /**
   * 是否有封面。后端不返回 cover_path（不泄露本地路径），封面由
   * `GET /api/entries/{id}/cover` 提供。
   *
   * **列表接口的 `EntryListItem` 目前不含该字段**（只有详情与写入响应有），
   * 因此这里是可选的：`undefined` 表示未知，前端会先尝试加载封面再回退占位。
   */
  has_cover?: boolean
  created_at: string
  updated_at: string
}

/** 条目详情，多一个 resources 数组 */
export interface EntryDetail extends Entry {
  resources: Resource[]
}

export interface Resource {
  id: number
  share_id: string
  entry_id: number
  file_name: string
  /** 带点的扩展名，例如 ".mp4" */
  extension: string
  size_bytes: number | null
  mtime_ns: number | null
  sha256: string | null
  availability: ResourceAvailability
  /**
   * 注意：资源响应**不包含**本地绝对路径（契约 §4.2）。
   * 打开文件一律通过桥 open_resource(resource_id)，由后端解析路径。
   */
}

export interface ResourceList {
  items: Resource[]
  total: number
}

/** 重新检测的结果，比 Resource 多一个 changed 标记 */
export interface ResourceRecheck extends Resource {
  changed: boolean
}

/** 标签分类：只保存在本机，颜色不进入分享包 */
export interface TagCategory {
  id: number
  name: string
  color: string | null
  sort_order: number
  /** 用户分类为 null；系统"未分类标签"固定为 'uncategorized' */
  system_key: string | null
  created_at: string
  updated_at: string
}

/** 标签：没有颜色，也没有 rating_enabled */
export interface Tag {
  id: number
  category_id: number
  name: string
  created_at: string
  updated_at: string
}

/** 条目与标签的关系，带该维度上的可选评分 */
export interface EntryTag {
  entry_id: number
  tag_id: number
  tag_name: string
  category_id: number
  rating: number | null
  created_at: string
  updated_at: string
}

/**
 * 界面用的标签视图对象。
 *
 * Tag 本身没有颜色，颜色在所属分类上，所以渲染胶囊时要把两者拼起来。
 * 这不是后端契约的一部分，只是前端的展示辅助类型。
 */
export interface TagRef {
  id: number
  /** 所属分类，界面按分类分组时用 */
  category_id: number
  name: string
  color: string | null
}

/* ------------------------------------------------------------------ */
/* 通用响应与错误                                                      */
/* ------------------------------------------------------------------ */

export interface Paginated<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

/** 后端统一错误响应体 */
export interface ApiErrorBody {
  code: string
  message: string
  details?: Record<string, unknown>
}

/**
 * 契约中已登记的错误码。
 *
 * 前端判断分支**只能**用 code，不能用 message（契约 §3.2）：
 * message 是给人看的，允许改文案；code 是稳定标识。
 */
export const API_ERROR_CODES = [
  // 条目与资源（docs/api/entries-resources.md §3.2）
  'ENTRY_NOT_FOUND',
  'ENTRY_LIFECYCLE_INVALID',
  'RESOURCE_NOT_FOUND',
  'RESOURCE_LINK_NOT_FOUND',
  'RESOURCE_FILE_MISSING',
  'RESOURCE_NOT_FILE',
  'RESOURCE_PATH_NOT_ABSOLUTE',
  'RESOURCE_ACCESS_DENIED',
  'RESOURCE_ALREADY_LINKED',
  'RESOURCE_OPEN_FAILED',
  'RESOURCE_CONFLICT',
  'RESOURCE_INVALID_STATE',
  'RESOURCE_VALIDATION_FAILED',
  'RESOURCE_ID_INVALID',
  'RESOURCE_REVEAL_FAILED',
  // 安全删除（Beta 一：移入系统回收站）
  'RESOURCE_DELETE_CONFIRM_REQUIRED',
  'RESOURCE_SHARED_CONFIRM_REQUIRED',
  'RESOURCE_RECYCLE_FAILED',
  // 封面（副本式托管）
  'ENTRY_COVER_NOT_FOUND',
  'ENTRY_COVER_INVALID',
  'ENTRY_COVER_TOO_LARGE',
  // 标签与评分（docs/tag-rating-contract.md §6）
  'TAG_CATEGORY_NOT_FOUND',
  'TAG_NOT_FOUND',
  'ENTRY_TAG_NOT_FOUND',
  'TAG_CATEGORY_NAME_DUPLICATED',
  'TAG_NAME_DUPLICATED',
  'TAG_IN_USE',
  'TAG_CATEGORY_NOT_EMPTY',
  'SYSTEM_CATEGORY_PROTECTED',
  'TAG_NAME_INVALID',
  'TAG_CATEGORY_COLOR_INVALID',
  'RATING_OUT_OF_RANGE',
  'RATING_RANGE_INVALID',
  'ENTRY_REVIEW_TOO_LONG',
  // 分享包（Beta 二）
  'SHARE_PACKAGE_INVALID',
  'SHARE_EXPORT_INVALID',
  'SHARE_IMPORT_CONFLICT',
  'SHARE_IMPORT_SELECTION_INVALID',
  // 通用
  'VALIDATION_ERROR',
  'UNKNOWN',
] as const

export type ApiErrorCode = (typeof API_ERROR_CODES)[number]

export function isApiErrorCode(value: string): value is ApiErrorCode {
  return (API_ERROR_CODES as readonly string[]).includes(value)
}

/* ------------------------------------------------------------------ */
/* 请求载荷                                                            */
/* ------------------------------------------------------------------ */

/** 某个已选标签的评分范围（1–10 的闭区间；1–10 视为"不限"） */
export interface TagRatingRange {
  min: number
  max: number
}

export interface EntryListParams {  q?: string
  type?: EntryType[]
  /** 可重复。注意：tag-rating-contract §8 写的是 tag_ids，两处不一致，待成员四确认 */
  tag_id?: number[]
  tag_mode?: TagMode
  /** 1 至 10 */
  rating_min?: number
  rating_max?: number
  sort?: SortKey
  page?: number
  page_size?: number
}

export interface EntryCreatePayload {
  title: string
  /** 主类型；多体裁时等于 types 的第一项 */
  type: EntryType
  /** 全部体裁；后端会去重并保证第一项是 type */
  types?: EntryType[]
  description?: string | null
  cover_path?: string | null
}

export interface EntryUpdatePayload {
  title?: string
  type?: EntryType
  types?: EntryType[]
  description?: string | null
  review?: string | null
  cover_path?: string | null
}

export interface ResourceCreatePayload {
  /** 只能来自桥 pick_files 的返回值 */
  path: string
  file_name?: string
}

export interface TagCategoryCreatePayload {
  name: string
  color?: string | null
  sort_order?: number
}

export interface TagCategoryUpdatePayload {
  name?: string
  color?: string | null
  sort_order?: number
}

export interface TagCreatePayload {
  category_id: number
  name: string
}

export interface TagUpdatePayload {
  category_id?: number
  name?: string
}

export interface EntryTagUpsertPayload {
  /** null 表示只关联不评分 */
  rating: number | null
}

export interface HealthResponse {
  status: string
}

export interface VersionResponse {
  version: string
}

/** GET /api/settings：库文件（library.db）位置 */
export interface SettingsInfo {
  library_path: string
}

/** GET /api/recycle：移出到回收站的条目 */
export interface RecycleBinResponse {
  items: Entry[]
  total: number
}

/* ------------------------------------------------------------------ */
/* 分享包（/api/share/*）                                              */
/* ------------------------------------------------------------------ */

/** 分享包内单个条目的结构（manifest.entries[i]） */
export interface ShareManifestTag {
  tag_ref: string
  name: string
  category_ref?: string
}

export interface ShareManifestEntryTag {
  tag_ref: string
  rating: number | null
}

export interface ShareManifestEntry {
  share_id: string
  title: string
  type?: string
  types?: string[]
  description?: string | null
  /** original 原评价 / new 新评价 / both 两者都带（规范 §3.2） */
  review_mode?: string
  source_review?: string | null
  share_review?: string | null
  /** 导出时为条目写的寄语；只随分享包发送，不修改本地评价 */
  share_note?: string | null
  tags?: ShareManifestTag[]
  entry_tags?: ShareManifestEntryTag[]
  resources?: { share_id: string; file_name: string }[]
  cover?: ShareCover | null
}

/** 导出预览里的单个条目快照 */
export interface ShareExportSnapshot {
  share_id: string
  title: string
  type: string
  types?: string[]
  description: string | null
  review_mode?: string
  source_review: string | null
  share_review: string | null
  /** 导出时填写的寄语（没有则为 null） */
  share_note?: string | null
  /** 标签定义；评分不在 tags 里，而在 entry_tags 的对应关系上 */
  tags: { tag_ref: string; name: string; category_ref?: string }[]
  /** 条目—标签关系（含评分） */
  entry_tags?: { tag_ref: string; rating: number | null }[]
  resources: { share_id: string; file_name: string }[]
  /** 包内封面描述；本机没有可用封面（缺失、超过 5 MiB、非 PNG/JPEG/WebP）或不带封面导出时为 null */
  cover: ShareCover | null
}

/** 分享包内的封面描述，不含本机路径 */
export interface ShareCover {
  archive_path: string
  media_type: 'image/png' | 'image/jpeg' | 'image/webp'
  sha256: string
  size_bytes: number
}

/** 导出请求；include_covers 默认 true */
export interface ShareExportRequest {
  entry_ids: number[]
  include_covers?: boolean
  /** 按条目主键（字符串形式）给出寄语；只随包发送，不改本地数据 */
  share_notes?: Record<string, string>
}

/** 预览阶段封面状态：none 无封面 / valid 校验通过，导入时保存 / invalid 缺失或校验失败，导入时不带封面 */
export type ShareCoverStatus = 'none' | 'valid' | 'invalid'

/** 导入结果封面状态：saved 已保存 / save_failed 写入失败（条目照常导入）/ none / invalid */
export type ShareImportedCoverStatus = 'none' | 'saved' | 'save_failed' | 'invalid'

export interface ShareExportPreview {
  entries: ShareExportSnapshot[]
}

/** 同摘要的本机候选文件；不含本机路径 */
export interface ShareResourceCandidate {
  resource_id: number
  file_name: string
  entry_title: string
}

/** 单个资源在接收端的匹配情况 */
export interface ShareResourceMatch {
  share_id: string
  /** auto_linked 自动关联 / selected 已手动选择 / missing 未找到 / needs_selection 多个候选 / conflict 冲突 */
  status: string
  candidate_count: number
  candidates: ShareResourceCandidate[]
}

export interface ShareImportEntryState {
  share_id: string
  /** new 可导入 / conflict 本机已有同 share_id，提交时跳过 */
  status: string
  cover_status: ShareCoverStatus
  resources: ShareResourceMatch[]
  tag_conflicts?: { tag_ref: string; name: string; rating: number | null }[]
  /** 分享包里的寄语（没有则为 null） */
  share_note?: string | null
}

/** 多粒度导入的一次提交参数 */
export interface ShareImportSelection {
  /** 勾选要导入的条目 share_id */
  entryShareIds: string[]
  /** 形如 `<entry_share_id>:description` / `:review`；partial 为真时未列出的字段不导入 */
  includeFields: string[]
  /** 形如 `<entry_share_id>:<tag_ref>`；partial 为真时未列出的标签不导入 */
  includeTags: string[]
  /** 这些条目的寄语合并进评价 */
  mergeNotes: string[]
  /** 是否启用按属性选择（关闭时整条导入） */
  partial: boolean
}

export interface ShareTagColorGroup {
  /** 发送方分类名称。为空时这一组只有一个标签，预览单独着色。 */
  category_ref: string | null
  tag_refs: string[]
}

export interface ShareImportPreview {
  /** 提交时必须回传，用于确认"预览与提交是同一个包" */
  package_sha256: string
  manifest: { entries?: ShareManifestEntry[]; [key: string]: unknown }
  warnings: string[]
  /** 展示层按此顺序取色。响应不含色值，保存后丢弃。 */
  tag_color_groups: ShareTagColorGroup[]
  entries: ShareImportEntryState[]
}

export interface ShareImportResult {
  imported: { share_id: string; entry_id: number; cover_status: ShareImportedCoverStatus; title?: string }[]
  skipped_share_ids: string[]
  warnings: string[]
}

/* ------------------------------------------------------------------ */
/* 安全删除（Beta 一阶段）                                             */
/* ------------------------------------------------------------------ */

/** 共享同一文件的另一个条目 */
export interface ResourceSharedEntryRef {
  entry_id: number
  entry_title: string
  resource_id: number
}

export interface ResourceDeletePreviewItem {
  resource_id: number
  entry_id: number
  file_name: string
  extension: string
  size_bytes: number | null
  availability: string
  /** 该文件是否还被其他条目引用 */
  shared: boolean
  affected_entries: ResourceSharedEntryRef[]
}

export interface ResourceDeletePreview {
  items: ResourceDeletePreviewItem[]
  has_shared_files: boolean
  total_files: number
  total_affected_links: number
}

export interface ResourceDeleteRequestPayload {
  resource_ids: number[]
  /** 必须为 true，否则后端返回 RESOURCE_DELETE_CONFIRM_REQUIRED */
  confirmed: boolean
  /** 存在共享文件时必须为 true，否则 RESOURCE_SHARED_CONFIRM_REQUIRED */
  acknowledge_shared: boolean
}

export interface ResourceDeleteResult {
  deleted_resource_ids: number[]
  affected_entry_ids: number[]
  /** 实际移入系统回收站的文件数 */
  recycled_count: number
}

export interface TypeStat {
  type: EntryType
  count: number
  size_bytes: number
}

export interface TagStat {
  tag_id: number
  name: string
  count: number
}

export interface StatsOverview {
  total_entries: number
  total_resources: number
  total_size_bytes: number
  missing_resources: number
  by_type: TypeStat[]
  by_tag: TagStat[]
}
