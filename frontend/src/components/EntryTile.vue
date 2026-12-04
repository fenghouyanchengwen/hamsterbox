<script setup lang="ts">
import { computed } from 'vue'

import { entryTypeLabel } from '../constants/labels'
import type { Entry } from '../types/api'

/**
 * 图标视图下的条目瓦片。
 *
 * 与列表卡片共用同一份数据，只是把封面放大、正文压缩。
 * 封面目前不可用（后端只给 has_cover 布尔值），统一用首字渐变占位。
 */
const props = withDefaults(
  defineProps<{
    entry: Entry
    selected?: boolean
    /** 批量选择模式：右上角显示勾选标记 */
    selectable?: boolean
    checked?: boolean
  }>(),
  { selected: false, selectable: false, checked: false },
)

const emit = defineEmits<{
  (e: 'select', entry: Entry): void
}>()

const coverStyle = computed(() => {
  const hue = (props.entry.id * 47) % 360
  return {
    backgroundImage: `linear-gradient(135deg, hsl(${hue}, 70%, 90%), hsl(${(hue + 40) % 360}, 65%, 80%))`,
  }
})

const initial = computed(() => props.entry.title.slice(0, 1))
const typeLabel = computed(() => entryTypeLabel(props.entry.type))
</script>

<template>
  <button
    class="tile"
    :class="{ selected, checked }"
    type="button"
    :title="entry.title"
    @click="emit('select', entry)"
  >
    <div class="cover" :style="coverStyle">
      <span class="initial">{{ initial }}</span>
      <span class="type">{{ typeLabel }}</span>
      <span v-if="selectable" class="check" :class="{ on: checked }">
        {{ checked ? '✓' : '' }}
      </span>
    </div>
    <span class="title">{{ entry.title }}</span>
  </button>
</template>

<style scoped>
.tile {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  text-align: left;
  transition: border-color 0.15s, box-shadow 0.15s;
}

.tile:hover {
  border-color: var(--border-strong);
  box-shadow: 0 2px 8px rgb(0 0 0 / 8%);
}

.tile.selected {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.tile.checked {
  border-color: var(--accent);
}

.check {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 18px;
  height: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid rgb(255 255 255 / 80%);
  border-radius: 50%;
  background: rgb(0 0 0 / 22%);
  color: #fff;
  font-size: 11px;
  line-height: 1;
}

.check.on {
  background: var(--accent);
  border-color: var(--accent);
}

.cover {
  position: relative;
  width: 100%;
  aspect-ratio: 3 / 4;
  border-radius: var(--radius-sm);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.initial {
  color: #fff;
  font-size: 30px;
  font-weight: 600;
  text-shadow: 0 1px 2px rgb(0 0 0 / 12%);
}

.type {
  position: absolute;
  left: 5px;
  bottom: 5px;
  padding: 0 5px;
  border-radius: 4px;
  background: rgb(255 255 255 / 78%);
  color: #33404f;
  font-size: 10.5px;
  line-height: 1.6;
}

.title {
  font-size: 12.5px;
  color: var(--text);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  line-height: 1.4;
}
</style>
