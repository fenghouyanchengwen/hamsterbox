<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { getVersion } from '../api/client'
import { appearance, setDensity, setEntryLayout, setTheme, type Density, type EntryLayout, type ThemeMode } from '../appearance'
import TagManager from '../components/TagManager.vue'

/**
 * 设置页。
 *
 * 分区：外观（已完成）、标签管理（已完成）、其他（等后端接口）。
 * 外观是纯前端能力，不依赖任何接口，所以先做它。
 */
const emit = defineEmits<{
  (e: 'changed'): void
}>()

type Section = 'appearance' | 'tags' | 'other'

const section = ref<Section>('appearance')

const sections: { value: Section; label: string; hint: string }[] = [
  { value: 'appearance', label: '外观', hint: '主题与界面密度' },
  { value: 'tags', label: '标签管理', hint: '分类与标签的增删改' },
  { value: 'other', label: '其他', hint: '库位置、索引与版本' },
]

const themeOptions: { value: ThemeMode; label: string }[] = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'system', label: '跟随系统' },
]

const densityOptions: { value: Density; label: string }[] = [
  { value: 'comfortable', label: '舒适' },
  { value: 'compact', label: '紧凑' },
]

const layoutOptions: { value: EntryLayout; label: string }[] = [
  { value: 'list', label: '列表' },
  { value: 'grid', label: '图标' },
]

const version = ref('—')

onMounted(async () => {
  try {
    const info = await getVersion()
    version.value = info.version
  } catch {
    version.value = '未知'
  }
})

/** 只有"跟随系统"时才有实际生效的明暗需要额外说明 */
const themeNote = computed(() => {
  if (appearance.value.theme !== 'system') {
    return ''
  }
  const dark =
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-color-scheme: dark)').matches
      : false
  return dark ? '系统为深色，正在跟随' : '系统为浅色，正在跟随'
})
</script>

