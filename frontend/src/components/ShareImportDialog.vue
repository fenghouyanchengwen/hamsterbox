<script setup lang="ts">
import { computed, ref } from 'vue'

import { commitShareImport, previewShareImport } from '../api/client'
import { ENTRY_TYPE_LABELS } from '../constants/labels'
import type {
  EntryType,
  ShareImportPreview,
  ShareImportResult,
  ShareImportSelection,
  ShareManifestEntry,
} from '../types/api'
import { describeApiError } from '../utils/error'
import AppDialog from './AppDialog.vue'

/**
 * 导入分享包。
 *
 * 两步：先 /share/import/preview 只读预览，用户确认后再 /share/import 并回传
 * package_sha256（后端据此确认是同一个包）。
 *
 * 多粒度：
 * - 条目级：每个可导入条目前的复选框决定是否导入该条目；
 * - 属性级：点条目展开可勾选简介 / 评价，点击标签可取消勾选部分标签，
 *   「全选属性」一键恢复全部属性；
 * - 寄语：条目名称后显示寄语，可选"合并到评价"（评价为空时寄语即评价）；
 * - 标签按字符串与库中同名标签匹配合并（后端实现）。
 */
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'imported'): void
}>()

const fileName = ref('')
const bytes = ref<ArrayBuffer | null>(null)
const preview = ref<ShareImportPreview | null>(null)
const result = ref<ShareImportResult | null>(null)
const loading = ref(false)
const importing = ref(false)
const errorMessage = ref('')
/** 资源 share_id → 用户选中的本机候选 resource_id；空字符串表示暂不关联 */
const resourceChoices = ref<Record<string, string>>({})
/** 勾选要导入的条目 share_id（只有 status === 'new' 的可以勾选） */
const selectedShareIds = ref<string[]>([])
/** 当前展开属性预览的条目 share_id */
const expandedShareIds = ref<string[]>([])
/** 各条目属性选择：默认全选 */
const descSelected = ref<Record<string, boolean>>({})
const reviewSelected = ref<Record<string, boolean>>({})
const tagSelected = ref<Record<string, string[]>>({})
/** 把寄语合并进评价的条目 share_id */
const mergeNoteIds = ref<string[]>([])

const choiceParams = computed(() =>
  Object.entries(resourceChoices.value)
    .filter(([, resourceId]) => resourceId !== '')
    .map(([shareId, resourceId]) => `${shareId}:${resourceId}`),
)

const newEntries = computed(
  () => preview.value?.entries.filter((entry) => entry.status === 'new') ?? [],
)

const newCount = computed(() => newEntries.value.length)

const conflictCount = computed(
  () => preview.value?.entries.filter((entry) => entry.status !== 'new').length ?? 0,
)

const selectedCount = computed(() => selectedShareIds.value.length)

const allSelected = computed(
  () => newCount.value > 0 && selectedShareIds.value.length === newCount.value,
)

/** 资源匹配情况汇总，例如 "自动关联 2 · 未找到 1" */
const resourceSummary = computed(() => {
  const counter = new Map<string, number>()
  for (const entry of preview.value?.entries ?? []) {
    for (const resource of entry.resources) {
      counter.set(resource.status, (counter.get(resource.status) ?? 0) + 1)
    }
  }
  const labels: Record<string, string> = {
    auto_linked: '可自动关联',
    selected: '已手动选择',
    missing: '未找到',
    needs_selection: '多个候选',
    conflict: '冲突',
  }
  return [...counter.entries()].map(([status, count]) => `${labels[status] ?? status} ${count}`)
})

function toggleSelect(shareId: string): void {
  selectedShareIds.value = selectedShareIds.value.includes(shareId)
    ? selectedShareIds.value.filter((id) => id !== shareId)
    : [...selectedShareIds.value, shareId]
}

function toggleSelectAll(): void {
  selectedShareIds.value = allSelected.value
    ? []
    : newEntries.value.map((entry) => entry.share_id)
}

