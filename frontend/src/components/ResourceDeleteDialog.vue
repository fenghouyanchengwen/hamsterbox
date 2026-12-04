<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { deleteResources, previewResourceDelete } from '../api/client'
import type { ResourceDeletePreview, ResourceDeleteResult } from '../types/api'
import { describeApiError } from '../utils/error'
import { formatBytes } from '../utils/format'
import { appendRecycleLog } from '../utils/recycleLog'
import AppDialog from './AppDialog.vue'

/**
 * 删除磁盘文件的二次确认。
 *
 * 流程严格按契约：先 preview 看清单 → 用户逐项确认（勾选"我已知晓"）→ 才提交 delete。
 * 文件进**系统回收站**，不是永久删除；共享文件会被额外标出并需要一并确认。
 */
const props = defineProps<{
  resourceIds: number[]
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'done', result: ResourceDeleteResult): void
}>()

const preview = ref<ResourceDeletePreview | null>(null)
const loading = ref(false)
const busy = ref(false)
const acknowledged = ref(false)
const errorMessage = ref('')
const result = ref<ResourceDeleteResult | null>(null)

const totalSize = computed(() =>
  (preview.value?.items ?? []).reduce((sum, item) => sum + (item.size_bytes ?? 0), 0),
)

onMounted(async () => {
  loading.value = true
  try {
    preview.value = await previewResourceDelete(props.resourceIds)
  } catch (error) {
    errorMessage.value = describeApiError(error, '无法读取待删除文件的信息')
  } finally {
    loading.value = false
  }
})

async function confirmDelete(): Promise<void> {
  if (!preview.value || !acknowledged.value) {
    return
  }
  busy.value = true
  errorMessage.value = ''
  try {
    const deleted = await deleteResources({
      resource_ids: props.resourceIds,
      confirmed: true,
      acknowledge_shared: preview.value.has_shared_files,
    })
    result.value = deleted
    appendRecycleLog(
      preview.value.items.map((item) => ({ name: item.file_name, size: item.size_bytes })),
    )
    emit('done', deleted)
  } catch (error) {
    errorMessage.value = describeApiError(error, '删除失败')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AppDialog title="删除文件" wide @close="emit('close')">
    <p v-if="errorMessage" class="banner error">{{ errorMessage }}</p>

    <template v-if="!result">
      <p class="warn-line">
        即将把下列文件移入<strong>系统回收站</strong>，条目本身保留。
        回收站里可以恢复，但清空回收站后无法找回。
      </p>

      <p v-if="loading" class="faint">正在读取文件信息…</p>

      <template v-else-if="preview">
        <ul class="files">
          <li v-for="item in preview.items" :key="item.resource_id" class="file">
            <div class="file-main">
              <span class="file-name">{{ item.file_name }}</span>
              <span class="faint">
                {{ item.extension || '—' }} · {{ formatBytes(item.size_bytes) }}
              </span>
            </div>
            <span v-if="item.shared" class="badge warn">共享给 {{ item.affected_entries.length }} 个条目</span>
            <span v-if="item.availability !== 'present'" class="badge">文件已缺失</span>
          </li>
        </ul>

        <div v-if="preview.has_shared_files" class="shared-box">
          <p class="shared-title">以下文件还被其他条目引用，删除后它们也会失去这个资源：</p>
          <ul class="shared-list">
            <template v-for="item in preview.items" :key="`s-${item.resource_id}`">
              <li v-for="ref in item.affected_entries" :key="`${item.resource_id}-${ref.entry_id}`">
                {{ ref.entry_title }}（{{ item.file_name }}）
              </li>
            </template>
          </ul>
        </div>

        <p class="summary">
          共 {{ preview.total_files }} 个文件，合计 {{ formatBytes(totalSize) }}
          <span v-if="preview.total_affected_links > 0">
            · 影响 {{ preview.total_affected_links }} 条资源关联
          </span>
        </p>

        <label class="ack">
          <input v-model="acknowledged" type="checkbox" />
          <span>我已确认这些文件要移入系统回收站，并了解清空回收站后无法恢复</span>
        </label>
      </template>
    </template>

    <template v-else>
      <p class="banner info">
        已把 {{ result.recycled_count }} 个文件移入系统回收站，
        涉及 {{ result.affected_entry_ids.length }} 个条目。
      </p>
      <p class="faint">
        需要恢复时，在 Windows 资源管理器地址栏输入 <code>shell:RecycleBinFolder</code>
        打开回收站，找到对应文件右键「还原」。
      </p>
    </template>

    <template #footer>
      <button class="btn" type="button" @click="emit('close')">
        {{ result ? '完成' : '取消' }}
      </button>
      <button
        v-if="!result"
        class="btn btn-danger"
        type="button"
        :disabled="busy || loading || !acknowledged || !preview || preview.total_files === 0"
        @click="confirmDelete"
      >
        {{ busy ? '删除中…' : '确认删除' }}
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

.warn-line {
  padding: 8px 10px;
  border: 1px solid var(--danger-border);
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger-ink);
  font-size: 12.5px;
  line-height: 1.6;
}

.files {
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 30vh;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.file {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border-bottom: 1px solid var(--border);
}

.file:last-child {
  border-bottom: none;
}

.file-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.file-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.badge.warn {
  background: var(--warn-soft);
  color: var(--warn-ink);
}

.shared-box {
  padding: 8px 10px;
  border: 1px solid var(--warn-soft);
  border-radius: var(--radius-sm);
  background: var(--warn-soft);
  color: var(--warn-ink);
  font-size: 12.5px;
}

.shared-title {
  margin-bottom: 4px;
}

.shared-list {
  margin: 0;
  padding-left: 18px;
}

.summary {
  font-size: 12.5px;
  color: var(--text-dim);
}

.ack {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-alt);
  font-size: 12.5px;
  cursor: pointer;
}

code {
  padding: 1px 4px;
  border-radius: 4px;
  background: var(--panel-alt);
  font-family: Consolas, "Courier New", monospace;
}
</style>
