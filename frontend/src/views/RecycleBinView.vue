<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  emptyRecycleBin,
  listRecycleBin,
  purgeEntry,
  restoreEntry,
} from '../api/client'
import ErrorBanner from '../components/ErrorBanner.vue'
import LoadingSkeleton from '../components/LoadingSkeleton.vue'
import { entryTypesLabel } from '../constants/labels'
import type { Entry } from '../types/api'
import { describeApiError } from '../utils/error'
import { formatDateTime } from '../utils/format'

/**
 * 回收站：管理「移出库」的条目。
 *
 * 移出库（DELETE /api/entries/{id}）不再立刻删记录，而是把 lifecycle_state 标成 removed，
 * 条目从列表/检索/统计里消失，但仍可在这里恢复到库中，或彻底删除（清掉数据库记录与
 * 托管封面副本；磁盘上的原始资源文件始终不动）。
 */
const emit = defineEmits<{
  /** 恢复或彻底删除后通知上层刷新条目列表 */
  (e: 'changed'): void
}>()

const items = ref<Entry[]>([])
const loading = ref(true)
const errorMessage = ref('')
const infoMessage = ref('')
const busyId = ref<number | null>(null)
const emptying = ref(false)

async function load(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await listRecycleBin()
    items.value = result.items
  } catch (error) {
    errorMessage.value = describeApiError(error, '无法加载回收站')
  } finally {
    loading.value = false
  }
}

onMounted(load)

async function restore(entry: Entry): Promise<void> {
  busyId.value = entry.id
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    await restoreEntry(entry.id)
    infoMessage.value = `已恢复「${entry.title}」到库中`
    await load()
    emit('changed')
  } catch (error) {
    errorMessage.value = describeApiError(error, '恢复失败')
  } finally {
    busyId.value = null
  }
}

async function purge(entry: Entry): Promise<void> {
  if (typeof window !== 'undefined' && !window.confirm(`彻底删除「${entry.title}」后无法恢复，确定继续吗？`)) {
    return
  }
  busyId.value = entry.id
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    await purgeEntry(entry.id)
    infoMessage.value = `已彻底删除「${entry.title}」`
    await load()
    emit('changed')
  } catch (error) {
    errorMessage.value = describeApiError(error, '彻底删除失败')
  } finally {
    busyId.value = null
  }
}

async function emptyAll(): Promise<void> {
  if (
    typeof window !== 'undefined' &&
    !window.confirm(`确定清空回收站里的 ${items.value.length} 个条目吗？清空后无法恢复。`)
  ) {
    return
  }
  emptying.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    await emptyRecycleBin()
    infoMessage.value = '回收站已清空'
    await load()
    emit('changed')
  } catch (error) {
    errorMessage.value = describeApiError(error, '清空回收站失败')
  } finally {
    emptying.value = false
  }
}
</script>

<template>
  <div class="recycle">
    <header class="head">
      <div>
        <h2 class="title">回收站</h2>
        <p class="faint">从库中移出的条目会先放在这里，可以恢复或彻底删除</p>
      </div>
      <button
        class="btn"
        type="button"
        :disabled="loading || emptying || items.length === 0"
        @click="emptyAll"
      >
        {{ emptying ? '清空中…' : '清空回收站' }}
      </button>
    </header>

    <p v-if="errorMessage" class="banner error">{{ errorMessage }}</p>
    <p v-if="infoMessage" class="banner info">{{ infoMessage }}</p>

    <LoadingSkeleton v-if="loading" :rows="4" />

    <div v-else class="panel">
      <div class="panel-head">
        <span class="panel-title">已移出的条目</span>
        <span class="badge">{{ items.length }} 个</span>
      </div>
      <div class="panel-body">
        <p v-if="items.length === 0" class="faint empty">
          回收站是空的。
        </p>

        <ul v-else class="list">
          <li v-for="entry in items" :key="entry.id" class="row">
            <div class="row-main">
              <div class="row-title">
                <span class="title-text">{{ entry.title }}</span>
                <span class="badge">{{ entryTypesLabel(entry) }}</span>
              </div>
              <p class="row-desc">
                {{ entry.description || '（无简介）' }}
              </p>
              <p class="row-meta faint">移出时间：{{ formatDateTime(entry.updated_at) }}</p>
            </div>
            <div class="row-actions">
              <button
                class="btn btn-primary"
                type="button"
                :disabled="busyId === entry.id"
                @click="restore(entry)"
              >
                恢复
              </button>
              <button
                class="btn btn-danger"
                type="button"
                :disabled="busyId === entry.id"
                @click="purge(entry)"
              >
                彻底删除
              </button>
            </div>
          </li>
        </ul>
      </div>
    </div>

    <p class="faint note">
      彻底删除只会清掉仓鼠盒里的条目记录、标签关系与托管封面副本；关联的磁盘原始文件始终保留。
    </p>
  </div>
</template>

<style scoped>
.recycle {
  height: 100%;
  overflow-y: auto;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  background: var(--bg);
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.title {
  font-size: 16px;
}

.banner {
  margin: 0;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  font-size: 12.5px;
}

.banner.error {
  background: rgb(220 38 38 / 10%);
  color: #b91c1c;
}

.banner.info {
  background: rgb(91 143 249 / 10%);
  color: var(--accent);
}

.empty {
  padding: 6px 2px;
}

.list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
}

.row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding: 10px 2px;
  border-top: 1px solid var(--border);
}

.row:first-child {
  border-top: none;
}

.row-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.row-title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.title-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13.5px;
  font-weight: 600;
}

.row-desc {
  margin: 0;
  font-size: 12.5px;
  color: var(--text-dim);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row-meta {
  margin: 0;
  font-size: 12px;
}

.row-actions {
  flex: none;
  display: flex;
  gap: 8px;
}

.note {
  padding: 0 2px;
}
</style>
