<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import {
  createResource,
  deleteEntry,
  deleteEntryCover,
  deleteResource,
  getEntry,
  listEntryTags,
  recheckResource,
  removeEntryTag,
  updateEntry,
  uploadEntryCover,
  upsertEntryTag,
} from '../api/client'
import { hasBridge, openResource, pickFiles, waitForBridge } from '../bridge'
import {
  AVAILABILITY_LABELS,
  ENTRY_TYPE_OPTIONS,
  entryTypesLabel,
  entryTypesOf,
} from '../constants/labels'
import EmptyState from '../components/EmptyState.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import RatingScale from '../components/RatingScale.vue'
import ResourceDeleteDialog from '../components/ResourceDeleteDialog.vue'
import TagChip from '../components/TagChip.vue'
import TagPicker from '../components/TagPicker.vue'
import type {
  Entry,
  EntryDetail,
  EntryUpdatePayload,
  EntryTag,
  EntryType,
  Resource,
  TagCategory,
  TagRef,
} from '../types/api'
import { describeApiError } from '../utils/error'
import {
  COVER_MAX_BYTES,
  COVER_MIME_TYPES,
  entryCoverGradient,
  entryCoverUrl,
  forgetCoverMissing,
  markCoverMissing,
} from '../utils/cover'
import { formatBytes, formatDateTime } from '../utils/format'

/**
 * 详情视图（三栏里的右栏）。
 *
 * 数据来源：
 * - GET /api/entries/{id}           → 条目详情，响应里已带 resources
 * - GET /api/entries/{id}/tags      → 标签与评分
 * 两个请求并行发出，避免串行等待。
 *
 * 所有写操作都走"先请求、成功后改本地状态"，失败时保留原状并显示错误，
 * 避免乐观更新在 409/422 时把界面改成与后端不一致的样子。
 */
const props = withDefaults(
  defineProps<{
    entry: Entry
    /** 标签分类，用于给标签胶囊取颜色（Tag 自身没有颜色） */
    categories: TagCategory[]
    /** 全量标签（带分类颜色），"添加标签"面板用 */
    tagRefs: TagRef[]
    /** pane：普通详情栏的新版大封面布局；drawer：星图浮层保持原有紧凑样式 */
    variant?: 'pane' | 'drawer'
  }>(),
  { variant: 'pane' },
)

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'removed'): void
  /** 条目被编辑后通知上层刷新列表与标题 */
  (e: 'updated', entry: Entry): void
}>()

const resources = ref<Resource[]>([])
const entryTags = ref<EntryTag[]>([])
const loading = ref(false)
/** 完整详情：列表接口不返回个人评价，简介/评价以这里为准 */
const detailRecord = ref<EntryDetail | null>(null)

/**
 * 能不能调原生文件选择器。
 *
 * 只有 PyWebView 窗口里 window.pywebview 才存在；浏览器里 File API 不暴露绝对路径，
 * 后端又必须存绝对路径，所以在浏览器里这个功能本质上无法工作，只能明确告知用户。
 *
 * 注意不能在 setup 里一次性取 hasBridge()：pywebview 注入 api 的时机晚于组件挂载，
 * 那样会把桌面环境误判成浏览器。这里先取一次，再等 pywebviewready 事件兜底。
 */
const bridgeReady = ref(hasBridge())

onMounted(async () => {
  if (!bridgeReady.value) {
    bridgeReady.value = await waitForBridge(3000)
  }
})
const errorMessage = ref('')
const infoMessage = ref('')
const confirmRemove = ref(false)
const busy = ref(false)

const typeLabel = computed(() => entryTypesLabel(props.entry))
const isDrawer = computed(() => props.variant === 'drawer')
const displayDescription = computed(() => detailRecord.value?.description ?? props.entry.description)
const displayReview = computed(() => detailRecord.value?.review ?? props.entry.review ?? null)

const usedTagIds = computed(() => entryTags.value.map((item) => item.tag_id))

