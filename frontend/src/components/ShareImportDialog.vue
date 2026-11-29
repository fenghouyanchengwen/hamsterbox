<script setup lang="ts">
import { computed, ref } from 'vue'

import { commitShareImport, previewShareImport } from '../api/client'
import type { ShareImportPreview, ShareImportResult } from '../types/api'
import { describeApiError } from '../utils/error'
import AppDialog from './AppDialog.vue'

/**
 * 导入分享包。
 *
 * 按契约分两步：先 /share/import/preview 只读预览，用户确认后再
 * /share/import 并回传预览拿到的 package_sha256（后端据此确认是同一个包）。
 *
 * 标签分类映射暂未做交互：不传 tag_category，后端会把导入的标签放进系统
 * 「未分类标签」，这也是契约允许的默认行为。
 */
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'imported'): void
}>()

const fileName = ref('')
const bytes = ref<ArrayBuffer | null>(null)
const preview = ref<ShareImportPreview | null>(null)
const result = ref<ShareImportResult | null>(null)
const loading = ref(false)
const importing = ref(false)
const errorMessage = ref('')

const newCount = computed(
  () => preview.value?.entries.filter((entry) => entry.status === 'new').length ?? 0,
)

const conflictCount = computed(
  () => preview.value?.entries.filter((entry) => entry.status !== 'new').length ?? 0,
)

/** 资源匹配情况汇总，例如 "自动关联 2 · 未找到 1" */
const resourceSummary = computed(() => {
  const counter = new Map<string, number>()
  for (const entry of preview.value?.entries ?? []) {
    for (const resource of entry.resources) {
      counter.set(resource.status, (counter.get(resource.status) ?? 0) + 1)
    }
  }
  const labels: Record<string, string> = {
    matched: '可自动关联',
    missing: '未找到',
    needs_selection: '多个候选',
    conflict: '冲突',
  }
  return [...counter.entries()].map(([status, count]) => `${labels[status] ?? status} ${count}`)
})

/** 用 manifest 里的标题给预览条目配上名字；manifest.entries 与 preview.entries 顺序一致 */
function titleOf(index: number, shareId: string): string {
  const titles = preview.value?.manifest.entries ?? []
  const fromManifest = titles[index]?.title
  return fromManifest ?? shareId.slice(0, 8)
}

async function onFileChange(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) {
    return
  }
  fileName.value = file.name
  errorMessage.value = ''
  preview.value = null
  result.value = null
  loading.value = true
  try {
    const buffer = await file.arrayBuffer()
    bytes.value = buffer
    preview.value = await previewShareImport(buffer)
  } catch (error) {
    bytes.value = null
    errorMessage.value = describeApiError(error, '无法读取分享包')
  } finally {
    loading.value = false
  }
}

async function runImport(): Promise<void> {
  if (!bytes.value || !preview.value) {
    return
  }
  importing.value = true
  errorMessage.value = ''
  try {
    result.value = await commitShareImport(bytes.value, preview.value.package_sha256)
    emit('imported')
  } catch (error) {
    errorMessage.value = describeApiError(error, '导入失败')
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <AppDialog title="导入分享包" wide @close="emit('close')">
    <p v-if="errorMessage" class="banner error">{{ errorMessage }}</p>

    <label class="file-row">
      <span class="btn">选择 .hbox 文件</span>
      <input class="file-input" type="file" accept=".hbox,application/octet-stream" @change="onFileChange" />
      <span class="faint">{{ fileName || '尚未选择' }}</span>
    </label>

    <p v-if="loading" class="faint">正在读取并校验分享包…</p>

    <!-- 预览结果 -->
    <template v-if="preview && !result">
      <div class="summary">
        <span class="badge ok">可导入 {{ newCount }}</span>
        <span v-if="conflictCount > 0" class="badge warn">已存在 {{ conflictCount }}</span>
        <span v-if="resourceSummary.length > 0" class="faint">
          资源：{{ resourceSummary.join(' · ') }}
        </span>
      </div>

      <ul class="entries">
        <li v-for="(item, index) in preview.entries" :key="item.share_id" class="entry">
          <span class="entry-name">{{ titleOf(index, item.share_id) }}</span>
          <span class="badge" :class="item.status === 'new' ? 'ok' : 'warn'">
            {{ item.status === 'new' ? '新增' : '已存在，将跳过' }}
          </span>
        </li>
      </ul>

      <p v-if="preview.warnings.length > 0" class="banner warn">
        包内提示：{{ preview.warnings.join('；') }}
      </p>

      <p class="faint">
        导入的标签默认放进系统「未分类标签」，之后可在标签管理里重新归类。
        本机已存在相同条目的会被跳过，不会覆盖本地数据。
      </p>
    </template>

    <!-- 导入结果 -->
    <template v-if="result">
      <p class="banner info">
        导入完成：新增 {{ result.imported.length }} 个条目，
        跳过 {{ result.skipped_share_ids.length }} 个已存在的条目
      </p>
      <ul class="entries">
        <li v-for="item in result.imported" :key="item.share_id" class="entry">
          <span class="entry-name">{{ item.title ?? item.share_id.slice(0, 8) }}</span>
          <span class="badge ok">已导入</span>
        </li>
      </ul>
      <p v-if="result.warnings.length > 0" class="banner warn">
        提示：{{ result.warnings.join('；') }}
      </p>
    </template>

    <template #footer>
      <button class="btn" type="button" @click="emit('close')">
        {{ result ? '完成' : '取消' }}
      </button>
      <button
        v-if="preview && !result"
        class="btn btn-primary"
        type="button"
        :disabled="importing"
        @click="runImport"
      >
        {{ importing ? '导入中…' : `确认导入 ${newCount} 个条目` }}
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

.banner.warn {
  border: 1px solid var(--warn-soft);
  background: var(--warn-soft);
  color: var(--warn-ink);
}

.file-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.file-input {
  display: none;
}

.summary {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.badge.ok {
  background: var(--success-soft);
  color: var(--success-ink);
}

.badge.warn {
  background: var(--warn-soft);
  color: var(--warn-ink);
}

.entries {
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 36vh;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.entry {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 10px;
  border-bottom: 1px solid var(--border);
}

.entry:last-child {
  border-bottom: none;
}

.entry-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
