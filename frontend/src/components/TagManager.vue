<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createTag,
  createTagCategory,
  deleteTag,
  deleteTagCategory,
  listTagCategories,
  listTags,
  updateTag,
  updateTagCategory,
} from '../api/client'
import { SYSTEM_KEY_UNCATEGORIZED, type Tag, type TagCategory } from '../types/api'
import { describeApiError } from '../utils/error'

/**
 * 标签分类与标签的管理面板。
 *
 * 左侧分类、右侧该分类下的标签；所有写操作成功后重新拉取，
 * 保证界面与服务端的唯一约束（分类重名 409、分类非空 409、标签被引用 409）一致。
 */
const emit = defineEmits<{
  (e: 'changed'): void
}>()

const categories = ref<TagCategory[]>([])
const tags = ref<Tag[]>([])
const selectedCategoryId = ref<number | null>(null)
const loading = ref(false)
const busy = ref(false)
const errorMessage = ref('')
const infoMessage = ref('')

/* ---- 派生 ---- */

const selectedCategory = computed(
  () => categories.value.find((item) => item.id === selectedCategoryId.value) ?? null,
)

const selectedTags = computed(() =>
  tags.value.filter((item) => item.category_id === selectedCategoryId.value),
)

/** 系统「未分类标签」分类：不可改名、不可删除 */
const selectedIsSystem = computed(
  () => selectedCategory.value?.system_key === SYSTEM_KEY_UNCATEGORIZED,
)

function isSystem(category: TagCategory): boolean {
  return category.system_key === SYSTEM_KEY_UNCATEGORIZED
}

function tagCount(categoryId: number): number {
  return tags.value.filter((item) => item.category_id === categoryId).length
}

/* ---- 读取 ---- */

async function load(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    const [categoryList, tagList] = await Promise.all([listTagCategories(), listTags()])
    categories.value = categoryList
    tags.value = tagList
    if (
      selectedCategoryId.value === null ||
      !categoryList.some((item) => item.id === selectedCategoryId.value)
    ) {
      selectedCategoryId.value = categoryList[0]?.id ?? null
    }
  } catch (error) {
    errorMessage.value = describeApiError(error, '无法加载标签数据')
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void load()
})

/** 包一层：统一处理 busy、错误与刷新 */
async function run(action: () => Promise<unknown>, successText: string): Promise<boolean> {
  if (busy.value) {
    return false
  }
  busy.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    await action()
    await load()
    infoMessage.value = successText
    emit('changed')
    return true
  } catch (error) {
    errorMessage.value = describeApiError(error, '操作失败')
    return false
  } finally {
    busy.value = false
  }
}

/* ---- 分类 ---- */

const newCategoryName = ref('')
const newCategoryColor = ref('#5B8FF9')
const editingCategoryId = ref<number | null>(null)
const editCategoryName = ref('')
const editCategoryColor = ref('#5B8FF9')

async function addCategory(): Promise<void> {
  const name = newCategoryName.value.trim()
  if (name.length === 0) {
    errorMessage.value = '分类名称不能为空'
    return
  }
  const ok = await run(
    () =>
      createTagCategory({
        name,
        color: newCategoryColor.value,
        sort_order: (categories.value.length + 1) * 10,
      }),
    `已新建分类「${name}」`,
  )
  if (ok) {
    newCategoryName.value = ''
  }
}

function startEditCategory(category: TagCategory): void {
  editingCategoryId.value = category.id
  editCategoryName.value = category.name
  editCategoryColor.value = category.color ?? '#5B8FF9'
}

function cancelEditCategory(): void {
  editingCategoryId.value = null
}

async function saveCategory(category: TagCategory): Promise<void> {
  const name = editCategoryName.value.trim()
  if (name.length === 0) {
    errorMessage.value = '分类名称不能为空'
    return
  }
  const ok = await run(
    () =>
      updateTagCategory(category.id, {
        name,
        color: editCategoryColor.value,
      }),
    `已更新分类「${name}」`,
  )
  if (ok) {
    editingCategoryId.value = null
  }
}