/** 分类 id → 颜色，标签胶囊渲染用 */
const categoryColors = computed(() => {
  const map = new Map<number, string | null>()
  for (const category of props.categories) {
    map.set(category.id, category.color)
  }
  return map
})

function colorOf(categoryId: number): string | null {
  return categoryColors.value.get(categoryId) ?? null
}

/* ---- 读取 ---- */

async function loadAll() {
  loading.value = true
  errorMessage.value = ''
  try {
    const [entryDetail, tags] = await Promise.all([
      getEntry(props.entry.id),
      listEntryTags(props.entry.id),
    ])
    detailRecord.value = entryDetail
    resources.value = entryDetail.resources
    entryTags.value = tags
    // 详情响应带 has_cover，是判断"有没有封面"最准确的一手来源
    coverPresent.value = entryDetail.has_cover ?? false
  } catch (error) {
    errorMessage.value = describeApiError(error, '无法加载条目详情')
    detailRecord.value = null
    resources.value = []
    entryTags.value = []
  } finally {
    loading.value = false
  }
}

/* 注意：监听必须放在所有 ref 声明之后。
 * watch 的 immediate 会在 setup 阶段同步执行回调，若回调里访问了尚未初始化的
 * const ref，会抛 ReferenceError（暂时性死区），组件 mount 失败 —— 详情栏会变成空白。 */

/* ---- 编辑条目 ---- */

const editing = ref(false)
const editTitle = ref('')
const editTypes = ref<EntryType[]>(['other'])
const editDescription = ref('')
const editReview = ref('')
const editError = ref('')
const saving = ref(false)

function startEdit() {
  editTitle.value = props.entry.title
  editTypes.value = entryTypesOf(props.entry)
  editDescription.value = displayDescription.value ?? ''
  editReview.value = displayReview.value ?? ''
  editError.value = ''
  editing.value = true
}

/** 体裁复选：至少保留一个 */
function toggleEditType(type: EntryType): void {
  if (editTypes.value.includes(type)) {
    if (editTypes.value.length === 1) {
      return
    }
    editTypes.value = editTypes.value.filter((item) => item !== type)
  } else {
    editTypes.value = [...editTypes.value, type]
  }
}

function cancelEdit() {
  editing.value = false
  editError.value = ''
}

async function saveEdit() {
  const title = editTitle.value.trim()
  if (title.length === 0) {
    editError.value = '标题不能为空'
    return
  }
  if (title.length > 200) {
    editError.value = '标题最多 200 个字符'
    return
  }
  if (editDescription.value.length > 20000) {
    editError.value = '简介最多 20000 个字符'
    return
  }
  if (!isDrawer.value && editReview.value.length > 10000) {
    editError.value = '个人评价最多 10000 个字符'
    return
  }

  saving.value = true
  editError.value = ''
  try {
    const payload: EntryUpdatePayload = {
      title,
      description: editDescription.value.trim() || null,
      // 多体裁：第一项是主类型；后端会保证 types[0] === type
      type: editTypes.value[0],
      types: editTypes.value,
    }
    // 星图浮层保持旧行为，不改它没有展示的字段
    if (!isDrawer.value) {
      payload.review = editReview.value.trim() || null
    }
    const updated = await updateEntry(props.entry.id, payload)
    if (detailRecord.value) {
      detailRecord.value = { ...detailRecord.value, ...updated }
    }
    editing.value = false
    emit('updated', updated)
  } catch (error) {
    editError.value = describeApiError(error, '保存失败')
  } finally {
    saving.value = false
  }
}

/* ---- 标签 ---- */

const tagPickerOpen = ref(false)

function ratingOf(tagId: number): number | null {
  return entryTags.value.find((item) => item.tag_id === tagId)?.rating ?? null
}

