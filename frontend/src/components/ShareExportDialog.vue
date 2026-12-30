<script setup lang="ts">
import { computed, ref } from 'vue'

import {
  createTemporaryEntry,
  discardTemporaryEntry,
  exportSharePackage,
  previewShareExport,
  promoteTemporaryEntry,
  upsertEntryTag,
} from '../api/client'
import {
  ENTRY_TYPE_LABELS,
  ENTRY_TYPE_OPTIONS,
  entryTypesLabel,
  entryTypesOf,
} from '../constants/labels'
import type { Entry, EntryType, ShareExportPreview, ShareExportSnapshot, TagRef } from '../types/api'
import { saveBlobWithDialog } from '../utils/download'
import { describeApiError } from '../utils/error'
import AppDialog from './AppDialog.vue'

/**
 * 导出分享包。
 *
 * 步骤：勾选条目 →（可选）填写寄语、预览包内容 → 导出 .hbox。
 *
 * 另外支持"仅用于分享"的临时条目：可在导出时新建（标题/类型/简介/标签/寄语），
 * 不绑定文件；导出完成后由用户决定「保存到库」还是「丢弃」，
 * 关闭对话框时未处理的临时条目会被清理。
 */
const props = defineProps<{
  /** 当前列表里已加载的条目，作为可勾选范围 */
  entries: Entry[]
  /** 全部标签（用于给临时条目挂标签） */
  tagRefs: TagRef[]
}>()

const emit = defineEmits<{
  (e: 'close'): void
  /** 有临时条目被保存进库或需要刷新列表时通知上层 */
  (e: 'changed'): void
}>()

const MAX_NOTE_LENGTH = 2000

const selectedIds = ref<number[]>(props.entries.map((entry) => entry.id))
/** 导出时新建的、仅用于分享的临时条目 */
const tempEntries = ref<Entry[]>([])
const preview = ref<ShareExportPreview | null>(null)
const loadingPreview = ref(false)
const exporting = ref(false)
const errorMessage = ref('')
const infoMessage = ref('')
/** 是否把封面打进分享包（后端 include_covers，默认 true） */
const includeCovers = ref(true)
/** 展开查看详情的条目 share_id */
const expanded = ref<string[]>([])
/** 正在编辑寄语的条目 id */
const noteOpen = ref<number[]>([])
/** 条目 id → 寄语文本 */
const notes = ref<Record<number, string>>({})
/** 导出是否已经成功完成（完成后才出现"保存到库/丢弃"的选择） */
const exported = ref(false)

/* ---- 新建仅分享条目 ---- */

const showTempForm = ref(false)
const tempTitle = ref('')
const tempTypes = ref<EntryType[]>(['book'])
const tempDescription = ref('')
const tempTagIds = ref<number[]>([])
const tempNote = ref('')
const tempError = ref('')
const tempBusy = ref(false)

const allEntries = computed(() => [...tempEntries.value, ...props.entries])

const allSelected = computed(
  () => allEntries.value.length > 0 && selectedIds.value.length === allEntries.value.length,
)

/** 只把选了且有内容的寄语发给后端 */
const notePayload = computed<Record<string, string>>(() => {
  const payload: Record<string, string> = {}
  for (const [id, text] of Object.entries(notes.value)) {
    const trimmed = text.trim()
    if (trimmed) {
      payload[id] = trimmed
    }
  }
  return payload
})

function toggle(id: number): void {
  selectedIds.value = selectedIds.value.includes(id)
    ? selectedIds.value.filter((item) => item !== id)
    : [...selectedIds.value, id]
  preview.value = null
  infoMessage.value = ''
  exported.value = false
}

function selectAll(): void {
  selectedIds.value = allSelected.value ? [] : allEntries.value.map((entry) => entry.id)
  preview.value = null
}

function toggleExpand(shareId: string): void {
  expanded.value = expanded.value.includes(shareId)
    ? expanded.value.filter((item) => item !== shareId)
    : [...expanded.value, shareId]
}

function toggleNote(entryId: number): void {
  noteOpen.value = noteOpen.value.includes(entryId)
    ? noteOpen.value.filter((id) => id !== entryId)
    : [...noteOpen.value, entryId]
}