function toggleExpand(shareId: string): void {
  expandedShareIds.value = expandedShareIds.value.includes(shareId)
    ? expandedShareIds.value.filter((id) => id !== shareId)
    : [...expandedShareIds.value, shareId]
}

/** 用 manifest 里的标题给预览条目配上名字；manifest.entries 与 preview.entries 顺序一致 */
function titleOf(index: number, shareId: string): string {
  const titles = preview.value?.manifest.entries ?? []
  const fromManifest = titles[index]?.title
  return fromManifest ?? shareId.slice(0, 8)
}

/** manifest 里与预览条目同序的完整条目 */
function manifestEntry(index: number): ShareManifestEntry | null {
  return preview.value?.manifest.entries?.[index] ?? null
}

/** 条目的类型文字（多体裁用「 / 」连接） */
function typeTextOf(index: number): string {
  const entry = manifestEntry(index)
  if (!entry) {
    return '—'
  }
  const list = (entry.types && entry.types.length > 0 ? entry.types : [entry.type]).filter(
    Boolean,
  ) as EntryType[]
  return list.map((type) => ENTRY_TYPE_LABELS[type] ?? type).join(' / ')
}

function descriptionOf(index: number): string {
  return manifestEntry(index)?.description?.trim() || '（无）'
}

/** 按 review_mode 展示原评价与分享评价 */
function reviewRows(index: number): { label: string; text: string }[] {
  const entry = manifestEntry(index)
  if (!entry) {
    return []
  }
  const mode = entry.review_mode ?? 'original'
  const rows: { label: string; text: string }[] = []
  if ((mode === 'original' || mode === 'both') && entry.source_review) {
    rows.push({ label: '原评价', text: entry.source_review })
  }
  if ((mode === 'new' || mode === 'both') && entry.share_review) {
    rows.push({ label: '分享评价', text: entry.share_review })
  }
  return rows
}

/** 标签（含 tag_ref 用于勾选、分类名与评分） */
function tagRowsOf(index: number): { ref: string; name: string; category: string; rating: number | null }[] {
  const entry = manifestEntry(index)
  if (!entry) {
    return []
  }
  const ratings = new Map((entry.entry_tags ?? []).map((row) => [row.tag_ref, row.rating]))
  return (entry.tags ?? []).map((tag) => ({
    ref: tag.tag_ref,
    name: tag.name,
    category: tag.category_ref ?? '',
    rating: ratings.get(tag.tag_ref) ?? null,
  }))
}

/** 资源行：文件名 + 本机匹配状态 */
function resourceRowsOf(index: number): { name: string; status: string }[] {
  const state = preview.value?.entries[index]
  const entry = manifestEntry(index)
  if (!state) {
    return []
  }
  const labels: Record<string, string> = {
    auto_linked: '可自动关联',
    selected: '已手动选择',
    missing: '未找到',
    needs_selection: '多个候选',
    conflict: '冲突',
  }
  return state.resources.map((resource) => {
    const fromManifest = entry?.resources?.find((item) => item.share_id === resource.share_id)
    return {
      name: fromManifest?.file_name ?? resource.share_id.slice(0, 8),
      status: labels[resource.status] ?? resource.status,
    }
  })
}

/** 包内资源的文件名，用于标注需要手动选择的资源 */
function resourceNameOf(entryIndex: number, shareId: string): string {
  const entry = manifestEntry(entryIndex)
  return entry?.resources?.find((item) => item.share_id === shareId)?.file_name ?? shareId.slice(0, 8)
}

/** 预览里有多个同内容候选、需要用户挑选的资源 */
function pendingChoices(entryIndex: number) {
  const entry = preview.value?.entries[entryIndex]
  if (!entry || entry.status !== 'new') {
    return []
  }
  return entry.resources.filter((item) => item.status === 'needs_selection')
}

/* ---- 属性级勾选 ---- */

function isDescSelected(shareId: string): boolean {
  return descSelected.value[shareId] !== false
}

function isReviewSelected(shareId: string): boolean {
  return reviewSelected.value[shareId] !== false
}

