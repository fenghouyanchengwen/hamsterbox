<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import {
  clearSearchHistory,
  createEntry,
  deleteEntry,
  getSearchHistory,
  listEntries,
  recordSearchHistory,
} from '../api/client'
import { appearance, setEntryLayout, type EntryLayout } from '../appearance'
import { USE_MOCK } from '../config'
import { ENTRY_TYPE_OPTIONS } from '../constants/labels'
import EmptyState from '../components/EmptyState.vue'
import EntryCard from '../components/EntryCard.vue'
import EntryTile from '../components/EntryTile.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import FilterBar from '../components/FilterBar.vue'
import LoadingSkeleton from '../components/LoadingSkeleton.vue'
import ShareExportDialog from '../components/ShareExportDialog.vue'
import ShareImportDialog from '../components/ShareImportDialog.vue'
import BatchTagDialog from '../components/BatchTagDialog.vue'
import StarMesh from '../components/StarMesh.vue'
import EntryDetailView from './EntryDetailView.vue'
import type { Entry, EntryType, SortKey, TagCategory, TagRef } from '../types/api'
import { describeApiError } from '../utils/error'

/**
 * 列表视图（三栏里的中间那栏）。
 *
 * 职责：拉数据、管筛选条件、按四种状态渲染。
 * 它不负责"选中哪个条目"的展示，选中结果通过 select 事件交给 App。
 */
const props = defineProps<{
  /** 全部标签，已带所属分类的颜色，用于显示筛选条件 */
  tagRefs: TagRef[]
  /** 标签分类，批量打标签时需要按分类分组 */
  categories: TagCategory[]
  selectedTagIds: number[]
  selectedId: number | null
  /** 父组件把它加一，本组件就重新拉一次列表（移出库后刷新用） */
  refreshToken: number
  /** 是否处于「立体星图」视图；由 App 持有，决定是否隐藏普通详情栏 */
  starMode: boolean
}>()

const emit = defineEmits<{
  (e: 'select', entry: Entry): void
  (e: 'remove-tag', tagId: number): void
  /** 导入可能新增标签，通知上层刷新分类与标签 */
  (e: 'changed'): void
  /** 主界面切换列表 / 立体星图 */
  (e: 'star-mode-change', value: boolean): void
  /** 星图浮层里的详情写入后，通知上层刷新列表与星图 */
  (e: 'entry-updated', entry: Entry): void
  /** 星图浮层里把条目移出库后，通知上层清理选中态 */
  (e: 'entry-removed'): void
}>()

const keyword = ref('')
const appliedKeyword = ref('')
const sort = ref<SortKey>('updated_desc')
const selectedTypes = ref<EntryType[]>([])
const ratingMin = ref<number | null>(null)
const history = ref<string[]>([])
const entries = ref<Entry[]>([])
const total = ref(0)
const loading = ref(false)
const errorMessage = ref('')
/** 星图展开后通过「查看详情」打开的浮层条目；不参与主布局的详情栏 */
const starDetailEntry = ref<Entry | null>(null)

/** 列表 / 图标视图，来自设置页的外观选项 */
const layout = computed(() => appearance.value.entryLayout)

function setStarMode(enabled: boolean): void {
  if (enabled) {
    // 星图不参与批量选择，进入时清掉批量态，避免列表与星图状态混淆
    batchMode.value = false
    batchSelected.value = []
    batchSummary.value = ''
    confirmBatchRemove.value = false
  }
  emit('star-mode-change', enabled)
}

function openStarDetail(entry: Entry): void {
  starDetailEntry.value = entry
}

function closeStarDetail(): void {
  starDetailEntry.value = null
}

function handleStarDetailUpdated(entry: Entry): void {
  if (starDetailEntry.value?.id === entry.id) {
    starDetailEntry.value = entry
  }
  emit('entry-updated', entry)
}

function handleStarDetailRemoved(): void {
  starDetailEntry.value = null
  emit('entry-removed')
}

watch(
  () => props.starMode,
  (active) => {
    if (!active) {
      starDetailEntry.value = null
    }
  },
)