function typeText(snapshot: ShareExportSnapshot): string {
  const list = snapshot.types && snapshot.types.length > 0 ? snapshot.types : [snapshot.type]
  return list
    .map((type) => ENTRY_TYPE_LABELS[type as keyof typeof ENTRY_TYPE_LABELS] ?? type)
    .join(' / ')
}

/**
 * 标签评分在快照里属于 `entry_tags`（标签定义在 `tags`，不带评分）。
 * 之前直接读 `tag.rating` 得到 undefined，预览里看不到分数。
 */
function tagRatingOf(snapshot: ShareExportSnapshot, tagRef: string): number | null {
  const row = snapshot.entry_tags?.find((item) => item.tag_ref === tagRef)
  return row?.rating ?? null
}

/* ---- 临时条目表单 ---- */

function toggleTempType(type: EntryType): void {
  if (tempTypes.value.includes(type)) {
    if (tempTypes.value.length === 1) {
      return
    }
    tempTypes.value = tempTypes.value.filter((item) => item !== type)
  } else {
    tempTypes.value = [...tempTypes.value, type]
  }
}

function toggleTempTag(tagId: number): void {
  tempTagIds.value = tempTagIds.value.includes(tagId)
    ? tempTagIds.value.filter((id) => id !== tagId)
    : [...tempTagIds.value, tagId]
}

function resetTempForm(): void {
  showTempForm.value = false
  tempTitle.value = ''
  tempTypes.value = ['book']
  tempDescription.value = ''
  tempTagIds.value = []
  tempNote.value = ''
  tempError.value = ''
}

async function createTempEntry(): Promise<void> {
  const title = tempTitle.value.trim()
  if (!title) {
    tempError.value = '标题不能为空'
    return
  }
  if (title.length > 200) {
    tempError.value = '标题最多 200 个字符'
    return
  }
  if (tempDescription.value.length > 20000) {
    tempError.value = '简介最多 20000 个字符'
    return
  }
  if (tempNote.value.length > MAX_NOTE_LENGTH) {
    tempError.value = `寄语最多 ${MAX_NOTE_LENGTH} 个字符`
    return
  }

  tempBusy.value = true
  tempError.value = ''
  try {
    const created = await createTemporaryEntry({
      title,
      type: tempTypes.value[0],
      types: tempTypes.value,
      description: tempDescription.value.trim() || null,
    })
    // 标签用既有的幂等接口逐条挂上（临时条目默认没有标签）
    const failedTags: string[] = []
    for (const tagId of tempTagIds.value) {
      try {
        await upsertEntryTag(created.id, tagId, { rating: null })
      } catch {
        failedTags.push(String(tagId))
      }
    }
    if (tempNote.value.trim()) {
      notes.value = { ...notes.value, [created.id]: tempNote.value.trim() }
    }
    tempEntries.value = [...tempEntries.value, created]
    selectedIds.value = [...selectedIds.value, created.id]
    preview.value = null
    exported.value = false
    const name = created.title
    resetTempForm()
    infoMessage.value =
      failedTags.length > 0
        ? `已新建仅分享条目「${name}」，但有 ${failedTags.length} 个标签挂载失败`
        : `已新建仅分享条目「${name}」`
  } catch (error) {
    tempError.value = describeApiError(error, '新建仅分享条目失败')
  } finally {
    tempBusy.value = false
  }
}

/* ---- 临时条目处置 ---- */

async function promoteTemp(entry: Entry): Promise<void> {
  try {
    await promoteTemporaryEntry(entry.id)
    tempEntries.value = tempEntries.value.filter((item) => item.id !== entry.id)
    infoMessage.value = `已将「${entry.title}」保存到库中`
    emit('changed')
  } catch (error) {
    errorMessage.value = describeApiError(error, '保存到库失败')
  }
}

