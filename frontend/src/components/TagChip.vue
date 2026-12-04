<script setup lang="ts">
/**
 * 标签按钮（胶囊）。
 *
 * 分类的颜色不是一个小圆点，而是**整个按钮左半圆**的填充：
 * 左端 `width: 10px` 的色块 + `border-radius: 999px 0 0 999px`，
 * 因为按钮本身是整圆角，左端看起来就是一个半圆。
 *
 * Tag 本身没有颜色（契约 §3.3：Tag 不含 color），颜色在所属分类上，
 * 所以这里直接收 name + color，由调用方把标签和分类拼好再传进来。
 */
withDefaults(
  defineProps<{
    name: string
    /** 来自所属分类的本地颜色，可为空 */
    color?: string | null
    active?: boolean
    removable?: boolean
    /** 数字角标，例如该标签下的条目数 */
    count?: number | null
  }>(),
  { color: null, active: false, removable: false, count: null },
)

const emit = defineEmits<{
  (e: 'click'): void
  (e: 'remove'): void
}>()
</script>

<template>
  <span class="chip" :class="{ active }" @click="emit('click')">
    <span class="rail" :style="{ backgroundColor: color ?? 'var(--border-strong)' }" />
    <span class="name">{{ name }}</span>
    <span v-if="count != null" class="count">{{ count }}</span>
    <button
      v-if="removable"
      class="remove"
      type="button"
      title="移除筛选"
      @click.stop="emit('remove')"
    >
      ×
    </button>
  </span>
</template>

<style scoped>
.chip {
  display: inline-flex;
  align-items: stretch;
  gap: 6px;
  min-height: 22px;
  padding: 0 9px 0 0;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--panel);
  font-size: 12px;
  line-height: 20px;
  cursor: pointer;
  user-select: none;
  overflow: hidden;
  transition: border-color 0.15s, background 0.15s;
}

.chip:hover {
  border-color: var(--border-strong);
}

.chip.active {
  border-color: var(--accent);
  background: var(--accent-soft);
}

/* 左半圆：宽度取按钮高度的一半，左端整圆、右端平口 */
.rail {
  flex: none;
  width: 10px;
  align-self: stretch;
  border-radius: 999px 0 0 999px;
}

.name {
  align-self: center;
  color: var(--text);
}

.count {
  align-self: center;
  color: var(--text-faint);
}

.remove {
  align-self: center;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--text-faint);
  line-height: 1;
  font-size: 14px;
}

.remove:hover {
  color: var(--danger);
}
</style>