/** 列表 / 图标布局切换：主界面入口与设置页共用 appearance.entryLayout */
function chooseLayout(value: EntryLayout): void {
  if (props.starMode) {
    setStarMode(false)
  }
  setEntryLayout(value)
}

// 星图选项只在勾选标签或体裁后出现；两类筛选都清空时自动退回普通列表
watch(
  () => props.selectedTagIds.length + selectedTypes.value.length,
  (count) => {
    if (count === 0 && props.starMode) {
      setStarMode(false)
    }
  },
)

const showExport = ref(false)
const showImport = ref(false)

/* ---- 批量选择 ---- */

const batchMode = ref(false)
const batchSelected = ref<number[]>([])
const showBatchTag = ref(false)
const batchBusy = ref(false)
const batchSummary = ref('')
const confirmBatchRemove = ref(false)

const allBatchSelected = computed(
  () => entries.value.length > 0 && batchSelected.value.length === entries.value.length,
)

function toggleBatchMode(): void {
  batchMode.value = !batchMode.value
  batchSelected.value = []
  batchSummary.value = ''
  confirmBatchRemove.value = false
}

function handleEntryClick(entry: Entry): void {
  if (!batchMode.value) {
    emit('select', entry)
    return
  }
  batchSelected.value = batchSelected.value.includes(entry.id)
    ? batchSelected.value.filter((id) => id !== entry.id)
    : [...batchSelected.value, entry.id]
}

function toggleSelectAll(): void {
  batchSelected.value = allBatchSelected.value ? [] : entries.value.map((entry) => entry.id)
}

function handleBatchTagDone(): void {
  showBatchTag.value = false
  batchSummary.value = `已为 ${batchSelected.value.length} 个条目添加标签`
  void load()
  emit('changed')
}

/** 批量移出库：没有批量接口，逐条调用 DELETE，并汇总失败项 */
async function batchRemove(): Promise<void> {
  batchBusy.value = true
  batchSummary.value = ''
  let ok = 0
  const failed: string[] = []
  for (const entryId of batchSelected.value) {
    try {
      await deleteEntry(entryId)
      ok += 1
    } catch (error) {
      failed.push(`条目 ${entryId}：${describeApiError(error, '失败')}`)
    }
  }
  batchBusy.value = false
  confirmBatchRemove.value = false
  batchSelected.value = []
  batchMode.value = false
  batchSummary.value =
    failed.length === 0 ? `已移出 ${ok} 个条目` : `移出 ${ok} 个，失败 ${failed.length} 个`
  if (failed.length > 0) {
    errorMessage.value = failed.join('\n')
  }
  await load()
  emit('changed')
}

function handleImported(): void {
  showImport.value = false
  void load()
  emit('changed')
}

const activeTags = computed(() =>
  props.tagRefs.filter((tag) => props.selectedTagIds.includes(tag.id)),
)

const isFiltered = computed(
  () =>
    appliedKeyword.value !== '' ||
    props.selectedTagIds.length > 0 ||
    selectedTypes.value.length > 0 ||
    ratingMin.value !== null,
)

/* ---- 拉列表 ---- */

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    const page = await listEntries({
      q: appliedKeyword.value || undefined,
      type: selectedTypes.value.length > 0 ? selectedTypes.value : undefined,
      tag_id: props.selectedTagIds.length > 0 ? props.selectedTagIds : undefined,
      rating_min: ratingMin.value ?? undefined,
      sort: sort.value,
      page: 1,
      page_size: 50,
    })
    entries.value = page.items
    total.value = page.total
  } catch (error) {
    entries.value = []
    total.value = 0
    errorMessage.value = describeApiError(error, '无法加载条目列表')
  } finally {
    loading.value = false
  }
}

/* ---- 搜索防抖：输入停顿 250ms 才真正发请求，避免每敲一个字打一次接口 ---- */

let debounceTimer: number | undefined

watch(keyword, (value) => {
  window.clearTimeout(debounceTimer)
  debounceTimer = window.setTimeout(() => {
    appliedKeyword.value = value.trim()
  }, 250)
})