<template>
  <div class="settings">
    <aside class="side">
      <h2 class="side-title">设置</h2>
      <button
        v-for="item in sections"
        :key="item.value"
        class="side-item"
        :class="{ active: section === item.value }"
        type="button"
        @click="section = item.value"
      >
        <span class="side-label">{{ item.label }}</span>
        <span class="side-hint">{{ item.hint }}</span>
      </button>
      <p class="side-foot faint">版本 {{ version }}</p>
    </aside>

    <section class="content">
      <!-- 外观 -->
      <template v-if="section === 'appearance'">
        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">主题</span>
            <span v-if="themeNote" class="badge">{{ themeNote }}</span>
          </div>
          <div class="panel-body">
            <div class="segmented">
              <button
                v-for="option in themeOptions"
                :key="option.value"
                class="segmented-item"
                :class="{ active: appearance.theme === option.value }"
                type="button"
                @click="setTheme(option.value)"
              >
                {{ option.label }}
              </button>
            </div>
            <p class="faint">
              深色主题覆盖整个界面配色；「跟随系统」会在系统切换深浅色时自动跟随。
            </p>
          </div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">界面密度</span>
          </div>
          <div class="panel-body">
            <div class="segmented">
              <button
                v-for="option in densityOptions"
                :key="option.value"
                class="segmented-item"
                :class="{ active: appearance.density === option.value }"
                type="button"
                @click="setDensity(option.value)"
              >
                {{ option.label }}
              </button>
            </div>
            <p class="faint">紧凑模式会缩小间距与控件高度，屏幕较小时一屏能看到更多条目。</p>
          </div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">条目视图</span>
            <span class="badge">{{ appearance.entryLayout === 'grid' ? '图标视图' : '列表视图' }}</span>
          </div>
          <div class="panel-body">
            <div class="segmented">
              <button
                v-for="option in layoutOptions"
                :key="option.value"
                class="segmented-item"
                :class="{ active: appearance.entryLayout === option.value }"
                type="button"
                @click="setEntryLayout(option.value)"
              >
                {{ option.label }}
              </button>
            </div>
            <p class="faint">
              列表视图一行显示标题、类型与简介，信息更全；
              图标视图按封面网格排布，一屏能看到更多条目，适合按封面找东西。
            </p>
          </div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">预览</span>
          </div>
          <div class="panel-body">
            <div class="preview">
              <div class="preview-card">
                <div class="preview-title">三体（全集）</div>
                <div class="preview-desc">科幻长篇三部曲，从文革背景写到宇宙终结。</div>
                <div class="preview-actions">
                  <button class="btn btn-primary" type="button">主按钮</button>
                  <button class="btn" type="button">次按钮</button>
                  <button class="btn btn-danger" type="button">危险</button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <p class="faint note">
          外观设置保存在本机（浏览器存储），不上传、不随分享包传递。
          注意它按地址隔离：<code>127.0.0.1</code> 与 <code>localhost</code> 是两份不同的存储。
        </p>
      </template>

      <!-- 标签管理 -->
      <template v-else-if="section === 'tags'">
        <TagManager @changed="emit('changed')" />
      </template>

      <!-- 其他 -->
      <template v-else>
        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">库文件位置</span>
            <span class="badge warn">待接口</span>
          </div>
          <div class="panel-body">
            <p class="faint">
              数据层已支持（<code>app_setting_repository.py</code>、<code>db/backup.py</code>），
              但后端还没有 <code>/api/settings</code> 路由，界面先占位。
            </p>
            <button class="btn" type="button" disabled>更换库文件位置</button>
          </div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">重建索引</span>
            <span class="badge warn">待接口</span>
          </div>
          <div class="panel-body">
            <p class="faint">标题与标签索引损坏时的修复入口，需要后端提供重建接口。</p>
            <button class="btn" type="button" disabled>重建索引</button>
          </div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">关于</span>
          </div>
          <div class="panel-body">
            <div class="about-row">
              <span>版本</span>
              <span>{{ version }}</span>
            </div>
            <div class="about-row">
              <span>许可</span>
              <span>见仓库 LICENSE</span>
            </div>
            <p class="faint">仓鼠盒 LMMDB / HamsterBox · 本地优先的多媒体收藏管理工具</p>
          </div>
        </div>
      </template>
    </section>
  </div>
</template>

<style scoped>
.settings {
  height: 100%;
  display: flex;
  min-height: 0;
}

.side {
  flex: none;
  width: 200px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 16px 10px;
  border-right: 1px solid var(--border);
  background: var(--panel);
}

.side-title {
  padding: 0 10px 10px;
  font-size: 15px;
}

.side-item {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 8px 10px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  text-align: left;
}

.side-item:hover {
  background: var(--panel-alt);
}

.side-item.active {
  background: var(--accent-soft);
}

.side-label {
  font-size: 13px;
  color: var(--text);
}

.side-item.active .side-label {
  color: var(--accent);
  font-weight: 600;
}

.side-hint {
  font-size: 11px;
  color: var(--text-faint);
}

.side-foot {
  margin-top: auto;
  padding: 10px;
}

.content {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  background: var(--bg);
}

.badge.warn {
  background: var(--warn-soft);
  color: var(--warn-ink);
}

.preview {
  padding: 12px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg);
}

.preview-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
}

.preview-title {
  font-weight: 600;
}

.preview-desc {
  color: var(--text-dim);
  font-size: 12px;
}

.preview-actions {
  display: flex;
  gap: 8px;
  margin-top: 4px;
}

.note {
  padding: 0 2px;
  line-height: 1.7;
}

.about-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 4px 0;
  border-bottom: 1px dashed var(--border);
  font-size: 12.5px;
}

code {
  padding: 1px 4px;
  border-radius: 4px;
  background: var(--panel-alt);
  font-family: Consolas, "Courier New", monospace;
  font-size: 11.5px;
}
</style>