async function discardTemp(entry: Entry): Promise<void> {
  try {
    await discardTemporaryEntry(entry.id)
  } catch (error) {
    errorMessage.value = describeApiError(error, '丢弃临时条目失败')
  } finally {
    tempEntries.value = tempEntries.value.filter((item) => item.id !== entry.id)
    selectedIds.value = selectedIds.value.filter((id) => id !== entry.id)
  }
}

async function promoteAllTemp(): Promise<void> {
  for (const entry of [...tempEntries.value]) {
    await promoteTemp(entry)
  }
}

async function discardAllTemp(): Promise<void> {
  for (const entry of [...tempEntries.value]) {
    await discardTemp(entry)
  }
}

/** 关闭对话框：未处置的临时条目直接丢弃，不留在库里 */
async function handleClose(): Promise<void> {
  for (const entry of [...tempEntries.value]) {
    try {
      await discardTemporaryEntry(entry.id)
    } catch {
      // 清理失败不影响关闭
    }
  }
  emit('close')
}

async function runPreview(): Promise<void> {
  // 已经预览过时，再点一次就收起预览
  if (preview.value) {
    preview.value = null
    expanded.value = []
    infoMessage.value = ''
    return
  }
  if (selectedIds.value.length === 0) {
    errorMessage.value = '至少选择一个条目'
    return
  }
  loadingPreview.value = true
  errorMessage.value = ''
  try {
    preview.value = await previewShareExport(selectedIds.value, includeCovers.value, notePayload.value)
    expanded.value = []
    infoMessage.value = `分享包将包含 ${preview.value.entries.length} 个条目`
  } catch (error) {
    errorMessage.value = describeApiError(error, '无法预览分享包内容')
  } finally {
    loadingPreview.value = false
  }
}

async function runExport(): Promise<void> {
  if (selectedIds.value.length === 0) {
    errorMessage.value = '至少选择一个条目'
    return
  }
  exporting.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    const blob = await exportSharePackage(selectedIds.value, includeCovers.value, notePayload.value)
    // 桌面端弹「另存为」让用户选路径再写盘；浏览器端退化为下载
    const saved = await saveBlobWithDialog(blob, 'hamsterbox.hbox', '仓鼠盒分享包 (*.hbox)')
    if (!saved.saved) {
      infoMessage.value = saved.message
      return
    }
    exported.value = true
    infoMessage.value = saved.message
  } catch (error) {
    errorMessage.value = describeApiError(error, '导出失败')
  } finally {
    exporting.value = false
  }
}
</script>