/** PUT 是幂等的：不存在则建关系，存在则只更新评分 */
async function changeRating(entryTag: EntryTag, value: number | null) {
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    const updated = await upsertEntryTag(props.entry.id, entryTag.tag_id, { rating: value })
    const index = entryTags.value.findIndex((item) => item.tag_id === entryTag.tag_id)
    if (index >= 0) {
      entryTags.value.splice(index, 1, updated)
    } else {
      entryTags.value.push(updated)
    }
    // 标签/评分变化会影响筛选与星图的交集，通知上层刷新
    emit('updated', props.entry)
  } catch (error) {
    errorMessage.value = describeApiError(error, '评分保存失败')
  }
}

/** 添加标签：只建关系不评分，评分留空由用户稍后再打 */
async function addTag(tagId: number) {
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    const created = await upsertEntryTag(props.entry.id, tagId, { rating: null })
    if (!entryTags.value.some((item) => item.tag_id === tagId)) {
      entryTags.value.push(created)
    }
    if (entryTags.value.length > 0 && !tagPickerOpen.value) {
      tagPickerOpen.value = true
    }
    emit('updated', props.entry)
  } catch (error) {
    errorMessage.value = describeApiError(error, '添加标签失败')
  }
}

/** 移出标签：只删关系，标签定义仍在，其他条目不受影响 */
async function removeTag(entryTag: EntryTag) {
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    await removeEntryTag(props.entry.id, entryTag.tag_id)
    entryTags.value = entryTags.value.filter((item) => item.tag_id !== entryTag.tag_id)
    emit('updated', props.entry)
  } catch (error) {
    errorMessage.value = describeApiError(error, '移出标签失败')
  }
}

/* ---- 封面 ---- */

const coverBusy = ref(false)
const coverError = ref(false)
const coverInput = ref<HTMLInputElement | null>(null)

/**
 * 是否有封面。
 *
 * 从列表点进来的条目可能不带 `has_cover`（列表项模型没有该字段），
 * 所以这里维护本地状态：先按 props 猜，`loadAll()` 拿到详情后以详情为准，
 * 上传/清除后再同步更新。
 */
const coverPresent = ref(props.entry.has_cover ?? false)

const showCoverImage = computed(() => coverPresent.value && !coverError.value)

function onCoverError(): void {
  coverError.value = true
  markCoverMissing(props.entry.id)
}

watch(
  () => [props.entry.id, props.entry.updated_at],
  () => {
    coverError.value = false
    if (props.entry.has_cover !== undefined) {
      coverPresent.value = props.entry.has_cover
    }
  },
)

/** 占位渐变色：与卡片/瓦片保持一致，用条目 id 派生并随主题明暗自适应 */
const coverPlaceholderStyle = computed(() => ({
  backgroundImage: entryCoverGradient(props.entry.id),
}))

async function chooseCover(): Promise<void> {
  coverInput.value?.click()
}

/**
 * 选中文件后：前端先挡明显不合适的（类型、大小），再以原始字节 PUT 给后端。
 * 后端会按文件头魔数再校验一次并以副本形式保存，所以浏览器窗口里也能用。
 */
async function onCoverPicked(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) {
    return
  }

  errorMessage.value = ''
  infoMessage.value = ''

  if (!(COVER_MIME_TYPES as readonly string[]).includes(file.type)) {
    errorMessage.value = '只支持 PNG、JPEG 或 WebP 格式的图片'
    return
  }
  if (file.size > COVER_MAX_BYTES) {
    errorMessage.value = `封面图片不能超过 ${COVER_MAX_BYTES / (1024 * 1024)} MiB`
    return
  }

  coverBusy.value = true
  try {
    const bytes = await file.arrayBuffer()
    const updated = await uploadEntryCover(props.entry.id, bytes, file.type)
    forgetCoverMissing(props.entry.id)
    coverError.value = false
    coverPresent.value = true
    infoMessage.value = '封面已更新'
    emit('updated', updated)
  } catch (error) {
    errorMessage.value = describeApiError(error, '上传封面失败')
  } finally {
    coverBusy.value = false
  }
}

