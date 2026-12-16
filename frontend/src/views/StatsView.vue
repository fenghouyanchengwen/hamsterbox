<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { getStatsOverview } from '../api/client'
import ErrorBanner from '../components/ErrorBanner.vue'
import LoadingSkeleton from '../components/LoadingSkeleton.vue'
import { entryTypeLabel } from '../constants/labels'
import type { StatsOverview } from '../types/api'
import { describeApiError } from '../utils/error'
import { formatBytes } from '../utils/format'

/** 统计看板：条目、资源、空间占用与标签分布。 */
const stats = ref<StatsOverview | null>(null)
const loading = ref(true)
const errorMessage = ref('')

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    stats.value = await getStatsOverview()
  } catch (error) {
    errorMessage.value = describeApiError(error, '无法加载统计')
  } finally {
    loading.value = false
  }
}

onMounted(load)

const typeMax = computed(() =>
  Math.max(1, ...(stats.value?.by_type.map((item) => item.count) ?? [0])),
)
const tagMax = computed(() =>
  Math.max(1, ...(stats.value?.by_tag.map((item) => item.count) ?? [0])),
)

function barWidth(value: number, max: number): string {
  return `${Math.round((value / max) * 100)}%`
}
</script>

<template>
  <div class="stats">
    <header class="head">
      <h2 class="title">统计</h2>
      <p class="faint">条目、资源与空间占用的分布</p>
    </header>

    <LoadingSkeleton v-if="loading" :rows="4" />
    <ErrorBanner v-else-if="errorMessage" :message="errorMessage" @retry="load" />

    <template v-else-if="stats">
      <section class="cards">
        <div class="card">
          <span class="card-label">条目</span>
          <strong class="card-value">{{ stats.total_entries }}</strong>
        </div>
        <div class="card">
          <span class="card-label">关联文件</span>
          <strong class="card-value">{{ stats.total_resources }}</strong>
          <span v-if="stats.missing_resources > 0" class="card-note">
            其中 {{ stats.missing_resources }} 个已失效
          </span>
        </div>
        <div class="card">
          <span class="card-label">占用空间</span>
          <strong class="card-value">{{ formatBytes(stats.total_size_bytes) }}</strong>
        </div>
      </section>

      <section class="block">
        <h3 class="block-title">类型分布</h3>
        <p v-if="stats.by_type.length === 0" class="faint">还没有条目</p>
        <ul v-else class="rows">
          <li v-for="item in stats.by_type" :key="item.type" class="row">
            <span class="row-label">{{ entryTypeLabel(item.type) }}</span>
            <span class="row-track">
              <span class="row-bar" :style="{ width: barWidth(item.count, typeMax) }" />
            </span>
            <span class="row-value">{{ item.count }} 条</span>
            <span class="row-extra">{{ formatBytes(item.size_bytes) }}</span>
          </li>
        </ul>
      </section>

      <section class="block">
        <h3 class="block-title">标签分布</h3>
        <p v-if="stats.by_tag.length === 0" class="faint">还没有标签使用记录</p>
        <ul v-else class="rows">
          <li v-for="item in stats.by_tag" :key="item.tag_id" class="row">
            <span class="row-label">{{ item.name }}</span>
            <span class="row-track">
              <span class="row-bar" :style="{ width: barWidth(item.count, tagMax) }" />
            </span>
            <span class="row-value">{{ item.count }} 条</span>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<style scoped>
.stats {
  display: flex;
  flex-direction: column;
  gap: 18px;
  max-width: 720px;
}

.head {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.title {
  margin: 0;
  font-size: 18px;
}

.cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel);
}

.card-label {
  font-size: 12px;
  color: var(--text-dim);
}

.card-value {
  font-size: 22px;
  line-height: 1.2;
}

.card-note {
  font-size: 12px;
  color: var(--warn, #b45309);
}

.block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.block-title {
  margin: 0;
  font-size: 14px;
}

.rows {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.row {
  display: grid;
  grid-template-columns: 80px minmax(0, 1fr) 56px 72px;
  gap: 8px;
  align-items: center;
  font-size: 13px;
}

.row-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row-track {
  height: 8px;
  border-radius: 4px;
  background: var(--panel-alt);
  overflow: hidden;
}

.row-bar {
  display: block;
  height: 100%;
  border-radius: 4px;
  background: var(--accent);
}

.row-value,
.row-extra {
  text-align: right;
  color: var(--text-dim);
}
</style>
