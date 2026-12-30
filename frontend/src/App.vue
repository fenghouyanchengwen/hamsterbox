<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { getHealth, listTagCategories, listTags } from './api/client'
import { appearance } from './appearance'
import EmptyState from './components/EmptyState.vue'
import TagChip from './components/TagChip.vue'
import { USE_MOCK } from './config'
import type { Entry, Tag, TagCategory, TagRef } from './types/api'
import EntryDetailView from './views/EntryDetailView.vue'
import LibraryView from './views/LibraryView.vue'
import RecycleBinView from './views/RecycleBinView.vue'
import SettingsView from './views/SettingsView.vue'
import StatsView from './views/StatsView.vue'

/**
 * 应用外壳：侧栏 + 列表 + 详情 三栏。
 *
 * 状态集中在这里的理由：条目"选中"这件事跨了两栏（列表里选、详情里看），
 * 标签筛选也跨了两栏（侧栏里点、列表里生效），所以由 App 持有，
 * 其余组件通过 props 拿、通过事件报。
 */

type Pane = 'library' | 'recycle' | 'settings' | 'stats'

const pane = ref<Pane>('library')
const selectedEntry = ref<Entry | null>(null)
/** 星图视图：由 LibraryView 上报，用于让星图占满列表+详情两栏 */
const libraryStarMode = ref(false)
/** 星图模式始终占满列表+详情两栏；详情改由星图内的浮层抽屉展示 */
const starExpanded = computed(() => libraryStarMode.value)

/**
 * 图标视图下、还没选中条目时，让条目总览占满「列表 + 详情」两栏；
 * 一旦选中某个条目就收缩回默认列表宽度，右侧出现详情（与星图模式互不干扰）。
 */
const gridExpanded = computed(
  () =>
    pane.value === 'library' &&
    appearance.value.entryLayout === 'grid' &&
    selectedEntry.value === null &&
    !libraryStarMode.value,
)
const selectedTagIds = ref<number[]>([])
const categories = ref<TagCategory[]>([])
const tags = ref<Tag[]>([])
const backendStatus = ref<'checking' | 'ok' | 'down'>('checking')
/** 加一就触发列表刷新，用于移出库之后 */
const refreshToken = ref(0)

onMounted(async () => {
  try {
    const health = await getHealth()
    backendStatus.value = health.status === 'ok' ? 'ok' : 'down'
  } catch {
    backendStatus.value = 'down'
  }

  await loadTaxonomy()
})

/** 分类与标签：启动时加载一次，标签管理里改完后由 changed 事件再拉一次 */
async function loadTaxonomy() {
  try {
    const [categoryList, tagList] = await Promise.all([listTagCategories(), listTags()])
    categories.value = categoryList
    tags.value = tagList
  } catch {
    categories.value = []
    tags.value = []
  }
}

/** Tag 没有颜色，颜色在分类上，这里把两者拼成界面用的视图对象 */
const tagRefs = computed<TagRef[]>(() => {
  const colors = new Map<number, string | null>()
  for (const category of categories.value) {
    colors.set(category.id, category.color)
  }
  return tags.value.map((tag) => ({
    id: tag.id,
    category_id: tag.category_id,
    name: tag.name,
    color: colors.get(tag.category_id) ?? null,
  }))
})

/**
 * 侧栏只列分类，点开才显示该分类下的标签。
 *
 * 排序用 `localeCompare(..., 'zh-Hans-CN')`，中文按拼音首字母排，英文按字母排，
 * 这样"内容题材 / 进度与状态 / 未分类标签"不会因为插入顺序而忽上忽下。
 */
const collator = new Intl.Collator('zh-Hans-CN')

const sortedCategories = computed(() =>
  [...categories.value].sort((left, right) => collator.compare(left.name, right.name)),
)

/** 分类 id → 该分类下按首字母排序的标签 */
function tagsOf(categoryId: number): TagRef[] {
  return tagRefs.value
    .filter((tag) => tag.category_id === categoryId)
    .sort((left, right) => collator.compare(left.name, right.name))
}

/** 当前展开了哪些分类；默认全部收起 */
const expandedCategoryIds = ref<number[]>([])

function isExpanded(categoryId: number): boolean {
  return expandedCategoryIds.value.includes(categoryId)
}

function toggleCategory(categoryId: number): void {
  expandedCategoryIds.value = isExpanded(categoryId)
    ? expandedCategoryIds.value.filter((id) => id !== categoryId)
    : [...expandedCategoryIds.value, categoryId]
}