<template>
  <AppDialog title="导出分享包" wide @close="handleClose">
    <p v-if="errorMessage" class="banner error">{{ errorMessage }}</p>
    <p v-if="infoMessage" class="banner info">{{ infoMessage }}</p>

    <div class="toolbar">
      <span class="faint">已选 {{ selectedIds.length }} / {{ allEntries.length }} 个条目</span>
      <button class="link" type="button" @click="selectAll">
        {{ allSelected ? '全不选' : '全选' }}
      </button>
    </div>

    <!-- 条目列表：可勾选、可写寄语 -->
    <div class="picker">
      <div v-for="entry in allEntries" :key="entry.id" class="row-wrap">
        <div class="row">
          <input
            type="checkbox"
            :checked="selectedIds.includes(entry.id)"
            :aria-label="`选择 ${entry.title}`"
            @change="toggle(entry.id)"
          />
          <button class="row-main" type="button" @click="toggle(entry.id)">
            <span class="name">{{ entry.title }}</span>
            <span class="badge">{{ entryTypesLabel(entry) }}</span>
            <span v-if="entry.lifecycle_state === 'temporary'" class="badge warn">仅分享</span>
          </button>
          <button
            class="note-toggle"
            :class="{ on: Boolean(notes[entry.id]?.trim()) }"
            type="button"
            @click="toggleNote(entry.id)"
          >
            寄语{{ notes[entry.id]?.trim() ? ' ✓' : '' }}
          </button>
        </div>

        <div v-if="noteOpen.includes(entry.id)" class="note-editor">
          <textarea
            v-model="notes[entry.id]"
            class="field"
            rows="2"
            :maxlength="MAX_NOTE_LENGTH"
            placeholder="写给对方的寄语（可选，只随分享包发送，不修改本地评价）"
          />
          <span class="faint">{{ (notes[entry.id] ?? '').length }} / {{ MAX_NOTE_LENGTH }}</span>
        </div>
      </div>
    </div>

    <!-- 新建仅分享条目 -->
    <div class="temp-bar">
      <button class="btn" type="button" @click="showTempForm = !showTempForm">
        {{ showTempForm ? '收起新建表单' : '＋ 新建仅分享条目' }}
      </button>
      <span class="faint">仅用于分享，不出现在列表；导出后可选择保存到库或丢弃；不绑定文件</span>
    </div>

    <form v-if="showTempForm" class="temp-form" @submit.prevent="createTempEntry">
      <input v-model="tempTitle" class="field" maxlength="200" placeholder="标题（必填）" />
      <div class="temp-types" role="group" aria-label="仅分享条目的类型（可多选）">
        <button
          v-for="option in ENTRY_TYPE_OPTIONS"
          :key="option.value"
          class="type-chip"
          :class="{ active: tempTypes.includes(option.value) }"
          type="button"
          @click="toggleTempType(option.value)"
        >
          {{ option.label }}
        </button>
      </div>
      <textarea v-model="tempDescription" class="field" rows="2" placeholder="简介（可选）" />
      <div v-if="tagRefs.length > 0" class="temp-tags">
        <span class="faint">标签（可选）</span>
        <button
          v-for="tag in tagRefs"
          :key="tag.id"
          class="tag-chip"
          :class="{ active: tempTagIds.includes(tag.id) }"
          type="button"
          @click="toggleTempTag(tag.id)"
        >
          {{ tag.name }}
        </button>
      </div>
      <textarea
        v-model="tempNote"
        class="field"
        rows="2"
        :maxlength="MAX_NOTE_LENGTH"
        placeholder="寄语（可选，会作为该临时条目的寄语一起导出）"
      />
      <p v-if="tempError" class="form-error">{{ tempError }}</p>
      <div class="temp-actions">
        <button class="btn" type="button" @click="resetTempForm">取消</button>
        <button class="btn btn-primary" type="submit" :disabled="tempBusy">
          {{ tempBusy ? '创建中…' : '创建仅分享条目' }}
        </button>
      </div>
    </form>

    <label class="option">
      <input v-model="includeCovers" type="checkbox" @change="preview = null" />
      <span>附带封面</span>
      <span class="faint">取消勾选后包内不含封面图片，其余元数据不变</span>
    </label>

    <!-- 导出完成后的临时条目处理 -->
    <div v-if="exported && tempEntries.length > 0" class="promote-box">
      <p class="promote-title">分享包已生成。以下仅分享条目是否保存到库中？</p>
      <ul class="promote-list">
        <li v-for="entry in tempEntries" :key="entry.id" class="promote-row">
          <span class="name">{{ entry.title }}</span>
          <button class="btn btn-primary" type="button" @click="promoteTemp(entry)">保存到库</button>
          <button class="btn btn-ghost" type="button" @click="discardTemp(entry)">丢弃</button>
        </li>
      </ul>
      <div class="promote-actions">
        <button class="btn" type="button" @click="promoteAllTemp">全部保存</button>
        <button class="btn btn-ghost" type="button" @click="discardAllTemp">全部丢弃</button>
      </div>
    </div>

    <p v-if="preview" class="faint">
      以下为将要写入分享包的内容，请检查是否有不想分享的简介、评价或标签。
    </p>

    <div v-if="preview" class="preview">
      <ul class="preview-list">
        <li v-for="item in preview.entries" :key="item.share_id" class="snapshot">
          <button class="snapshot-head" type="button" @click="toggleExpand(item.share_id)">
            <span class="caret">{{ expanded.includes(item.share_id) ? '▾' : '▸' }}</span>
            <span class="snapshot-title">{{ item.title }}</span>
            <span class="badge">{{ typeText(item) }}</span>
            <span v-if="item.cover" class="badge ok">含封面</span>
          </button>

          <div v-if="expanded.includes(item.share_id)" class="snapshot-body">
            <p class="kv"><span class="k">简介</span><span class="v">{{ item.description || '（无）' }}</span></p>
            <p class="kv">
              <span class="k">评价</span>
              <span class="v">{{ item.source_review || '（无）' }}</span>
            </p>
            <p class="kv">
              <span class="k">寄语</span>
              <span class="v">{{ item.share_note || '（无）' }}</span>
            </p>
            <div class="kv">
              <span class="k">标签</span>
              <span class="v tags">
                <span v-if="item.tags.length === 0" class="faint">（无）</span>
                <span v-for="tag in item.tags" :key="tag.tag_ref" class="tag">
                  {{ tag.name }}
                  <span v-if="tagRatingOf(item, tag.tag_ref) !== null" class="rating">
                    {{ tagRatingOf(item, tag.tag_ref) }} 分
                  </span>
                </span>
              </span>
            </div>
            <div class="kv">
              <span class="k">资源</span>
              <span class="v tags">
                <span v-if="item.resources.length === 0" class="faint">（无）</span>
                <span v-for="res in item.resources" :key="res.share_id" class="tag">
                  {{ res.file_name }}
                </span>
              </span>
            </div>
          </div>
        </li>
      </ul>
    </div>

    <template #footer>
      <button class="btn" type="button" :disabled="loadingPreview" @click="runPreview">
        {{ loadingPreview ? '检查中…' : preview ? '收起预览' : '查看包内容' }}
      </button>
      <button class="btn btn-primary" type="button" :disabled="exporting" @click="runExport">
        {{ exporting ? '导出中…' : '导出 .hbox' }}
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

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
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

