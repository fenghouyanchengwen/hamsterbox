<script setup lang="ts">
import { computed } from 'vue'

import { ENTRY_TYPE_OPTIONS, SORT_OPTIONS } from '../constants/labels'
import type { EntryType, SortKey, TagRef } from '../types/api'
import TagChip from './TagChip.vue'

/** 检索与筛选栏：关键词、类型、评分下限、排序、标签与历史。组件不保管状态。 */
const props = defineProps<{
  keyword: string
  sort: SortKey
  activeTags: TagRef[]
  types: EntryType[]
  ratingMin: number | null
  history: string[]
}>()

const emit = defineEmits<{
  (e: 'update:keyword', value: string): void
  (e: 'update:sort', value: SortKey): void
  (e: 'update:types', value: EntryType[]): void
  (e: 'update:ratingMin', value: number | null): void
  (e: 'pick-history', value: string): void
  (e: 'clear-history'): void
  (e: 'remove-tag', tagId: number): void
}>()

const RATING_OPTIONS = [6, 8, 9]

const showHistory = computed(() => props.keyword.trim() === '' && props.history.length > 0)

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
      <input
        class="field search"
        type="search"
        placeholder="搜索标题或简介"
        :value="keyword"
        @input="handleKeyword"
      />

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
      <TagChip
        v-for="tag in activeTags"
        :key="tag.id"
        :name="tag.name"
        :color="tag.color"
        active
        removable
        @remove="emit('remove-tag', tag.id)"
      />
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
  min-width: 140px;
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
  border: 1px solid var(--border, #d6d6d6);
  border-radius: 6px;
  background: var(--surface, #fff);
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.12);
}

.history-item,
.history-clear {
  width: 100%;
  padding: 6px 8px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.history-item:hover,
.history-clear:hover {
  background: var(--surface-hover, #f0f0f0);
}

.history-clear {
  color: var(--muted, #888);
  font-size: 12px;
}

.sort,
.rating {
  flex: none;
}

.sort {
  width: 96px;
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
  border: 1px solid var(--border, #d6d6d6);
  border-radius: 999px;
  background: transparent;
  font-size: 12px;
  cursor: pointer;
}

.type-chip.active {
  border-color: var(--primary, #3a7afe);
  color: var(--primary, #3a7afe);
}

.active-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  width: 100%;
}
</style>