function toggleDesc(shareId: string): void {
  descSelected.value = { ...descSelected.value, [shareId]: !isDescSelected(shareId) }
}

function toggleReview(shareId: string): void {
  reviewSelected.value = { ...reviewSelected.value, [shareId]: !isReviewSelected(shareId) }
}

function tagIsSelected(shareId: string, tagRef: string): boolean {
  return (tagSelected.value[shareId] ?? []).includes(tagRef)
}

function toggleTag(shareId: string, tagRef: string): void {
  const current = tagSelected.value[shareId] ?? []
  tagSelected.value = {
    ...tagSelected.value,
    [shareId]: current.includes(tagRef)
      ? current.filter((ref) => ref !== tagRef)
      : [...current, tagRef],
  }
}

function allAttributesSelected(index: number, shareId: string): boolean {
  if (!isDescSelected(shareId) || !isReviewSelected(shareId)) {
    return false
  }
  const allRefs = tagRowsOf(index).map((tag) => tag.ref)
  const selected = tagSelected.value[shareId] ?? []
  return allRefs.every((ref) => selected.includes(ref))
}

function toggleAllAttributes(index: number, shareId: string): void {
  const on = !allAttributesSelected(index, shareId)
  descSelected.value = { ...descSelected.value, [shareId]: on }
  reviewSelected.value = { ...reviewSelected.value, [shareId]: on }
  tagSelected.value = {
    ...tagSelected.value,
    [shareId]: on ? tagRowsOf(index).map((tag) => tag.ref) : [],
  }
}

function isNoteMerged(shareId: string): boolean {
  return mergeNoteIds.value.includes(shareId)
}

function toggleMergeNote(shareId: string): void {
  mergeNoteIds.value = isNoteMerged(shareId)
    ? mergeNoteIds.value.filter((id) => id !== shareId)
    : [...mergeNoteIds.value, shareId]
}

/** 为每个新条目初始化属性选择（默认全选、不合并寄语） */
function initSelectionState(): void {
  const desc: Record<string, boolean> = {}
  const review: Record<string, boolean> = {}
  const tags: Record<string, string[]> = {}
  const entries = preview.value?.entries ?? []
  for (const item of entries) {
    if (item.status !== 'new') {
      continue
    }
    const index = entries.indexOf(item)
    desc[item.share_id] = true
    review[item.share_id] = true
    tags[item.share_id] = tagRowsOf(index).map((tag) => tag.ref)
  }
  descSelected.value = desc
  reviewSelected.value = review
  tagSelected.value = tags
  mergeNoteIds.value = []
}

async function onFileChange(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) {
    return
  }
  fileName.value = file.name
  errorMessage.value = ''
  preview.value = null
  result.value = null
  resourceChoices.value = {}
  selectedShareIds.value = []
  expandedShareIds.value = []
  loading.value = true
  try {
    const buffer = await file.arrayBuffer()
    bytes.value = buffer
    preview.value = await previewShareImport(buffer)
    selectedShareIds.value = newEntries.value.map((entry) => entry.share_id)
    initSelectionState()
  } catch (error) {
    bytes.value = null
    errorMessage.value = describeApiError(error, '无法读取分享包')
  } finally {
    loading.value = false
  }
}

/** 组装多粒度导入参数：只包含勾选的条目、字段与标签 */
function buildSelection(): ShareImportSelection {
  const includeFields: string[] = []
  const includeTags: string[] = []
  for (const item of newEntries.value) {
    const shareId = item.share_id
    if (!selectedShareIds.value.includes(shareId)) {
      continue
    }
    if (isDescSelected(shareId)) {
      includeFields.push(`${shareId}:description`)
    }
    if (isReviewSelected(shareId)) {
      includeFields.push(`${shareId}:review`)
    }
    for (const ref of tagSelected.value[shareId] ?? []) {
      includeTags.push(`${shareId}:${ref}`)
    }
  }
  return {
    entryShareIds: selectedShareIds.value,
    includeFields,
    includeTags,
    mergeNotes: mergeNoteIds.value.filter((id) => selectedShareIds.value.includes(id)),
    partial: true,
  }
}