/** 某个分类下是否有被选中的标签，用于给分类行加高亮 */
function hasSelectedTag(categoryId: number): boolean {
  return selectedTagIds.value.some((tagId) =>
    tagRefs.value.some((tag) => tag.id === tagId && tag.category_id === categoryId),
  )
}

const backendLabel = computed(() => {
  if (backendStatus.value === 'checking') {
    return '检测中'
  }
  return backendStatus.value === 'ok' ? '后端已连接' : '后端未启动'
})

/** 点在已选中的标签上就是取消筛选，所以用"切换"而不是"添加" */
function toggleTag(tagId: number) {
  const willSelect = !selectedTagIds.value.includes(tagId)
  selectedTagIds.value = willSelect
    ? [...selectedTagIds.value, tagId]
    : selectedTagIds.value.filter((id) => id !== tagId)

  // 选中标签时把它所在的分类展开，否则用户会看不到自己刚点的那个标签
  if (willSelect) {
    const categoryId = tagRefs.value.find((tag) => tag.id === tagId)?.category_id
    if (categoryId !== undefined && !isExpanded(categoryId)) {
      expandedCategoryIds.value = [...expandedCategoryIds.value, categoryId]
    }
  }
}

function selectEntry(entry: Entry) {
  selectedEntry.value = entry
  pane.value = 'library'
}

/** 条目被移出库后：关掉详情，并让列表重新拉一次 */
function handleRemoved() {
  selectedEntry.value = null
  refreshToken.value += 1
}

/** 条目编辑保存后：同步详情栏标题，并让列表刷新 */
function handleUpdated(entry: Entry) {
  selectedEntry.value = entry
  refreshToken.value += 1
}
</script>

<template>
  <div class="shell">
    <!-- 第一栏：侧栏 -->
    <aside class="sidebar">
      <div class="brand">
        <span class="logo">🐹</span>
        <span class="brand-name">仓鼠盒</span>
      </div>

      <nav class="nav">
        <button
          class="nav-item"
          :class="{ active: pane === 'library' }"
          type="button"
          @click="pane = 'library'"
        >
          全部条目
        </button>
        <button
          class="nav-item"
          :class="{ active: pane === 'recycle' }"
          type="button"
          @click="pane = 'recycle'"
        >
          回收站
        </button>
        <button
          class="nav-item"
          :class="{ active: pane === 'settings' }"
          type="button"
          @click="pane = 'settings'"
        >
          设置
        </button>
        <button
          class="nav-item"
          :class="{ active: pane === 'stats' }"
          type="button"
          @click="pane = 'stats'"
        >
          统计
        </button>
      </nav>

      <div class="tags-section">
        <p v-if="categories.length === 0" class="faint">还没有标签分类</p>

        <div v-for="category in sortedCategories" :key="category.id" class="category">
          <button
            class="category-row"
            :class="{ expanded: isExpanded(category.id), marked: hasSelectedTag(category.id) }"
            type="button"
            :title="isExpanded(category.id) ? '收起该分类' : '展开该分类'"
            @click="toggleCategory(category.id)"
          >
            <span
              class="category-rail"
              :style="{ backgroundColor: category.color ?? 'var(--border-strong)' }"
            />
            <span class="category-name">{{ category.name }}</span>
            <span class="category-count">{{ tagsOf(category.id).length }}</span>
            <span class="category-arrow" aria-hidden="true">
              {{ isExpanded(category.id) ? '▾' : '▸' }}
            </span>
          </button>

          <div v-if="isExpanded(category.id)" class="tag-list">
            <TagChip
              v-for="tag in tagsOf(category.id)"
              :key="tag.id"
              :name="tag.name"
              :color="tag.color"
              :active="selectedTagIds.includes(tag.id)"
              @click="toggleTag(tag.id)"
            />
            <p v-if="tagsOf(category.id).length === 0" class="faint empty-hint">暂无标签</p>
          </div>
        </div>
      </div>

      <footer class="sidebar-footer">
        <span class="status-dot" :class="backendStatus" />
        <span class="faint">{{ backendLabel }}</span>
        <span v-if="USE_MOCK" class="mock">演示数据</span>
      </footer>
    </aside>

    <!-- 第二、三栏：列表 + 详情；设置页占满这两栏 -->
    <template v-if="pane === 'library'">
      <section class="list-pane" :class="{ 'star-expanded': starExpanded, expanded: gridExpanded }">
        <LibraryView
          :tag-refs="tagRefs"
          :categories="categories"
          :selected-tag-ids="selectedTagIds"
          :selected-id="selectedEntry ? selectedEntry.id : null"
          :refresh-token="refreshToken"
          :star-mode="libraryStarMode"
          @select="selectEntry"
          @remove-tag="toggleTag"
          @changed="loadTaxonomy"
          @star-mode-change="libraryStarMode = $event"
          @entry-updated="handleUpdated"
          @entry-removed="handleRemoved"
        />
      </section>

      <section v-if="!starExpanded && !gridExpanded" class="detail-pane">
        <EntryDetailView
          v-if="selectedEntry"
          :entry="selectedEntry"
          :categories="categories"
          :tag-refs="tagRefs"
          @close="selectedEntry = null"
          @removed="handleRemoved"
          @updated="handleUpdated"
        />
        <EmptyState
          v-else
          title="还没有选中条目"
          description="从中间列表点一张卡片，这里会显示它的标签评分、简介和关联文件。"
        />
      </section>
    </template>

    <section v-else-if="pane === 'recycle'" class="settings-pane">
      <RecycleBinView @changed="refreshToken += 1" />
    </section>

    <section v-else-if="pane === 'stats'" class="settings-pane">
      <StatsView :tag-refs="tagRefs" />
    </section>

    <section v-else class="settings-pane">
      <SettingsView @changed="loadTaxonomy" />
    </section>
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  height: 100%;
  overflow: hidden;
}

