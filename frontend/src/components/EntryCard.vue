<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { entryTypeLabel } from '../constants/labels'
import type { Entry } from '../types/api'
import { entryCoverUrl, markCoverMissing, shouldLoadCover } from '../utils/cover'
import { formatDate } from '../utils/format'

/**
 * 条目卡片。
 *
 * 两点刻意的取舍：
 * 1. 不显示标签。列表接口还没定义是否返回标签摘要，逐条请求 /entries/{id}/tags
 *    会造成 N+1 请求（20 条卡片 20 个请求）。等成员四确认后再决定（任务 T6-07）。
 * 2. 不把 cover_path 当 <img src>。它是本地绝对路径，在 http 页面里加载不了，
 *    而且契约说这个路径不该外泄。暂时用首字渐变占位。
 */
const props = withDefaults(
  defineProps<{
    entry: Entry
    selected?: boolean
    /** 批量选择模式：显示勾选框，点击卡片等于勾选 */
    selectable?: boolean
    /** 批量模式下是否已勾选 */
    checked?: boolean
  }>(),
  { selected: false, selectable: false, checked: false },
)

const emit = defineEmits<{
  (e: 'select', entry: Entry): void
}>()

/** 没有封面时用条目 id 生成稳定的渐变色，避免所有卡片长得一样 */
const coverStyle = computed(() => {
  const hue = (props.entry.id * 47) % 360
  return {
    backgroundImage: `linear-gradient(135deg, hsl(${hue}, 70%, 90%), hsl(${(hue + 40) % 360}, 65%, 80%))`,
  }
})

const coverInitial = computed(() => props.entry.title.slice(0, 1))

const typeLabel = computed(() => entryTypeLabel(props.entry.type))

/**
 * 封面图加载失败时回退到首字渐变占位。
 * 列表项可能不带 `has_cover`（未知），此时先尝试加载，失败再记住"无封面"。
 */
const coverError = ref(false)
watch(
  () => [props.entry.id, props.entry.updated_at],
  () => {
    coverError.value = false
  },
)
const showCoverImage = computed(() => shouldLoadCover(props.entry) && !coverError.value)

function onCoverError(): void {
  coverError.value = true
  markCoverMissing(props.entry.id)
}
</script>

<template>
  <article
    class="card"
    :class="{ selected, selectable, checked }"
    @click="emit('select', entry)"
  >
    <input
      v-if="selectable"
      class="pick"
      type="checkbox"
      :checked="checked"
      :aria-label="`选择 ${entry.title}`"
      @click.stop
      @change="emit('select', entry)"
    />
    <div class="cover" :style="coverStyle">
      <img
        v-if="showCoverImage"
        class="cover-img"
        :src="entryCoverUrl(entry)"
        :alt="entry.title"
        @error="onCoverError"
      />
      <span v-else class="cover-initial">{{ coverInitial }}</span>
    </div>

    <div class="body">
      <div class="title-row">
        <h3 class="title" :title="entry.title">{{ entry.title }}</h3>
        <span class="type">{{ typeLabel }}</span>
      </div>

      <p class="description">{{ entry.description || '暂无简介' }}</p>

      <p class="faint">更新于 {{ formatDate(entry.updated_at) }}</p>
    </div>
  </article>
</template>

<style scoped>
.card {
  display: flex;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
}

.card:hover {
  border-color: var(--border-strong);
  box-shadow: 0 2px 8px rgb(31 31 31 / 6%);
}

.card.selected {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.card.checked {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.card.selectable {
  cursor: pointer;
}

.pick {
  flex: none;
  align-self: center;
  width: 15px;
  height: 15px;
  cursor: pointer;
}

.cover {
  flex: none;
  width: 56px;
  height: 74px;
  border-radius: var(--radius-sm);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

.cover-initial {
  color: #fff;
  font-size: 24px;
  font-weight: 600;
  text-shadow: 0 1px 2px rgb(0 0 0 / 12%);
}

.cover-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.title-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.title {
  flex: 1;
  min-width: 0;
  font-size: 14px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.type {
  flex: none;
  padding: 0 6px;
  border-radius: var(--radius-sm);
  background: var(--panel-alt);
  color: var(--text-dim);
  font-size: 12px;
}

.description {
  color: var(--text-dim);
  font-size: 12px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