watch(
  [
    appliedKeyword,
    sort,
    () => props.selectedTagIds.join(','),
    () => selectedTypes.value.join(','),
    ratingMin,
    () => props.refreshToken,
  ],
  () => {
    void load()
  },
)

/* 停止输入后把关键词记入搜索历史 */
watch(appliedKeyword, (value) => {
  if (!value) {
    return
  }
  void recordSearchHistory(value).then((items) => {
    history.value = items
  })
})

function pickHistory(value: string) {
  keyword.value = value
  appliedKeyword.value = value
}

async function clearHistory() {
  await clearSearchHistory()
  history.value = []
}

onMounted(async () => {
  void load()
  history.value = await getSearchHistory()
})

/* ---- 新建条目 ---- */

const showForm = ref(false)
const formTitle = ref('')
const formType = ref<EntryType>('book')
const formDescription = ref('')
const formError = ref('')
const submitting = ref(false)

function openForm() {
  showForm.value = true
  formError.value = ''
}

function closeForm() {
  showForm.value = false
  formTitle.value = ''
  formDescription.value = ''
  formError.value = ''
}

async function submitForm() {
  const title = formTitle.value.trim()
  if (title.length === 0) {
    formError.value = '标题不能为空'
    return
  }
  if (title.length > 200) {
    formError.value = '标题最多 200 个字符'
    return
  }
  if (formDescription.value.length > 20000) {
    formError.value = '简介最多 20000 个字符'
    return
  }

  submitting.value = true
  formError.value = ''
  try {
    const created = await createEntry({
      title,
      type: formType.value,
      description: formDescription.value.trim() || null,
    })
    closeForm()
    await load()
    emit('select', created)
  } catch (error) {
    formError.value = describeApiError(error, '创建失败')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="library">
    <header class="header">
      <div class="heading">
        <h2 class="heading-title">
          {{ starMode ? '立体星图' : appliedKeyword ? `搜索“${appliedKeyword}”` : '全部条目' }}
        </h2>
        <p class="faint">
          <template v-if="starMode">
            <span>点击原点/条目探索星图 · 拖动旋转 · 详情浮层查看</span>
          </template>
          <template v-else>
            <span v-if="loading">加载中…</span>
            <span v-else>共 {{ total }} 个条目</span>
            <span v-if="USE_MOCK" class="mock-badge">演示数据</span>
          </template>
        </p>
      </div>
      <div class="header-actions">
        <div class="view-switch" role="group" aria-label="条目视图布局">
          <button
            class="view-btn"
            :class="{ active: !starMode && layout === 'list' }"
            type="button"
            title="列表视图"
            :aria-pressed="!starMode && layout === 'list'"
            @click="chooseLayout('list')"
          >
            列表
          </button>
          <button
            class="view-btn"
            :class="{ active: !starMode && layout === 'grid' }"
            type="button"
            title="图标视图（封面网格）"
            :aria-pressed="!starMode && layout === 'grid'"
            @click="chooseLayout('grid')"
          >
            图标
          </button>
        </div>
        <button
          v-if="!starMode"
          class="btn"
          :class="{ 'btn-primary': batchMode }"
          type="button"
          @click="toggleBatchMode"
        >
          {{ batchMode ? '退出批量' : '批量' }}
        </button>
        <button class="btn" type="button" @click="showExport = true">导出</button>
        <button class="btn" type="button" @click="showImport = true">导入</button>
        <button class="btn btn-primary" type="button" @click="openForm">新建条目</button>
      </div>
    </header>

    <FilterBar
      :keyword="keyword"
      :sort="sort"
      :active-tags="activeTags"
      :types="selectedTypes"
      :rating-min="ratingMin"
      :history="history"
      @update:keyword="keyword = $event"
      @update:sort="sort = $event"
      @update:types="selectedTypes = $event"
      @update:rating-min="ratingMin = $event"
      @pick-history="pickHistory"
      @clear-history="clearHistory"
      @remove-tag="emit('remove-tag', $event)"
    >
      <template #after-types>
        <button
          v-if="activeTags.length === 0 && selectedTypes.length > 0"
          class="star-toggle"
          :class="{ active: starMode }"
          type="button"
          :title="starMode ? '返回普通列表' : '用当前体裁筛选结果生成立体星图'"
          @click="setStarMode(!starMode)"
        >
          <span aria-hidden="true">{{ starMode ? '←' : '✦' }}</span>
          {{ starMode ? '返回列表' : '星图' }}
        </button>
      </template>
      <template #after-active-tags>
        <button
          v-if="activeTags.length > 0"
          class="star-toggle"
          :class="{ active: starMode }"
          type="button"
          :title="starMode ? '返回普通列表' : '用当前标签筛选结果生成立体星图'"
          @click="setStarMode(!starMode)"
        >
          <span aria-hidden="true">{{ starMode ? '←' : '✦' }}</span>
          {{ starMode ? '返回列表' : '星图' }}
        </button>
      </template>
    </FilterBar>

    <form v-if="showForm" class="create-form" @submit.prevent="submitForm">
      <input v-model="formTitle" class="field" placeholder="标题，例如 三体（全集）" />
      <select v-model="formType" class="field">
        <option v-for="option in ENTRY_TYPE_OPTIONS" :key="option.value" :value="option.value">
          {{ option.label }}
        </option>
      </select>
      <textarea v-model="formDescription" class="field" rows="2" placeholder="简介（可选）" />
      <p v-if="formError" class="form-error">{{ formError }}</p>
      <div class="form-actions">
        <button class="btn" type="button" :disabled="submitting" @click="closeForm">取消</button>
        <button class="btn btn-primary" type="submit" :disabled="submitting">
          {{ submitting ? '创建中…' : '创建' }}
        </button>
      </div>
    </form>

    <div class="body" :class="{ 'star-body': starMode }">
      <template v-if="starMode">
        <StarMesh
          :selected-tags="activeTags"
          :tag-refs="tagRefs"
          :keyword="appliedKeyword"
          :types="selectedTypes"
          :rating-min="ratingMin"
          :refresh-token="refreshToken"
          @show-detail="openStarDetail"
        />
        <div
          v-if="starDetailEntry"
          class="star-detail-layer"
          @click.self="closeStarDetail"
        >
          <div class="star-detail-drawer">
            <EntryDetailView
              :entry="starDetailEntry"
              :categories="categories"
              :tag-refs="tagRefs"
              @close="closeStarDetail"
              @updated="handleStarDetailUpdated"
              @removed="handleStarDetailRemoved"
            />
          </div>
        </div>
      </template>

      <template v-else>
        <!-- 状态一：加载中 -->
        <LoadingSkeleton v-if="loading && entries.length === 0" :rows="4" />

        <!-- 状态二：出错 -->
        <ErrorBanner v-else-if="errorMessage" :message="errorMessage" @retry="load" />

        <!-- 状态三：空 -->
        <EmptyState
          v-else-if="entries.length === 0"
          :title="isFiltered ? '没有匹配的条目' : '还没有条目'"
          :description="
            isFiltered
              ? '当前筛选条件下没有找到条目，换个关键词或清掉标签筛选试试。'
              : '点击「新建条目」，把硬盘上的一个作品记录下来。'
          "
          :action-text="isFiltered ? undefined : '新建条目'"
          @action="openForm"
        />

        <!-- 状态四：有数据。按设置里的条目视图切换列表 / 图标 -->
        <div v-else class="list" :class="layout">
          <template v-if="layout === 'grid'">
            <EntryTile
              v-for="entry in entries"
              :key="entry.id"
              :entry="entry"
              :selected="entry.id === props.selectedId"
              :selectable="batchMode"
              :checked="batchSelected.includes(entry.id)"
              @select="handleEntryClick"
            />
          </template>
          <template v-else>
            <EntryCard
              v-for="entry in entries"
              :key="entry.id"
              :entry="entry"
              :selected="entry.id === props.selectedId"
              :selectable="batchMode"
              :checked="batchSelected.includes(entry.id)"
              @select="handleEntryClick"
            />
          </template>
        </div>
      </template>
    </div>

    <!-- 批量操作条 -->
    <div v-if="batchMode && !starMode" class="batch-bar">
      <span class="faint">已选 {{ batchSelected.length }} / {{ entries.length }}</span>
      <button class="link" type="button" @click="toggleSelectAll">
        {{ allBatchSelected ? '全不选' : '全选' }}
      </button>
      <span v-if="batchSummary" class="batch-summary">{{ batchSummary }}</span>
      <span class="spacer" />
      <button
        class="btn"
        type="button"
        :disabled="batchSelected.length === 0"
        @click="showBatchTag = true"
      >
        批量打标签
      </button>
      <button
        v-if="!confirmBatchRemove"
        class="btn btn-danger"
        type="button"
        :disabled="batchSelected.length === 0"
        @click="confirmBatchRemove = true"
      >
        批量移出库
      </button>
      <template v-else>
        <span class="danger-text">确认移出这 {{ batchSelected.length }} 个条目？只删记录，不删文件。</span>
        <button class="btn" type="button" :disabled="batchBusy" @click="confirmBatchRemove = false">
          取消
        </button>
        <button class="btn btn-danger" type="button" :disabled="batchBusy" @click="batchRemove">
          {{ batchBusy ? '处理中…' : '确认移出' }}
        </button>
      </template>
    </div>

    <ShareExportDialog v-if="showExport" :entries="entries" @close="showExport = false" />
    <ShareImportDialog
      v-if="showImport"
      @close="showImport = false"
      @imported="handleImported"
    />
    <BatchTagDialog
      v-if="showBatchTag"
      :entry-ids="batchSelected"
      :tags="tagRefs"
      :categories="categories"
      @close="showBatchTag = false"
      @done="handleBatchTagDone"
    />
  </div>
</template>

<style scoped>
.library {
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  min-height: 0;
}

.header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

/* 标题区允许收缩；窗口窄时让按钮整行下移，而不是把标题挤成两行 */
.heading {
  min-width: 0;
}

.heading-title {
  font-size: 16px;
  white-space: nowrap;
}

.mock-badge {
  margin-left: 8px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--warn-soft);
  color: var(--warn-ink);
  font-size: 11px;
}

.create-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel-alt);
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