async function clearCover(): Promise<void> {
  errorMessage.value = ''
  infoMessage.value = ''
  coverBusy.value = true
  try {
    await deleteEntryCover(props.entry.id)
    markCoverMissing(props.entry.id)
    coverPresent.value = false
    const updated = await getEntry(props.entry.id)
    infoMessage.value = '封面已清除'
    emit('updated', updated)
  } catch (error) {
    errorMessage.value = describeApiError(error, '清除封面失败')
  } finally {
    coverBusy.value = false
  }
}

/* ---- 资源 ---- */

const resourceBusyId = ref<number | null>(null)
const confirmDetachId = ref<number | null>(null)

/** 删除模式：逐文件勾选后交给 ResourceDeleteDialog 做二次确认 */
const deleteMode = ref(false)
const deleteSelected = ref<number[]>([])
const showDeleteDialog = ref(false)

const allDeleteSelected = computed(
  () => resources.value.length > 0 && deleteSelected.value.length === resources.value.length,
)

function toggleDeleteMode(): void {
  deleteMode.value = !deleteMode.value
  deleteSelected.value = []
  confirmDetachId.value = null
}

function toggleDeleteSelect(resourceId: number): void {
  deleteSelected.value = deleteSelected.value.includes(resourceId)
    ? deleteSelected.value.filter((id) => id !== resourceId)
    : [...deleteSelected.value, resourceId]
}

function toggleSelectAllForDelete(): void {
  deleteSelected.value = allDeleteSelected.value
    ? []
    : resources.value.map((item) => item.id)
}

function handleDeleted(): void {
  showDeleteDialog.value = false
  deleteMode.value = false
  deleteSelected.value = []
  infoMessage.value = '已把所选文件移入系统回收站'
  void loadAll()
}

async function addFiles() {
  errorMessage.value = ''
  infoMessage.value = ''

  if (!bridgeReady.value) {
    errorMessage.value =
      '添加关联文件需要在桌面窗口中操作：运行 python desktop/launcher.py，在弹出窗口里点「添加文件」。\n' +
      '浏览器出于安全限制不会暴露文件的真实路径，后端无法保存关联。'
    return
  }

  let picked: string[]
  try {
    picked = await pickFiles()
  } catch (error) {
    errorMessage.value = describeApiError(error, '无法打开文件选择器')
    return
  }

  if (picked.length === 0) {
    infoMessage.value = '没有选择文件'
    return
  }

  const added: string[] = []
  const failed: string[] = []
  for (const path of picked) {
    // 路径只来自原生选择器；这里仅取文件名用于显示，不拼接路径
    const fileName = path.split(/[\\/]/).pop() ?? path
    try {
      await createResource(props.entry.id, { path, file_name: fileName })
      added.push(fileName)
    } catch (error) {
      failed.push(`${fileName}：${describeApiError(error, '关联失败')}`)
    }
  }

  // 无论成败都刷新一次，让成功的那部分立即显示出来
  await loadAll()

  if (added.length > 0) {
    infoMessage.value = `已关联 ${added.length} 个文件`
  }
  if (failed.length > 0) {
    const prefix =
      added.length > 0 ? `另有 ${failed.length} 个文件未关联：\n` : `${failed.length} 个文件未关联：\n`
    errorMessage.value = prefix + failed.join('\n')
  }
}

async function open(resource: Resource) {
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    const result = await openResource(resource.id)
    if (!result.ok) {
      errorMessage.value = `${result.message ?? '无法打开文件'}${result.error ? `（${result.error}）` : ''}`
    }
  } catch (error) {
    errorMessage.value = describeApiError(error, '打开文件失败')
  }
}

/** 重新检测：文件不存在不算失败，后端返回 availability='missing' 与 changed 标记 */
async function recheck(resource: Resource) {
  errorMessage.value = ''
  infoMessage.value = ''
  resourceBusyId.value = resource.id
  try {
    const result = await recheckResource(resource.id)
    const index = resources.value.findIndex((item) => item.id === resource.id)
    if (index >= 0) {
      const { changed, ...rest } = result
      resources.value.splice(index, 1, rest)
      infoMessage.value = changed
        ? '状态已更新：' + AVAILABILITY_LABELS[rest.availability]
        : '状态没有变化：' + AVAILABILITY_LABELS[rest.availability]
    }
  } catch (error) {
    errorMessage.value = describeApiError(error, '重新检测失败')
  } finally {
    resourceBusyId.value = null
  }
}

