<script setup lang="ts">
import { computed } from 'vue'

import type { TagRatingRange } from '../types/api'

/**
 * 标签评分范围的双滑块。
 *
 * 取值固定 1–10 的整数（契约 §2.5），两个滑块分别代表下界与上界。
 * 滑块之间的轨道用标签色加粗显示，让"当前筛选区间"一眼可见。
 *
 * 实现用两个叠放的 <input type="range">：输入框本身不接指针事件，
 * 只有滑块（thumb）接事件，这样两个滑块可以独立拖动而不会互相挡住。
 */
const props = defineProps<{
  range: TagRatingRange
  /** 标签所属分类的颜色；为空时回退到强调色 */
  color?: string | null
}>()

const emit = defineEmits<{
  (e: 'change', value: TagRatingRange): void
}>()

const MIN = 1
const MAX = 10

function percent(value: number): number {
  return ((value - MIN) / (MAX - MIN)) * 100
}

const fillStyle = computed(() => ({
  left: `${percent(props.range.min)}%`,
  width: `${Math.max(0, percent(props.range.max) - percent(props.range.min))}%`,
  backgroundColor: props.color ?? 'var(--accent)',
}))

/** 下界滑块高于中点时提到上层，避免与上界滑块重叠时抓不到 */
const minOnTop = computed(() => props.range.min > (MIN + MAX) / 2)

function onMinInput(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value)
  // 下界不能超过上界：推过时把上界一起顶过去
  emit('change', { min: value, max: Math.max(value, props.range.max) })
}

function onMaxInput(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value)
  emit('change', { min: Math.min(value, props.range.min), max: value })
}
</script>

<template>
  <div class="range" :style="{ '--thumb-border': color ?? 'var(--accent)' }">
    <div class="track">
      <div class="fill" :style="fillStyle" />
    </div>
    <input
      class="thumb"
      :class="{ top: minOnTop }"
      type="range"
      :min="MIN"
      :max="MAX"
      step="1"
      :value="range.min"
      aria-label="评分下限"
      :title="`下限 ${range.min} 分`"
      @input="onMinInput"
    />
    <input
      class="thumb"
      type="range"
      :min="MIN"
      :max="MAX"
      step="1"
      :value="range.max"
      aria-label="评分上限"
      :title="`上限 ${range.max} 分`"
      @input="onMaxInput"
    />
  </div>
</template>

<style scoped>
.range {
  position: relative;
  height: 24px;
  margin: 2px 0;
}

.track {
  position: absolute;
  top: 50%;
  left: 7px;
  right: 7px;
  height: 4px;
  transform: translateY(-50%);
  border-radius: 999px;
  background: var(--border-strong);
  overflow: hidden;
}

/* 滑块之间：标签色 + 加粗（比底轨明显高一截） */
.fill {
  position: absolute;
  top: -2px;
  height: 8px;
  border-radius: 999px;
  transition: width 0.06s linear;
}

.thumb {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 24px;
  margin: 0;
  padding: 0;
  background: transparent;
  pointer-events: none;
  appearance: none;
  -webkit-appearance: none;
}

.thumb.top {
  z-index: 2;
}

.thumb::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 14px;
  height: 14px;
  border: 2px solid var(--thumb-border);
  border-radius: 50%;
  background: var(--panel);
  box-shadow: 0 1px 3px rgb(0 0 0 / 25%);
  pointer-events: auto;
  cursor: grab;
}

.thumb::-webkit-slider-thumb:active {
  cursor: grabbing;
}

.thumb::-moz-range-thumb {
  width: 14px;
  height: 14px;
  border: 2px solid var(--thumb-border);
  border-radius: 50%;
  background: var(--panel);
  box-shadow: 0 1px 3px rgb(0 0 0 / 25%);
  pointer-events: auto;
  cursor: grab;
}

.thumb:focus-visible::-webkit-slider-thumb {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
</style>
