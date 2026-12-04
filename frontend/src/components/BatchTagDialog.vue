<script setup lang="ts">
import { computed, ref } from 'vue'

import { upsertEntryTag } from '../api/client'
import type { TagCategory, TagRef } from '../types/api'
import { describeApiError } from '../utils/error'
import AppDialog from './AppDialog.vue'
import TagPicker from './TagPicker.vue'

/**
 * 批量给多个条目打同一个标签。
 *
 * 后端没有"批量打标签"接口（`/api/tags/batch/*` 是标签定义的批量移动/删除），
 * 所以这里对每个条目调用幂等的 `PUT /api/entries/{id}/tags/{tag_id}`，
 * 并逐条汇总成功/失败，避免一个失败就中断整批。
 */
const props = defineProps<{
  entryIds: number[]
  tags: TagRef[]
  categories: TagCategory[]
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'done'): void
}>()

const pickedTagId = ref<number | null>(null)
const busy = ref(false)
const errorMessage = ref('')
const summary = ref('')

const pickedTag = computed(
  () => props.tags.find((tag) => tag.id === pickedTagId.value) ?? null,
)

async function apply(): Promise<void> {
  if (pickedTagId.value === null) {
    return
  }
  busy.value = true
  errorMessage.value = ''
  summary.value = ''
  let ok = 0
  const failed: string[] = []
  for (const entryId of props.entryIds) {
    try {
      await upsertEntryTag(entryId, pickedTagId.value, { rating: null })
      ok += 1
    } catch (error) {
      failed.push(`条目 ${entryId}：${describeApiError(error, '失败')}`)
    }
  }
  busy.value = false
  if (failed.length === 0) {
    summary.value = `已为 ${ok} 个条目添加标签「${pickedTag.value?.name ?? ''}」`
    emit('done')
  } else {
    summary.value = `成功 ${ok} 个，失败 ${failed.length} 个`
    errorMessage.value = failed.join('\n')
    if (ok > 0) {
      emit('done')
    }
  }
}
</script>

<template>
  <AppDialog title="批量打标签" @close="emit('close')">
    <p class="faint">将给选中的 {{ entryIds.length }} 个条目添加同一个标签（只关联，不打分）。</p>

    <p v-if="errorMessage" class="banner error">{{ errorMessage }}</p>
    <p v-if="summary" class="banner info">{{ summary }}</p>

    <p v-if="pickedTag" class="picked">
      已选标签：<strong>{{ pickedTag.name }}</strong>
    </p>

    <TagPicker
      :tags="tags"
      :categories="categories"
      :used-tag-ids="[]"
      @pick="pickedTagId = $event"
      @close="pickedTagId = null"
    />

    <template #footer>
      <button class="btn" type="button" @click="emit('close')">关闭</button>
      <button
        class="btn btn-primary"
        type="button"
        :disabled="busy || pickedTagId === null"
        @click="apply"
      >
        {{ busy ? '处理中…' : `添加到 ${entryIds.length} 个条目` }}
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

.picked {
  font-size: 12.5px;
  color: var(--text-dim);
}
</style>