/** 解除关联：只删数据库记录，不删除磁盘文件 */
async function detach(resource: Resource) {
  errorMessage.value = ''
  infoMessage.value = ''
  resourceBusyId.value = resource.id
  try {
    await deleteResource(props.entry.id, resource.id)
    resources.value = resources.value.filter((item) => item.id !== resource.id)
    infoMessage.value = `已解除与「${resource.file_name}」的关联，磁盘文件未改动`
  } catch (error) {
    errorMessage.value = describeApiError(error, '解除关联失败')
  } finally {
    resourceBusyId.value = null
    confirmDetachId.value = null
  }
}

/* ---- 移出库 ---- */

async function removeEntry() {
  busy.value = true
  errorMessage.value = ''
  try {
    await deleteEntry(props.entry.id)
    emit('removed')
  } catch (error) {
    errorMessage.value = describeApiError(error, '移出库失败')
  } finally {
    busy.value = false
    confirmRemove.value = false
  }
}

/* 放在最后：此时所有 ref 都已初始化，immediate 回调访问它们才是安全的 */
watch(
  () => props.entry.id,
  () => {
    confirmRemove.value = false
    confirmDetachId.value = null
    tagPickerOpen.value = false
    editing.value = false
    infoMessage.value = ''
    void loadAll()
  },
  { immediate: true },
)
</script>