.body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

/* 星图视图自己管理滚轮缩放，不滚动列表 */
.body.star-body {
  display: flex;
  position: relative;
  overflow: hidden;
}

.star-detail-layer {
  position: absolute;
  inset: 0;
  z-index: 5;
}

.star-detail-drawer {
  position: absolute;
  top: 56px;
  right: 14px;
  bottom: 58px;
  width: 440px;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: 16px;
  background: var(--panel);
  box-shadow: 0 22px 60px rgb(0 0 0 / 40%);
}

.list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-bottom: 16px;
}

/* 图标视图：按封面网格排布，一屏能看到更多条目 */
.list.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(112px, 1fr));
  gap: 10px;
  align-items: start;
}

.header-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  flex: none;
}

/* 主界面列表 / 图标布局切换（与设置页共用 appearance.entryLayout） */
.view-switch {
  display: inline-flex;
  padding: 2px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-alt);
}

.view-btn {
  padding: 4px 9px;
  border: 0;
  border-radius: calc(var(--radius-sm) - 2px);
  background: transparent;
  color: var(--text-dim);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition:
    background 0.16s,
    color 0.16s;
}

.view-btn:hover {
  color: var(--text);
}

.view-btn.active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}

/* 星图入口：放在已选标签那一行的最右侧，仅在有标签筛选时出现 */
.star-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: auto;
  padding: 4px 11px;
  border: 1px solid var(--accent);
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition:
    background 0.16s,
    color 0.16s,
    filter 0.16s;
}

.star-toggle:hover {
  filter: brightness(1.02);
}

.star-toggle.active {
  background: var(--accent);
  color: #fff;
}

/* ---- 批量操作条 ---- */

.batch-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 10px;
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  font-size: 12.5px;
}

.batch-summary {
  color: var(--success-ink);
}

.spacer {
  flex: 1;
}

.danger-text {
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
  background: var(--panel);
}
</style>
