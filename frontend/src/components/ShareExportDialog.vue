<script setup lang="ts">
import { computed, ref } from 'vue'

import { exportSharePackage, previewShareExport } from '../api/client'
import { entryTypeLabel } from '../constants/labels'
import type { Entry, ShareExportPreview } from '../types/api'
import { saveBlob } from '../utils/download'
import { describeApiError } from '../utils/error'
import AppDialog from './AppDialog.vue'

/**
 * 导出分享包。
 *
 * 两步：先勾选条目，再（可选）调 /share/export/preview 看包里到底有什么，
 * 最后 /share/export 拿到 .hbox 字节并保存。
 */
const props = defineProps<{
  /** 当前列表里已加载的条目，作为可勾选范围 */
  entries: Entry[]
}>()

const emit = defineEmits<{
  (e: 'close'): void
}>()

const selectedIds = ref<number[]>(props.entries.map((entry) => entry.id))
const preview = ref<ShareExportPreview | null>(null)
const loadingPreview = ref(false)
const exporting = ref(false)
const errorMessage = ref('')
const infoMessage = ref('')

const allSelected = computed(
  () => props.entries.length > 0 && selectedIds.value.length === props.entries.length,
)

const previewTitles = computed(() => preview.value?.entries.map((item) => item.title) ?? [])

function toggle(id: number): void {
  selectedIds.value = selectedIds.value.includes(id)
    ? selectedIds.value.filter((item) => item !== id)
    : [...selectedIds.value, id]
  preview.value = null
  infoMessage.value = ''
}

function selectAll(): void {
  selectedIds.value = allSelected.value ? [] : props.entries.map((entry) => entry.id)
  preview.value = null
}

async function runPreview(): Promise<void> {
  if (selectedIds.value.length === 0) {
    errorMessage.value = '至少选择一个条目'
    return
  }
  loadingPreview.value = true
  errorMessage.value = ''
  try {
    preview.value = await previewShareExport(selectedIds.value)
    infoMessage.value = `分享包将包含 ${preview.value.entries.length} 个条目`
  } catch (error) {
    errorMessage.value = describeApiError(error, '无法预览分享包内容')
  } finally {
    loadingPreview.value = false
  }
}

async function runExport(): Promise<void> {
  if (selectedIds.value.length === 0) {
    errorMessage.value = '至少选择一个条目'
    return
  }
  exporting.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    const blob = await exportSharePackage(selectedIds.value)
    saveBlob(blob, 'hamsterbox.hbox')
    infoMessage.value = '已生成 hamsterbox.hbox，请在系统下载目录查看'
  } catch (error) {
    errorMessage.value = describeApiError(error, '导出失败')
  } finally {
    exporting.value = false
  }
}
</script>

<template>
  <AppDialog title="导出分享包" @close="emit('close')">
    <p v-if="errorMessage" class="banner error">{{ errorMessage }}</p>
    <p v-if="infoMessage" class="banner info">{{ infoMessage }}</p>

    <div class="toolbar">
      <span class="faint">已选 {{ selectedIds.length }} / {{ entries.length }} 个条目</span>
      <button class="link" type="button" @click="selectAll">
        {{ allSelected ? '全不选' : '全选' }}
      </button>
    </div>

    <div class="picker">
      <label v-for="entry in entries" :key="entry.id" class="row">
        <input
          type="checkbox"
          :checked="selectedIds.includes(entry.id)"
          @change="toggle(entry.id)"
        />
        <span class="name">{{ entry.title }}</span>
        <span class="badge">{{ entryTypeLabel(entry.type) }}</span>
      </label>
    </div>

    <div v-if="preview" class="preview">
      <p class="preview-title">包内条目（{{ preview.entries.length }}）</p>
      <ul class="preview-list">
        <li v-for="title in previewTitles" :key="title">{{ title }}</li>
      </ul>
    </div>

    <template #footer>
      <button class="btn" type="button" :disabled="loadingPreview" @click="runPreview">
        {{ loadingPreview ? '检查中…' : '查看包内容' }}
      </button>
      <button class="btn btn-primary" type="button" :disabled="exporting" @click="runExport">
        {{ exporting ? '导出中…' : '导出 .hbox' }}
      </button>
    </template>
  </AppDialog>
</template>

<style scoped>
.banner {
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  font-size: 12.5px;
  white-space: pre-line;
}

.banner.error {
  border: 1px solid var(--danger-border);
  background: var(--danger-soft);
  color: var(--danger-ink);
}

.banner.info {
  border: 1px solid var(--success-border);
  background: var(--success-soft);
  color: var(--success-ink);
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.link {
  padding: 2px 6px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--accent);
  font-size: 12px;
}

.link:hover {
  background: var(--accent-soft);
}

.picker {
  max-height: 34vh;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
}

.row:last-child {
  border-bottom: none;
}

.row:hover {
  background: var(--panel-alt);
}

.name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.preview {
  padding: 10px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--panel-alt);
}

.preview-title {
  font-size: 12px;
  color: var(--text-dim);
  margin-bottom: 4px;
}

.preview-list {
  margin: 0;
  padding-left: 18px;
  font-size: 12.5px;
  max-height: 18vh;
  overflow-y: auto;
}
</style>