<template>
  <div class="detail">
    <header class="header">
      <div class="heading">
        <h2 class="title">{{ entry.title }}</h2>
        <p class="faint">
          {{ typeLabel }} · 更新于 {{ formatDateTime(entry.updated_at) }}
        </p>
      </div>
      <div class="header-actions">
        <button v-if="!editing" class="btn" type="button" @click="startEdit">编辑</button>
        <button class="btn btn-ghost" type="button" title="关闭详情" @click="emit('close')">
          ×
        </button>
      </div>
    </header>

    <div class="scroll">
      <ErrorBanner v-if="errorMessage" :message="errorMessage" @retry="loadAll" />
      <p v-if="infoMessage" class="info">{{ infoMessage }}</p>

      <!-- 编辑表单 -->
      <form v-if="editing" class="edit-form" @submit.prevent="saveEdit">
        <label class="field-label">
          标题
          <input v-model="editTitle" class="field" />
        </label>
        <div class="field-label">
          <span>类型（可多选）</span>
          <div class="type-picker" role="group" aria-label="条目类型（可多选）">
            <button
              v-for="option in ENTRY_TYPE_OPTIONS"
              :key="option.value"
              class="type-chip"
              :class="{ active: editTypes.includes(option.value) }"
              type="button"
              :aria-pressed="editTypes.includes(option.value)"
              @click="toggleEditType(option.value)"
            >
              {{ option.label }}
            </button>
          </div>
        </div>
        <label class="field-label">
          简介
          <textarea v-model="editDescription" class="field" rows="3" />
        </label>
        <label v-if="!isDrawer" class="field-label">
          个人评价
          <textarea
            v-model="editReview"
            class="field"
            rows="4"
            placeholder="记录你当时的看法和评价（可选）"
          />
        </label>
        <p v-if="editError" class="form-error">{{ editError }}</p>
        <div class="form-actions">
          <button class="btn" type="button" :disabled="saving" @click="cancelEdit">取消</button>
          <button class="btn btn-primary" type="submit" :disabled="saving">
            {{ saving ? '保存中…' : '保存' }}
          </button>
        </div>
      </form>

      <!-- 普通详情栏：大封面在左、标签与评分在右；星图浮层沿用原来的上下顺序 -->
      <div class="media-layout" :class="isDrawer ? 'media-drawer' : 'media-pane'">
      <!-- 标签与评分 -->
      <section class="section tags-section">
        <div class="section-head">
          <h3 class="section-title">标签与评分（1–10 分）</h3>
          <button
            class="btn"
            type="button"
            @click="tagPickerOpen = !tagPickerOpen"
          >
            {{ tagPickerOpen ? '收起' : '添加标签' }}
          </button>
        </div>

        <TagPicker
          v-if="tagPickerOpen"
          :tags="tagRefs"
          :categories="categories"
          :used-tag-ids="usedTagIds"
          @pick="addTag"
          @close="tagPickerOpen = false"
        />

        <p v-if="loading" class="faint">加载中…</p>

        <p v-else-if="entryTags.length === 0" class="faint">
          这个条目还没有标签。点「添加标签」把已有的标签挂上来，评分可以之后再打。
        </p>

        <ul v-else class="tag-list">
          <li v-for="item in entryTags" :key="item.tag_id" class="tag-row">
            <TagChip :name="item.tag_name" :color="colorOf(item.category_id)" />
            <RatingScale :rating="ratingOf(item.tag_id)" @change="changeRating(item, $event)" />
            <button
              class="remove-tag"
              type="button"
              title="从这个条目移出该标签（不影响标签本身）"
              @click="removeTag(item)"
            >
              移出
            </button>
          </li>
        </ul>
      </section>

      <!-- 封面 -->
      <section class="section cover-section">
        <div class="section-head">
          <h3 class="section-title">封面</h3>
        </div>
        <div class="cover-row">
          <div class="cover-preview" :style="coverPlaceholderStyle">
            <img
              v-if="showCoverImage"
              class="cover-img"
              :src="entryCoverUrl(entry)"
              :alt="entry.title"
              @error="onCoverError"
            />
            <span v-else class="cover-initial">{{ entry.title.slice(0, 1) }}</span>
          </div>
          <div class="cover-actions">
            <div class="cover-buttons">
              <input
                ref="coverInput"
                class="file-input"
                type="file"
                accept="image/png,image/jpeg,image/webp"
                @change="onCoverPicked"
              />
              <button class="btn" type="button" :disabled="coverBusy" @click="chooseCover">
                {{ coverBusy ? '处理中…' : coverPresent ? '更换封面' : '设置封面' }}
              </button>
              <button
                v-if="coverPresent"
                class="btn btn-ghost"
                type="button"
                :disabled="coverBusy"
                @click="clearCover"
              >
                清除封面
              </button>
            </div>
            <p class="faint">
              支持 PNG、JPEG、WebP，最大 {{ COVER_MAX_BYTES / (1024 * 1024) }} MiB。
              上传后由软件保存一份副本，原文件不受影响。
            </p>
          </div>
        </div>
      </section>
      </div>

      <!-- 简介 -->
      <section class="section">
        <h3 class="section-title">简介</h3>
        <p v-if="displayDescription" class="description">{{ displayDescription }}</p>
        <p v-else class="faint">暂无简介</p>
        <div v-if="!isDrawer" class="review-block">
          <h4 class="review-title">个人评价</h4>
          <p v-if="displayReview" class="description review-text">{{ displayReview }}</p>
          <p v-else class="faint">还没有写下个人评价，点右上角「编辑」记录你当时的看法。</p>
        </div>
      </section>

      <!-- 关联文件 -->
      <section class="section">
        <div class="section-head">
          <h3 class="section-title">关联文件</h3>
          <div class="head-actions">
            <span v-if="!bridgeReady" class="faint" title="需要桌面窗口才能拿到文件真实路径">
              浏览器中不可用
            </span>
            <button
              class="btn"
              type="button"
              :disabled="resources.length === 0"
              @click="toggleDeleteMode"
            >
              {{ deleteMode ? '退出删除' : '删除文件' }}
            </button>
            <button class="btn" type="button" @click="addFiles">添加文件</button>
          </div>
        </div>

        <div v-if="deleteMode" class="delete-bar">
          <span class="faint">
            勾选要删除的文件：已选 {{ deleteSelected.length }} / {{ resources.length }}
          </span>
          <button class="link" type="button" @click="toggleSelectAllForDelete">
            {{ allDeleteSelected ? '全不选' : '全选' }}
          </button>
          <button
            class="btn btn-danger"
            type="button"
            :disabled="deleteSelected.length === 0"
            @click="showDeleteDialog = true"
          >
            删除所选（{{ deleteSelected.length }}）
          </button>
        </div>

        <p v-if="loading" class="faint">加载中…</p>

        <EmptyState
          v-else-if="resources.length === 0"
          title="还没有关联文件"
          description="点击「添加文件」把硬盘上的文件挂到这个条目上。文件留在原位置，软件只记录路径。"
        />

        <ul v-else class="resource-list">
          <li v-for="resource in resources" :key="resource.id" class="resource-item">
            <div class="resource-row">
              <input
                v-if="deleteMode"
                type="checkbox"
                :checked="deleteSelected.includes(resource.id)"
                :aria-label="`选择 ${resource.file_name}`"
                @change="toggleDeleteSelect(resource.id)"
              />
              <div class="resource-main">
                <span class="resource-name" :title="resource.file_name">
                  {{ resource.file_name }}
                </span>
                <span class="faint">
                  {{ resource.extension || '—' }} · {{ formatBytes(resource.size_bytes) }}
                </span>
              </div>
              <span class="availability" :class="resource.availability">
                {{ AVAILABILITY_LABELS[resource.availability] }}
              </span>
              <button
                class="btn"
                type="button"
                :disabled="resource.availability !== 'present'"
                @click="open(resource)"
              >
                打开
              </button>
              <button
                class="btn"
                type="button"
                :disabled="resourceBusyId === resource.id"
                @click="recheck(resource)"
              >
                {{ resourceBusyId === resource.id ? '检测中…' : '重新检测' }}
              </button>
              <button
                v-if="confirmDetachId !== resource.id"
                class="btn btn-ghost"
                type="button"
                @click="confirmDetachId = resource.id"
              >
                解除关联
              </button>
            </div>

            <div v-if="confirmDetachId === resource.id" class="detach-confirm">
              <span>
                确认解除与「{{ resource.file_name }}」的关联？只删记录，磁盘文件不会被删除。
              </span>
              <button class="btn" type="button" @click="confirmDetachId = null">取消</button>
              <button
                class="btn btn-danger"
                type="button"
                :disabled="resourceBusyId === resource.id"
                @click="detach(resource)"
              >
                确认解除
              </button>
            </div>
          </li>
        </ul>
      </section>
    </div>

    <footer class="footer">
      <template v-if="!confirmRemove">
        <button class="btn btn-danger" type="button" @click="confirmRemove = true">
          移出库
        </button>
        <span class="faint">只从软件里移除记录，不会删除磁盘文件。</span>
      </template>

      <template v-else>
        <div class="confirm">
          <p class="confirm-text">
            确认把「{{ entry.title }}」移出库？磁盘上的文件不会被删除。
          </p>
          <div class="confirm-actions">
            <button class="btn" type="button" :disabled="busy" @click="confirmRemove = false">
              取消
            </button>
            <button class="btn btn-danger" type="button" :disabled="busy" @click="removeEntry">
              {{ busy ? '处理中…' : '确认移出' }}
            </button>
          </div>
        </div>
      </template>
    </footer>

    <ResourceDeleteDialog
      v-if="showDeleteDialog"
      :resource-ids="deleteSelected"
      @close="showDeleteDialog = false"
      @done="handleDeleted"
    />
  </div>