.picker {
  max-height: 30vh;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.row-wrap {
  border-bottom: 1px solid var(--border);
}

.row-wrap:last-child {
  border-bottom: none;
}

.row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
}

.row:hover {
  background: var(--panel-alt);
}

.row-main {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
  padding: 0;
  border: none;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.badge.warn {
  background: var(--warn-soft);
  color: var(--warn-ink);
}

.note-toggle {
  flex: none;
  padding: 2px 8px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: transparent;
  color: var(--text-faint);
  font-size: 11.5px;
  cursor: pointer;
}

.note-toggle.on {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-soft);
}

.note-editor {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 0 10px 8px 34px;
}

.note-editor .field {
  resize: vertical;
}

/* ---- 仅分享条目 ---- */

.temp-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.temp-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-alt);
}

.temp-types,
.temp-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.type-chip,
.tag-chip {
  padding: 3px 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: transparent;
  color: var(--text-dim);
  font-size: 12px;
  cursor: pointer;
}

.type-chip.active,
.tag-chip.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.form-error {
  color: var(--danger-ink);
  font-size: 12.5px;
}

.temp-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

.option {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
}

/* ---- 临时条目处置 ---- */

.promote-box {
  padding: 8px 10px;
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  font-size: 12.5px;
}

.promote-title {
  margin-bottom: 4px;
}

.promote-list {
  margin: 0 0 6px;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.promote-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.promote-actions {
  display: flex;
  gap: 6px;
}

/* ---- 预览 ---- */

.preview {
  padding: 8px 10px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--panel-alt);
}

.preview-list {
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 30vh;
  overflow-y: auto;
}

.snapshot {
  border-bottom: 1px solid var(--border);
}

.snapshot:last-child {
  border-bottom: none;
}

.snapshot-head {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 6px 2px;
  border: none;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.snapshot-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}

.caret {
  color: var(--text-faint);
  font-size: 10px;
}

.badge.ok {
  background: var(--success-soft);
  color: var(--success-ink);
}

.snapshot-body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 4px 10px 10px 22px;
  font-size: 12.5px;
}

.kv {
  display: flex;
  gap: 8px;
  margin: 0;
}

.k {
  flex: none;
  width: 40px;
  color: var(--text-faint);
}

.v {
  flex: 1;
  min-width: 0;
  white-space: pre-wrap;
  word-break: break-word;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.tag {
  padding: 1px 7px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--panel);
  font-size: 12px;
}

.rating {
  color: var(--accent);
}
</style>