async function removeCategory(category: TagCategory): Promise<void> {
  await run(() => deleteTagCategory(category.id), `已删除分类「${category.name}」`)
}

/* ---- 标签 ---- */

const newTagName = ref('')
const editingTagId = ref<number | null>(null)
const editTagName = ref('')
const editTagCategoryId = ref<number | null>(null)

async function addTag(): Promise<void> {
  if (selectedCategoryId.value === null) {
    errorMessage.value = '请先选择一个分类'
    return
  }
  const name = newTagName.value.trim()
  if (name.length === 0) {
    errorMessage.value = '标签名称不能为空'
    return
  }
  const ok = await run(
    () => createTag({ category_id: selectedCategoryId.value as number, name }),
    `已新建标签「${name}」`,
  )
  if (ok) {
    newTagName.value = ''
  }
}

function startEditTag(tag: Tag): void {
  editingTagId.value = tag.id
  editTagName.value = tag.name
  editTagCategoryId.value = tag.category_id
}

function cancelEditTag(): void {
  editingTagId.value = null
}

async function saveTag(tag: Tag): Promise<void> {
  const name = editTagName.value.trim()
  if (name.length === 0) {
    errorMessage.value = '标签名称不能为空'
    return
  }
  const targetCategoryId = editTagCategoryId.value ?? tag.category_id
  const ok = await run(
    () => updateTag(tag.id, { name, category_id: targetCategoryId }),
    `已更新标签「${name}」`,
  )
  if (ok) {
    editingTagId.value = null
    if (targetCategoryId !== selectedCategoryId.value) {
      selectedCategoryId.value = targetCategoryId
    }
  }
}

async function removeTag(tag: Tag): Promise<void> {
  await run(() => deleteTag(tag.id), `已删除标签「${tag.name}」`)
}
</script>

