<script setup lang="ts">
/**
 * 评分控件：五颗星形的十分控件。
 *
 * 契约（docs/tag-rating-contract.md §2.5）：评分是 null 或 1 至 10 的整数。
 * 这里用 5 颗五角星表达 10 个档位 —— 每颗星分左右两个半边：
 *   第 i 颗星的左半 = 2i-1 分，右半 = 2i 分（i 从 1 开始）。
 * 于是 1 分 = 第一颗星半亮，10 分 = 五颗全亮。
 *
 * 规则：
 * - 未评分时 rating 为 null，显示"未评分"
 * - 点当前分数表示取消评分，提交 null
 * - 只接受整数，不做其它浮点档
 * - 组件不自己发请求，只通过 change 事件向上报值
 */
const props = withDefaults(
  defineProps<{
    rating: number | null
    disabled?: boolean
  }>(),
  { disabled: false },
)

const emit = defineEmits<{
  (e: 'change', value: number | null): void
}>()

/** 五颗星，每颗 2 档，合计 10 档 */
const STARS = [1, 2, 3, 4, 5]

/**
 * 第 star 颗星点亮多少 —— 用 clip-path 裁，而不是改宽度。
 *
 * 之前用 `width: 50%` + `overflow: hidden` 裁剪，结果宽度被绝对定位的
 * left/right 约束吃掉，半星永远显示成整星。clip-path 只影响绘制，不参与布局，
 * 因此不受定位影响。
 */
function clipFor(star: number): string {
  const value = props.rating
  if (value === null) {
    return 'inset(0 100% 0 0)'
  }
  if (value >= star * 2) {
    return 'inset(0 0 0 0)'
  }
  if (value === star * 2 - 1) {
    return 'inset(0 50% 0 0)'
  }
  return 'inset(0 100% 0 0)'
}

function pick(value: number): void {
  if (props.disabled) {
    return
  }
  emit('change', props.rating === value ? null : value)
}
</script>

<template>
  <span class="scale" :class="{ disabled }" role="group" aria-label="评分（1 至 10 分）">
    <span v-for="star in STARS" :key="star" class="star">
      <span class="glyph base" aria-hidden="true">★</span>
      <span class="glyph fill" :style="{ clipPath: clipFor(star) }" aria-hidden="true">★</span>
      <button
        class="hit left"
        type="button"
        :disabled="disabled"
        :title="`${star * 2 - 1} 分`"
        :aria-label="`${star * 2 - 1} 分`"
        @click="pick(star * 2 - 1)"
      />
      <button
        class="hit right"
        type="button"
        :disabled="disabled"
        :title="`${star * 2} 分`"
        :aria-label="`${star * 2} 分`"
        @click="pick(star * 2)"
      />
    </span>
    <span v-if="rating === null" class="hint">未评分</span>
  </span>
</template>

<style scoped>
.scale {
  display: inline-flex;
  align-items: center;
  gap: 1px;
}

.star {
  position: relative;
  width: 19px;
  height: 19px;
  flex: none;
}

/* 两层字形完全重合；点亮层靠 clip-path 露出左半或全部，不参与布局。
   注意必须让字形在 19px 的星格里**居中**：否则 50% 的裁切线落在字形中心偏右，
   半星看起来会多出/少掉一小截（用户反馈的"图形未居于按钮中心"）。 */
.glyph {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 17px;
  line-height: 1;
  white-space: nowrap;
}

.base {
  color: var(--border-strong);
}

.fill {
  color: var(--warn);
}

.hit {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 50%;
  padding: 0;
  border: none;
  background: transparent;
  cursor: pointer;
}

.hit.left {
  left: 0;
}

.hit.right {
  right: 0;
}

.hit:hover:not(:disabled) {
  background: var(--star-hover-bg);
}

.hit:focus-visible {
  outline: 1px solid var(--accent);
}

.scale.disabled .hit {
  cursor: not-allowed;
}

.scale.disabled .glyph.base {
  opacity: 0.6;
}

.scale.disabled .glyph.fill {
  color: var(--star-disabled-fill);
}

.hint {
  margin-left: 6px;
  color: var(--text-faint);
  font-size: 12px;
}
</style>