.sidebar {
  flex: none;
  width: var(--sidebar-width);
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 16px 12px;
  border-right: 1px solid var(--border);
  background: var(--panel);
}

.brand {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 4px;
}

.logo {
  font-size: 20px;
  line-height: 1;
}

.brand-name {
  font-size: 15px;
  font-weight: 600;
}

.nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.nav-item {
  padding: 7px 10px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-dim);
  text-align: left;
}

.nav-item:hover {
  background: var(--panel-alt);
}

.nav-item.active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}

.tags-section {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

/* 分类行：左侧同样用分类颜色的半圆，整行可点，点开才展开标签 */
.category {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.category-row {
  display: flex;
  align-items: stretch;
  gap: 6px;
  width: 100%;
  min-height: 26px;
  padding: 0 6px 0 0;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-dim);
  font-size: 12.5px;
  text-align: left;
  overflow: hidden;
}

.category-row:hover {
  background: var(--panel-alt);
}

.category-row.expanded {
  color: var(--text);
}

/* 有标签在筛选中时给个左侧竖条提示，但不用强调色盖掉分类本身的颜色 */
.category-row.marked {
  background: var(--accent-soft);
}

.category-rail {
  flex: none;
  width: 8px;
  align-self: stretch;
  border-radius: 999px 0 0 999px;
}

.category-name {
  flex: 1;
  min-width: 0;
  align-self: center;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.category-count {
  align-self: center;
  color: var(--text-faint);
  font-size: 11px;
}

.category-arrow {
  align-self: center;
  width: 12px;
  color: var(--text-faint);
  font-size: 10px;
  text-align: center;
}

.tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 2px 4px 6px 10px;
}

.empty-hint {
  padding: 0 4px;
}

.sidebar-footer {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 4px 0;
  border-top: 1px solid var(--border);
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--text-faint);
  flex: none;
}

.status-dot.ok {
  background: var(--success);
}

.status-dot.down {
  background: var(--danger);
}

.mock {
  margin-left: auto;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--warn-soft);
  color: var(--warn-ink);
  font-size: 11px;
}

.list-pane {
  flex: none;
  width: var(--list-width);
  min-height: 0;
  border-right: 1px solid var(--border);
  background: var(--bg);
}

/* 星图模式下未选中条目时，把详情栏让给星图，避免只在 380px 里挤 */
.list-pane.star-expanded {
  flex: 1;
  width: auto;
  min-width: 0;
  border-right: none;
}

/* 图标视图且未选中条目：总览铺满两栏，详情栏暂时不渲染 */
.list-pane.expanded {
  flex: 1;
  width: auto;
  min-width: 0;
  border-right: none;
}

.detail-pane {
  flex: 1;
  min-width: 0;
  min-height: 0;
  background: var(--panel);
}

/* 设置页占满列表 + 详情两栏，避免挤在 380px 的列表栏里 */
.settings-pane {
  flex: 1;
  min-width: 0;
  min-height: 0;
  background: var(--bg);
}
</style>
