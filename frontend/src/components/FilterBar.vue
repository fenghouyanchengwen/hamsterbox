<script setup lang="ts">
import { computed, ref } from 'vue'

import { ENTRY_TYPE_OPTIONS, SORT_OPTIONS } from '../constants/labels'
import type { EntryType, SortKey, TagRatingRange, TagRef } from '../types/api'
import TagChip from './TagChip.vue'
import TagRangeSlider from './TagRangeSlider.vue'

/** 检索与筛选栏：关键词、类型、评分下限、排序、标签与历史。组件不保管状态。 */
const props = defineProps<{
  keyword: string
  sort: SortKey
  activeTags: TagRef[]
  types: EntryType[]
  ratingMin: number | null
  history: string[]
  /** 已选标签各自的评分范围；未出现的标签按"不限"处理 */
  tagRanges: Record<number, TagRatingRange>
}>()

const emit = defineEmits<{
  (e: 'update:keyword', value: string): void
  (e: 'update:sort', value: SortKey): void
  (e: 'update:types', value: EntryType[]): void
  (e: 'update:ratingMin', value: number | null): void
  (e: 'pick-history', value: string): void
  (e: 'clear-history'): void
  (e: 'remove-tag', tagId: number): void
  (e: 'update:tag-range', tagId: number, range: TagRatingRange): void
  /** 按回车或点「搜索」时才真正发起检索（输入过程中不发请求） */
  (e: 'search'): void
}>()

const RATING_OPTIONS = [6, 8, 9]

/** 当前展开评分范围的标签（同一时间只展开一个，保持整行不那么臃肿） */
const expandedTagId = ref<number | null>(null)

const showHistory = computed(() => props.keyword.trim() === '' && props.history.length > 0)

function rangeOf(tagId: number): TagRatingRange {
  return props.tagRanges[tagId] ?? { min: 1, max: 10 }
}

function isRangeFiltered(tagId: number): boolean {
  const range = rangeOf(tagId)
  return range.min > 1 || range.max < 10
}

/** 标签名后的文本：当前筛选范围 */
function rangeLabel(tagId: number): string {
  const { min, max } = rangeOf(tagId)
  if (min <= 1 && max >= 10) {
    return '评分不限'
  }
  if (min <= 1) {
    return `评分 ≤ ${max}`
  }
  if (max >= 10) {
    return `评分 ≥ ${min}`
  }
  return `评分 ${min}–${max}`
}

function toggleExpand(tagId: number): void {
  expandedTagId.value = expandedTagId.value === tagId ? null : tagId
}

function handleRangeChange(tagId: number, range: TagRatingRange): void {
  emit('update:tag-range', tagId, range)
}

function handleKeyword(event: Event) {
  emit('update:keyword', (event.target as HTMLInputElement).value)
}

function handleSort(event: Event) {
  emit('update:sort', (event.target as HTMLSelectElement).value as SortKey)
}

function handleRating(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  emit('update:ratingMin', value === '' ? null : Number(value))
}

function toggleType(type: EntryType) {
  const next = props.types.includes(type)
    ? props.types.filter((item) => item !== type)
    : [...props.types, type]
  emit('update:types', next)
}
</script>