<template>
  <div class="manager">
    <p v-if="errorMessage" class="banner error">{{ errorMessage }}</p>
    <p v-if="infoMessage" class="banner info">{{ infoMessage }}</p>

    <div class="columns">
      <!-- 分类 -->
      <div class="panel column">
        <div class="panel-head">
          <span class="panel-title">分类</span>
          <span class="badge">{{ categories.length }}</span>
        </div>

        <div class="panel-body scroll">
          <p v-if="loading && categories.length === 0" class="faint">加载中…</p>

          <div
            v-for="category in categories"
            :key="category.id"
            class="category-row"
            :class="{ active: category.id === selectedCategoryId }"
            @click="selectedCategoryId = category.id"
          >
            <template v-if="editingCategoryId === category.id">
              <div class="edit-block" @click.stop>
                <div class="edit-line">
                  <input v-model="editCategoryName" class="field" />
                  <input v-model="editCategoryColor" class="color" type="color" />
                </div>
                <div class="edit-actions">
                  <button class="btn btn-ghost" type="button" @click="cancelEditCategory">取消</button>
                  <button
                    class="btn btn-primary"
                    type="button"
                    :disabled="busy"
                    @click="saveCategory(category)"
                  >
                    保存
                  </button>
                </div>
              </div>
            </template>

            <template v-else>
              <span
                class="dot"
                :style="{ backgroundColor: category.color ?? 'var(--border-strong)' }"
              />
              <span class="name" :title="category.name">{{ category.name }}</span>
              <span v-if="isSystem(category)" class="badge">系统</span>
              <span class="count">{{ tagCount(category.id) }}</span>
              <span class="row-actions" @click.stop>
                <button
                  class="link"
                  type="button"
                  :disabled="isSystem(category)"
                  :title="isSystem(category) ? '系统分类不能改名' : '改名'"
                  @click="startEditCategory(category)"
                >
                  改
                </button>
                <button
                  class="link danger"
                  type="button"
                  :disabled="isSystem(category)"
                  :title="isSystem(category) ? '系统分类不能删除' : '删除分类'"
                  @click="removeCategory(category)"
                >
                  删
                </button>
              </span>
            </template>
          </div>
        </div>

        <div class="panel-foot">
          <input v-model="newCategoryName" class="field" placeholder="新分类名称" />
          <input v-model="newCategoryColor" class="color" type="color" title="分类颜色" />
          <button class="btn btn-primary" type="button" :disabled="busy" @click="addCategory">
            新建
          </button>
        </div>
      </div>

      <!-- 标签 -->
      <div class="panel column wide">
        <div class="panel-head">
          <span class="panel-title">
            {{ selectedCategory ? `${selectedCategory.name} 的标签` : '标签' }}
          </span>
          <span class="badge">{{ selectedTags.length }}</span>
        </div>

        <div class="panel-body scroll">
          <p v-if="selectedCategory === null" class="faint">先在左侧选择一个分类。</p>
          <p v-else-if="selectedTags.length === 0" class="faint">
            这个分类下还没有标签，用下面的输入框新建一个。
          </p>

          <div v-for="tag in selectedTags" :key="tag.id" class="tag-row">
            <template v-if="editingTagId === tag.id">
              <div class="edit-block">
                <div class="edit-line">
                  <input v-model="editTagName" class="field" />
                  <select v-model.number="editTagCategoryId" class="field move">
                    <option v-for="category in categories" :key="category.id" :value="category.id">
                      移到：{{ category.name }}
                    </option>
                  </select>
                </div>
                <div class="edit-actions">
                  <button class="btn btn-ghost" type="button" @click="cancelEditTag">取消</button>
                  <button
                    class="btn btn-primary"
                    type="button"
                    :disabled="busy"
                    @click="saveTag(tag)"
                  >
                    保存
                  </button>
                </div>
              </div>
            </template>

            <template v-else>
              <span class="tag-name">{{ tag.name }}</span>
              <span class="row-actions">
                <button class="link" type="button" @click="startEditTag(tag)">改名 / 移动</button>
                <button class="link danger" type="button" @click="removeTag(tag)">删除</button>
              </span>
            </template>
          </div>
        </div>

        <div class="panel-foot">
          <input
            v-model="newTagName"
            class="field"
            :disabled="selectedCategoryId === null"
            placeholder="新标签名称"
          />
          <button
            class="btn btn-primary"
            type="button"
            :disabled="busy || selectedCategoryId === null"
            @click="addTag"
          >
            新建
          </button>
        </div>
      </div>
    </div>

    <p class="faint hint">
      删除仍被条目使用的标签会返回 409，需要先在条目上移除；分类非空时也不能删除。
      这些约束由后端校验，界面只负责提示。
    </p>
  </div>
</template>

<style scoped>
.manager {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.banner {
  padding: 8px 12px;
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

.columns {
  display: grid;
  grid-template-columns: minmax(240px, 320px) 1fr;
  gap: 12px;
  align-items: start;
}

.column {
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.scroll {
  max-height: 46vh;
  overflow-y: auto;
}

.panel-foot {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 10px 14px;
  border-top: 1px solid var(--border);
}

.color {
  flex: none;
  width: 34px;
  height: 30px;
  padding: 2px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--panel);
}

.category-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.category-row:hover {
  background: var(--panel-alt);
}

.category-row.active {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex: none;
}

.name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.count {
  color: var(--text-faint);
  font-size: 12px;
}

.row-actions {
  display: flex;
  gap: 4px;
  flex: none;
}

.link {
  padding: 2px 6px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--accent);
  font-size: 12px;
}

.link:hover:not(:disabled) {
  background: var(--accent-soft);
}

.link.danger {
  color: var(--danger);
}

.link.danger:hover:not(:disabled) {
  background: var(--danger-soft);
}

.link:disabled {
  color: var(--text-faint);
  cursor: not-allowed;
}

.tag-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-alt);
}

.tag-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.edit-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
}

.edit-line {
  display: flex;
  gap: 6px;
  align-items: center;
}

.move {
  flex: none;
  width: 160px;
}

.edit-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

.hint {
  padding: 0 2px;
}
</style>