async function runImport(): Promise<void> {
  if (!bytes.value || !preview.value) {
    return
  }
  if (selectedShareIds.value.length === 0) {
    errorMessage.value = '请至少勾选一个要导入的条目'
    return
  }
  importing.value = true
  errorMessage.value = ''
  try {
    const selection = buildSelection()
    result.value = await commitShareImport(
      bytes.value,
      preview.value.package_sha256,
      selection.entryShareIds,
      [],
      choiceParams.value,
      selection,
    )
    emit('imported')
  } catch (error) {
    errorMessage.value = describeApiError(error, '导入失败')
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <AppDialog title="导入分享包" wide @close="emit('close')">
    <p v-if="errorMessage" class="banner error">{{ errorMessage }}</p>

    <label class="file-row">
      <span class="btn">选择 .hbox 文件</span>
      <input class="file-input" type="file" accept=".hbox,application/octet-stream" @change="onFileChange" />
      <span class="faint">{{ fileName || '尚未选择' }}</span>
    </label>

    <p v-if="loading" class="faint">正在读取并校验分享包…</p>

    <!-- 预览结果 -->
    <template v-if="preview && !result">
      <div class="summary">
        <span class="badge ok">可导入 {{ newCount }}</span>
        <span v-if="conflictCount > 0" class="badge warn">已存在 {{ conflictCount }}</span>
        <span v-if="resourceSummary.length > 0" class="faint">
          资源：{{ resourceSummary.join(' · ') }}
        </span>
        <button v-if="newCount > 0" class="link" type="button" @click="toggleSelectAll">
          {{ allSelected ? '全不选' : '全选' }}
        </button>
        <span class="faint">已选 {{ selectedCount }} / {{ newCount }}</span>
      </div>

      <ul class="entries">
        <li v-for="(item, index) in preview.entries" :key="item.share_id" class="entry">
          <div class="entry-head">
            <input
              v-if="item.status === 'new'"
              type="checkbox"
              :checked="selectedShareIds.includes(item.share_id)"
              :aria-label="`选择导入 ${titleOf(index, item.share_id)}`"
              @change="toggleSelect(item.share_id)"
            />
            <button
              class="entry-toggle"
              type="button"
              :title="expandedShareIds.includes(item.share_id) ? '收起属性' : '展开预览属性'"
              @click="toggleExpand(item.share_id)"
            >
              <span class="caret">{{ expandedShareIds.includes(item.share_id) ? '▾' : '▸' }}</span>
              <span class="entry-name">{{ titleOf(index, item.share_id) }}</span>
              <span v-if="item.share_note" class="entry-note" :title="item.share_note">
                寄语：{{ item.share_note }}
              </span>
              <span class="badge" :class="item.status === 'new' ? 'ok' : 'warn'">
                {{ item.status === 'new' ? '新增' : '已存在，将跳过' }}
              </span>
            </button>
            <span v-if="item.status === 'new' && item.cover_status === 'valid'" class="faint">含封面</span>
            <span v-else-if="item.status === 'new' && item.cover_status === 'invalid'" class="badge warn">
              封面损坏，将不带封面导入
            </span>
          </div>

          <!-- 展开：可勾选属性（只对可导入条目生效） -->
          <div v-if="expandedShareIds.includes(item.share_id)" class="detail">
            <span class="detail-row">
              <span class="detail-label">类型</span>
              <span class="detail-value">{{ typeTextOf(index) }}</span>
            </span>

            <label v-if="item.status === 'new'" class="attr-row master">
              <input
                type="checkbox"
                :checked="allAttributesSelected(index, item.share_id)"
                @change="toggleAllAttributes(index, item.share_id)"
              />
              <span>全选属性（简介、评价与全部标签）</span>
            </label>

            <label v-if="item.status === 'new'" class="attr-row">
              <input
                type="checkbox"
                :checked="isDescSelected(item.share_id)"
                @change="toggleDesc(item.share_id)"
              />
              <span class="detail-label">简介</span>
              <span class="detail-value">{{ descriptionOf(index) }}</span>
            </label>
            <span v-else class="detail-row">
              <span class="detail-label">简介</span>
              <span class="detail-value">{{ descriptionOf(index) }}</span>
            </span>

            <label v-if="item.status === 'new' && reviewRows(index).length > 0" class="attr-row">
              <input
                type="checkbox"
                :checked="isReviewSelected(item.share_id)"
                @change="toggleReview(item.share_id)"
              />
              <span class="detail-label">评价</span>
              <span class="detail-value">
                <template v-for="row in reviewRows(index)" :key="row.label">
                  <span class="review-label">{{ row.label }}：</span>{{ row.text }}
                </template>
              </span>
            </label>
            <span v-else class="detail-row">
              <span class="detail-label">评价</span>
              <span class="detail-value">
                <template v-if="reviewRows(index).length > 0">
                  <template v-for="row in reviewRows(index)" :key="row.label">
                    <span class="review-label">{{ row.label }}：</span>{{ row.text }}
                  </template>
                </template>
                <span v-else class="muted">（无）</span>
              </span>
            </span>

            <div v-if="item.share_note" class="attr-row note-row">
              <label v-if="item.status === 'new'" class="note-merge">
                <input
                  type="checkbox"
                  :checked="isNoteMerged(item.share_id)"
                  @change="toggleMergeNote(item.share_id)"
                />
                <span>合并寄语到评价</span>
              </label>
              <span class="detail-label">寄语</span>
              <span class="detail-value">{{ item.share_note }}</span>
            </div>

            <div class="detail-row">
              <span class="detail-label">标签</span>
              <span class="detail-value tag-list">
                <span v-if="tagRowsOf(index).length === 0" class="muted">（无）</span>
                <template
                  v-for="tag in tagRowsOf(index)"
                  :key="tag.ref"
                >
                  <button
                    v-if="item.status === 'new'"
                    class="tag-item clickable"
                    :class="{ active: tagIsSelected(item.share_id, tag.ref) }"
                    type="button"
                    :title="tagIsSelected(item.share_id, tag.ref) ? '取消勾选该标签' : '勾选导入该标签'"
                    @click="toggleTag(item.share_id, tag.ref)"
                  >
                    {{ tag.name }}
                    <span v-if="tag.category" class="faint">· {{ tag.category }}</span>
                    <span v-if="tag.rating !== null" class="tag-rating">{{ tag.rating }} 分</span>
                  </button>
                  <span v-else class="tag-item">
                    {{ tag.name }}
                    <span v-if="tag.rating !== null" class="tag-rating">{{ tag.rating }} 分</span>
                  </span>
                </template>
              </span>
            </div>

            <div class="detail-row">
              <span class="detail-label">资源</span>
              <span class="detail-value tag-list">
                <span v-if="resourceRowsOf(index).length === 0" class="muted">（无）</span>
                <span v-for="res in resourceRowsOf(index)" :key="res.name" class="tag-item">
                  {{ res.name }} <span class="faint">· {{ res.status }}</span>
                </span>
              </span>
            </div>
          </div>

          <label
            v-for="resource in pendingChoices(index)"
            :key="resource.share_id"
            class="choice"
          >
            <span class="faint">{{ resourceNameOf(index, resource.share_id) }} 有多个相同内容的本机文件：</span>
            <select v-model="resourceChoices[resource.share_id]">
              <option value="">暂不关联</option>
              <option
                v-for="candidate in resource.candidates"
                :key="candidate.resource_id"
                :value="String(candidate.resource_id)"
              >
                {{ candidate.file_name }}（{{ candidate.entry_title }}）
              </option>
            </select>
          </label>
        </li>
      </ul>

      <p v-if="preview.warnings.length > 0" class="banner warn">
        包内提示：{{ preview.warnings.join('；') }}
      </p>

      <p class="faint">
        已有同名标签会自动复用接收方的本地分类与颜色；新标签先放进系统「未分类标签」，之后可在标签管理里重新归类。
        本机已存在相同条目的会被跳过，不会覆盖本地数据。
        展开条目可逐个选择要导入的简介、评价与标签；勾选「合并寄语到评价」会把寄语并入评价保存。
      </p>
    </template>

    <!-- 导入结果 -->
    <template v-if="result">
      <p class="banner info">
        导入完成：新增 {{ result.imported.length }} 个条目，
        跳过 {{ result.skipped_share_ids.length }} 个已存在的条目
      </p>
      <ul class="entries">
        <li v-for="item in result.imported" :key="item.share_id" class="entry">
          <span class="entry-name">{{ item.title ?? item.share_id.slice(0, 8) }}</span>
          <span class="badge ok">已导入</span>
          <span v-if="item.cover_status === 'save_failed'" class="badge warn">封面保存失败</span>
        </li>
      </ul>
      <p v-if="result.warnings.length > 0" class="banner warn">
        提示：{{ result.warnings.join('；') }}
      </p>
    </template>

    <template #footer>
      <button class="btn" type="button" @click="emit('close')">
        {{ result ? '完成' : '取消' }}
      </button>
      <button
        v-if="preview && !result"
        class="btn btn-primary"
        type="button"
        :disabled="importing || selectedCount === 0"
        @click="runImport"
      >
        {{ importing ? '导入中…' : `确认导入 ${selectedCount} 个条目` }}
      </button>
    </template>
  </AppDialog>
</template>

<style scoped>
.banner {
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  font-size: 12.5px;
  white-space: pre-line;
}

.banner.error {
  border: 1px solid var(--danger-border);
  background: var(--danger-soft);
  color: var(--danger-ink);
}

.banner.info {
  border: 1px solid var(--success-border);
  background: var(--success-soft);
  color: var(--success-ink);
}

.banner.warn {
  border: 1px solid var(--warn-soft);
  border-radius: var(--radius-sm);
  background: var(--warn-soft);
  color: var(--warn-ink);
}

.file-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.file-input {
  display: none;
}

.summary {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.link {
  padding: 2px 6px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--accent);
  font-size: 12px;
}

.link:hover {
  background: var(--accent-soft);
}

.badge.ok {
  background: var(--success-soft);
  color: var(--success-ink);
}

.badge.warn {
  background: var(--warn-soft);
  color: var(--warn-ink);
}

.entries {
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 42vh;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.entry {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 6px 10px;
  border-bottom: 1px solid var(--border);
}

.entry:last-child {
  border-bottom: none;
}

.entry-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.entry-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 1;
  min-width: 0;
  padding: 2px 0;
  border: none;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.caret {
  color: var(--text-faint);
  font-size: 10px;
}

.entry-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.entry-note {
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--accent);
  font-size: 12px;
}

.detail {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--panel-alt);
  font-size: 12.5px;
}

.detail-row {
  display: flex;
  gap: 8px;
  margin: 0;
}

.attr-row {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  margin: 0;
  cursor: pointer;
}

.attr-row.master {
  padding-bottom: 4px;
  border-bottom: 1px dashed var(--border);
  color: var(--text-dim);
}

.attr-row input[type='checkbox'] {
  margin-top: 3px;
  flex: none;
}

.attr-row.note-row {
  cursor: default;
  flex-wrap: wrap;
}

.note-merge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  color: var(--accent);
}

.detail-label {
  flex: none;
  width: 44px;
  color: var(--text-faint);
}

.detail-value {
  flex: 1;
  min-width: 0;
  white-space: pre-wrap;
  word-break: break-word;
}

.detail-value.muted,
.muted {
  color: var(--text-faint);
}

.review-label {
  color: var(--text-faint);
}

.tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.tag-item {
  padding: 1px 7px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--panel);
  font-size: 12px;
  color: var(--text);
}

.tag-item.clickable {
  cursor: pointer;
}

.tag-item.clickable:not(.active) {
  opacity: 0.45;
  text-decoration: line-through;
}

.tag-item.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.tag-rating {
  color: var(--accent);
}

.choice {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  font-size: 12.5px;
}
</style>
