<script setup lang="ts">
/**
 * 通用对话框外壳：遮罩 + 居中面板 + 标题栏 + 底部插槽。
 *
 * 只负责布局，业务内容由调用方通过插槽传入。
 */
const props = withDefaults(
  defineProps<{
    title: string
    /** 宽面板，用于需要展示较多内容的场景（如导入预览） */
    wide?: boolean
  }>(),
  { wide: false },
)

const emit = defineEmits<{
  (e: 'close'): void
}>()

function onOverlayClick(): void {
  emit('close')
}
</script>

<template>
  <div class="overlay" @click.self="onOverlayClick">
    <div class="dialog" :class="{ wide: props.wide }" role="dialog" aria-modal="true">
      <header class="head">
        <h3 class="title">{{ title }}</h3>
        <button class="close" type="button" title="关闭" @click="emit('close')">×</button>
      </header>

      <div class="body">
        <slot />
      </div>

      <footer v-if="$slots.footer" class="foot">
        <slot name="footer" />
      </footer>
    </div>
  </div>
</template>

<style scoped>
.overlay {
  position: fixed;
  inset: 0;
  z-index: 40;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgb(0 0 0 / 38%);
}

.dialog {
  display: flex;
  flex-direction: column;
  width: min(520px, 100%);
  max-height: 82vh;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  box-shadow: 0 16px 48px rgb(0 0 0 / 24%);
  overflow: hidden;
}

.dialog.wide {
  width: min(760px, 100%);
}

.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--border);
}

.title {
  font-size: 14px;
}

.close {
  padding: 0 6px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-faint);
  font-size: 18px;
  line-height: 1.2;
}

.close:hover {
  background: var(--panel-alt);
  color: var(--text);
}

.body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 16px;
  border-top: 1px solid var(--border);
  background: var(--panel-alt);
}
</style>
