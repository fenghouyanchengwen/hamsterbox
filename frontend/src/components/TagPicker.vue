<script setup lang="ts">
import { computed, ref } from 'vue'

import type { TagCategory, TagRef } from '../types/api'

/**
 * 添加标签的挑选面板。
 *
 * 按分类分组列出"还没加到当前条目上"的标签，点一下即添加（只建立关联，不带评分）。
 * 评分由详情页的 RatingScale 负责，契约允许"只分类不评分"。
 */
const props = defineProps<{
  tags: TagRef[]
  categories: TagCategory[]
  /** 当前条目已有的标签，这些不再出现在候选里 */
  usedTagIds: number[]
}>()

const emit = defineEmits<{
  (e: 'pick', tagId: number): void
  (e: 'close'): void
}>()

const keyword = ref('')

const available = computed(() => {
  const used = new Set(props.usedTagIds)
  const query = keyword.value.trim().toLowerCase()
  return props.tags.filter((tag) => {
    if (used.has(tag.id)) {
      return false
    }
    return query === '' || tag.name.toLowerCase().includes(query)
  })
})

/** 按分类分组，顺序沿用 categories 的 sort_order */
const groups = computed(() => {
  const byCategory = new Map<number, TagRef[]>()
  for (const tag of available.value) {
    const list = byCategory.get(tag.category_id) ?? []
    list.push(tag)
    byCategory.set(tag.category_id, list)
  }
  return props.categories
    .map((category) => ({
      category,
      tags: byCategory.get(category.id) ?? [],
    }))
    .filter((group) => group.tags.length > 0)
})
</script>

<template>
  <div class="picker">
    <div class="picker-head">
      <input
        v-model="keyword"
        class="field picker-search"
        type="search"
        placeholder="搜索标签名"
      />
      <button class="btn btn-ghost" type="button" @click="emit('close')">收起</button>
    </div>

    <p v-if="groups.length === 0" class="faint empty">
      {{ keyword ? '没有匹配的标签' : '所有标签都已经加到这个条目上了' }}
    </p>

    <div v-for="group in groups" :key="group.category.id" class="group">
      <p class="group-title">
        <span
          class="group-dot"
          :style="{ backgroundColor: group.category.color ?? 'var(--border-strong)' }"
        />
        {{ group.category.name }}
      </p>
      <div class="chips">
        <button
          v-for="tag in group.tags"
          :key="tag.id"
          class="pick"
          type="button"
          @click="emit('pick', tag.id)"
        >
          <span class="pick-rail" :style="{ backgroundColor: tag.color ?? 'var(--border-strong)' }" />
          <span class="pick-name">{{ tag.name }}</span>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.picker {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel-alt);
}

.picker-head {
  display: flex;
  gap: 8px;
  align-items: center;
}

.picker-search {
  flex: 1;
  min-width: 0;
}

.empty {
  padding: 4px 0;
}

.group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.group-title {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--text-faint);
  font-size: 12px;
}

.group-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex: none;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.pick {
  display: inline-flex;
  align-items: stretch;
  gap: 6px;
  min-height: 22px;
  padding: 0 10px 0 0;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--panel);
  color: var(--text);
  font-size: 12px;
  overflow: hidden;
  transition: border-color 0.15s, background 0.15s;
}

.pick:hover {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}

/* 与侧栏一致：分类颜色占据整个按钮的左半圆 */
.pick-rail {
  flex: none;
  width: 10px;
  align-self: stretch;
  border-radius: 999px 0 0 999px;
}

.pick-name {
  align-self: center;
}
</style>