</template>

<style scoped>
.detail {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.delete-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 10px;
  border: 1px solid var(--danger-border);
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
}

.delete-bar .faint {
  color: var(--danger-ink);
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

.header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 16px;
  border-bottom: 1px solid var(--border);
}

.heading {
  min-width: 0;
}

.title {
  font-size: 17px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}

.scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.info {
  padding: 8px 12px;
  border: 1px solid var(--success-border);
  border-radius: var(--radius-sm);
  background: var(--success-soft);
  color: var(--success-ink);
  font-size: 12.5px;
}

.section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.section-title {
  font-size: 13px;
  color: var(--text-dim);
  font-weight: 600;
}

/* ---- 详情顶部：普通详情栏大封面在左、标签评分在右；星图浮层保持上下顺序 ---- */

.media-layout {
  min-width: 0;
}

.media-drawer {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.media-pane {
  display: grid;
  grid-template-columns: clamp(176px, 23%, 232px) minmax(0, 1fr);
  gap: 24px;
  align-items: start;
}

.media-pane .cover-section {
  grid-column: 1;
  grid-row: 1;
  min-width: 0;
}

.media-pane .tags-section {
  grid-column: 2;
  grid-row: 1;
  min-width: 0;
}

.media-pane .cover-row {
  flex-direction: column;
  align-items: stretch;
  gap: 10px;
}

.media-pane .cover-preview {
  width: 100%;
  height: auto;
  aspect-ratio: 3 / 4;
  border-radius: var(--radius);
}

.media-pane .cover-initial {
  font-size: 56px;
}

.media-pane .cover-actions {
  gap: 8px;
}

.media-pane .cover-buttons {
  flex-wrap: wrap;
}

/* ---- 封面 ---- */

.cover-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.cover-preview {
  flex: none;
  width: 72px;
  height: 96px;
  border-radius: var(--radius-sm);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

.cover-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.cover-initial {
  color: var(--cover-initial-color);
  font-size: 28px;
  font-weight: 600;
  text-shadow: 0 1px 2px rgb(0 0 0 / 12%);
}

.cover-actions {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cover-buttons {
  display: flex;
  gap: 6px;
}

.file-input {
  display: none;
}

/* ---- 编辑表单 ---- */

.edit-form {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel-alt);
}

.field-label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  color: var(--text-dim);
  font-size: 12px;
}

/* 类型复选：与筛选栏的类型胶囊同款外观 */
.type-picker {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.type-chip {
  padding: 3px 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: transparent;
  color: var(--text-dim);
  font-size: 12px;
  cursor: pointer;
}

.type-chip:hover {
  border-color: var(--border-strong);
}

.type-chip.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.form-error {
  color: var(--danger);
  font-size: 12px;
  white-space: pre-line;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

/* ---- 标签 ---- */

.tag-list,
.resource-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.tag-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.remove-tag {
  padding: 2px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-faint);
  font-size: 12px;
}

.remove-tag:hover {
  border-color: var(--danger-border);
  background: var(--danger-soft);
  color: var(--danger);
}

/* ---- 资源 ---- */

.resource-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.resource-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel);
  flex-wrap: wrap;
}

.resource-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.resource-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.availability {
  padding: 0 6px;
  border-radius: var(--radius-sm);
  font-size: 12px;
  background: var(--panel-alt);
  color: var(--text-dim);
}

.availability.missing {
  background: var(--danger-soft);
  color: var(--danger);
}

.detach-confirm {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 10px;
  border: 1px solid var(--danger-border);
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger-ink);
  font-size: 12.5px;
}

.description {
  color: var(--text);
  white-space: pre-wrap;
}

.review-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 4px;
  padding-top: 12px;
  border-top: 1px dashed var(--border);
}

.review-title {
  margin: 0;
  font-size: 12.5px;
  color: var(--text-dim);
  font-weight: 600;
}

.review-text {
  color: var(--text);
}

/* ---- 底部 ---- */

.footer {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border-top: 1px solid var(--border);
  background: var(--panel-alt);
}

.confirm {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.confirm-text {
  color: var(--danger-ink);
  font-size: 13px;
}

.confirm-actions {
  display: flex;
  gap: 8px;
}
</style>