<template>
  <div class="filter-bar">
    <div class="search-wrap">
      <div class="search-row">
        <input
          class="field search"
          type="search"
          placeholder="搜索标题或简介（回车或点搜索）"
          :value="keyword"
          @input="handleKeyword"
          @keydown.enter.prevent="emit('search')"
        />
        <button class="btn search-btn" type="button" @click="emit('search')">搜索</button>
      </div>

      <ul v-if="showHistory" class="history">
        <li v-for="item in history" :key="item">
          <button class="history-item" type="button" @click="emit('pick-history', item)">
            {{ item }}
          </button>
        </li>
        <li>
          <button class="history-clear" type="button" @click="emit('clear-history')">
            清空历史
          </button>
        </li>
      </ul>
    </div>

    <select class="field sort" :value="sort" @change="handleSort">
      <option v-for="option in SORT_OPTIONS" :key="option.value" :value="option.value">
        {{ option.label }}
      </option>
    </select>

    <select class="field rating" :value="ratingMin ?? ''" @change="handleRating">
      <option value="">评分不限</option>
      <option v-for="value in RATING_OPTIONS" :key="value" :value="value">评分 ≥ {{ value }}</option>
    </select>

    <div class="types">
      <button
        v-for="option in ENTRY_TYPE_OPTIONS"
        :key="option.value"
        class="type-chip"
        :class="{ active: types.includes(option.value) }"
        type="button"
        @click="toggleType(option.value)"
      >
        {{ option.label }}
      </button>
      <slot name="after-types" />
    </div>

    <div v-if="activeTags.length > 0" class="active-tags">
      <span class="faint">筛选：</span>

      <div
        v-for="tag in activeTags"
        :key="tag.id"
        class="tag-filter"
        :class="{ expanded: expandedTagId === tag.id }"
      >
        <div class="tag-filter-head">
          <TagChip
            :name="tag.name"
            :color="tag.color"
            active
            removable
            @click="toggleExpand(tag.id)"
            @remove="emit('remove-tag', tag.id)"
          />
          <button
            class="range-text"
            :class="{ filtered: isRangeFiltered(tag.id) }"
            type="button"
            :title="expandedTagId === tag.id ? '收起评分范围' : '展开设置评分范围'"
            @click="toggleExpand(tag.id)"
          >
            {{ rangeLabel(tag.id) }}
            <span class="caret" aria-hidden="true">{{ expandedTagId === tag.id ? '▴' : '▾' }}</span>
          </button>
        </div>

        <TagRangeSlider
          v-if="expandedTagId === tag.id"
          :range="rangeOf(tag.id)"
          :color="tag.color"
          @change="handleRangeChange(tag.id, $event)"
        />
      </div>

      <slot name="after-active-tags" />
    </div>
  </div>
</template>

<style scoped>
.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.search-wrap {
  position: relative;
  flex: 1;
  min-width: 250px;
}

.search-row {
  display: flex;
  gap: 6px;
}

.search-btn {
  flex: none;
}

.search {
  width: 100%;
}

.history {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  z-index: 10;
  margin: 0;
  padding: 4px;
  list-style: none;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel);
  box-shadow: var(--shadow-float);
}

.history-item,
.history-clear {
  width: 100%;
  padding: 6px 8px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--text);
  text-align: left;
  cursor: pointer;
}

.history-item:hover,
.history-clear:hover {
  background: var(--panel-alt);
}

.history-clear {
  color: var(--text-dim);
  font-size: 12px;
}

.sort,
.rating {
  flex: none;
}

.sort {
  width: 108px;
}

.rating {
  width: 108px;
}

.types {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  width: 100%;
}

.type-chip {
  padding: 3px 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--panel);
  color: var(--text-dim);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s, color 0.15s;
}

.type-chip:hover {
  border-color: var(--border-strong);
  color: var(--text);
}

.type-chip.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}

.active-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  width: 100%;
}

/* 单个已选标签：默认是行内小胶囊，展开后占满整行并显示滑轨 */
.tag-filter {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-width: 100%;
}

.tag-filter.expanded {
  flex: 1 1 100%;
  width: 100%;
}

.tag-filter-head {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: nowrap;
}

.tag-filter.expanded .range-text {
  flex: 1;
}

.range-text {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 4px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-faint);
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
}

.range-text:hover {
  color: var(--text);
  background: var(--panel-alt);
}

/* 已应用评分范围时用强调色，表明这一条正在生效 */
.range-text.filtered {
  color: var(--accent);
  font-weight: 600;
}

.caret {
  font-size: 10px;
}
</style>
