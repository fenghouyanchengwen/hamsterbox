<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { getVersion } from '../api/client'
import {
  THEME_PRESETS,
  appearance,
  getThemePreset,
  setDensity,
  setTheme,
  type Density,
} from '../appearance'
import RatingScale from '../components/RatingScale.vue'
import TagChip from '../components/TagChip.vue'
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

const densityOptions: { value: Density; label: string }[] = [
  { value: 'comfortable', label: '舒适' },
  { value: 'compact', label: '紧凑' },
]

const previewScore = ref<number | null>(9)
const version = ref('—')

onMounted(async () => {
  try {
    const info = await getVersion()
    version.value = info.version
  } catch {
    version.value = '未知'
  }
})

const currentTheme = computed(() => getThemePreset(appearance.value.theme))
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
            <span class="panel-title">界面主题</span>
            <span class="badge">当前：{{ currentTheme.label }}</span>
          </div>
          <div class="panel-body">
            <div class="theme-grid" role="radiogroup" aria-label="界面主题">
              <button
                v-for="preset in THEME_PRESETS"
                :key="preset.id"
                class="theme-card"
                :class="{ active: appearance.theme === preset.id }"
                type="button"
                role="radio"
                :aria-checked="appearance.theme === preset.id"
                @click="setTheme(preset.id)"
              >
                <!-- 三栏微缩示意：侧栏 + 列表 + 详情 -->
                <div
                  class="theme-swatch"
                  :style="{
                    backgroundColor: preset.preview.bg,
                    borderColor: preset.preview.border,
                  }"
                  aria-hidden="true"
                >
                  <div
                    class="swatch-sidebar"
                    :style="{
                      backgroundColor: preset.preview.sidebar,
                      borderRightColor: preset.preview.border,
                    }"
                  >
                    <div class="swatch-brand">
                      <span class="swatch-dot" :style="{ backgroundColor: preset.preview.accent }" />
                      <span class="swatch-bar w-60" :style="{ backgroundColor: preset.preview.text }" />
                    </div>
                    <div
                      class="swatch-nav-active"
                      :style="{
                        backgroundColor: preset.preview.accentSoft,
                        color: preset.preview.accent,
                      }"
                    >
                      <span class="swatch-bar w-70" :style="{ backgroundColor: preset.preview.accent }" />
                    </div>
                    <span class="swatch-bar w-50" :style="{ backgroundColor: preset.preview.border }" />
                    <span class="swatch-bar w-60" :style="{ backgroundColor: preset.preview.border }" />
                  </div>

                  <div class="swatch-list">
                    <div
                      class="swatch-card"
                      :style="{
                        backgroundColor: preset.preview.panel,
                        borderColor: preset.preview.accent,
                        boxShadow: `0 0 0 1px ${preset.preview.accentSoft}`,
                      }"
                    >
                      <span
                        class="swatch-cover"
                        :style="{ backgroundColor: preset.preview.accentSoft }"
                      />
                      <div class="swatch-lines">
                        <span class="swatch-bar w-80" :style="{ backgroundColor: preset.preview.text }" />
                        <span class="swatch-bar w-55" :style="{ backgroundColor: preset.preview.textDim }" />
                      </div>
                    </div>
                    <div
                      class="swatch-card"
                      :style="{
                        backgroundColor: preset.preview.panel,
                        borderColor: preset.preview.border,
                      }"
                    >
                      <span
                        class="swatch-cover"
                        :style="{ backgroundColor: preset.preview.panelAlt }"
                      />
                      <div class="swatch-lines">
                        <span class="swatch-bar w-70" :style="{ backgroundColor: preset.preview.text }" />
                        <span class="swatch-bar w-45" :style="{ backgroundColor: preset.preview.border }" />
                      </div>
                    </div>
                  </div>

                  <div
                    class="swatch-detail"
                    :style="{
                      backgroundColor: preset.preview.panel,
                      borderLeftColor: preset.preview.border,
                    }"
                  >
                    <span class="swatch-bar w-75" :style="{ backgroundColor: preset.preview.text }" />
                    <div class="swatch-stars" :style="{ color: preset.preview.warn }">★★★★☆</div>
                    <span class="swatch-bar w-90" :style="{ backgroundColor: preset.preview.border }" />
                    <span
                      class="swatch-cta"
                      :style="{ backgroundColor: preset.preview.accent }"
                    />
                  </div>
                </div>

                <div class="theme-meta">
                  <div class="theme-title-row">
                    <span class="theme-name">{{ preset.label }}</span>
                    <span class="theme-tag">{{ preset.badge }}</span>
                    <span
                      class="theme-check"
                      :class="{ on: appearance.theme === preset.id }"
                      aria-hidden="true"
                    >
                      {{ appearance.theme === preset.id ? '✓' : '' }}
                    </span>
                  </div>
                  <p class="theme-desc">{{ preset.description }}</p>
                  <div class="theme-dots" aria-hidden="true">
                    <span
                      class="palette-dot"
                      title="背景色"
                      :style="{ backgroundColor: preset.preview.bg, borderColor: preset.preview.border }"
                    />
                    <span
                      class="palette-dot"
                      title="面板色"
                      :style="{ backgroundColor: preset.preview.panel, borderColor: preset.preview.border }"
                    />
                    <span
                      class="palette-dot"
                      title="主文字色"
                      :style="{ backgroundColor: preset.preview.text, borderColor: preset.preview.border }"
                    />
                    <span
                      class="palette-dot"
                      title="强调色"
                      :style="{ backgroundColor: preset.preview.accent, borderColor: preset.preview.accent }"
                    />
                    <span
                      class="palette-dot"
                      title="评分色"
                      :style="{ backgroundColor: preset.preview.warn, borderColor: preset.preview.warn }"
                    />
                  </div>
                </div>
              </button>
            </div>
            <p class="faint">
              点击卡片即可实时切换全局配色，首次打开默认使用「默认浅色」。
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

        <p class="faint moved-hint">
          条目视图（列表 / 图标）的切换已移到「全部条目」页顶部，随用随切。
        </p>

        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">实时预览</span>
          </div>
          <div class="panel-body">
            <div class="preview">
              <div class="preview-card">
                <div class="preview-head">
                  <div class="preview-title">三体（全集）</div>
                  <span class="badge">书籍</span>
                </div>
                <div class="preview-desc">科幻长篇三部曲，从文革背景写到宇宙终结。</div>
                <div class="preview-tags">
                  <TagChip name="科幻硬核" :color="currentTheme.preview.accent" active />
                  <RatingScale :rating="previewScore" @change="previewScore = $event" />
                </div>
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

/* ---- 主题预览卡片 ---- */

.theme-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 12px;
}

.theme-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px;
  border: 1.5px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  color: var(--text);
  text-align: left;
  transition:
    border-color 0.16s,
    box-shadow 0.16s,
    transform 0.16s,
    background 0.16s;
}

.theme-card:hover {
  border-color: var(--border-strong);
  box-shadow: var(--shadow-card);
  transform: translateY(-1px);
}

.theme-card:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.theme-card.active {
  border-color: var(--accent);
  background: var(--panel-alt);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.theme-swatch {
  display: grid;
  grid-template-columns: 52px minmax(0, 1fr) 64px;
  height: 92px;
  width: 100%;
  border: 1px solid;
  border-radius: calc(var(--radius) - 3px);
  overflow: hidden;
}

.swatch-sidebar {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px 6px;
  border-right: 1px solid;
}

.swatch-brand {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-bottom: 2px;
}

.swatch-dot {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.swatch-nav-active {
  display: flex;
  align-items: center;
  height: 13px;
  padding: 0 4px;
  border-radius: 4px;
}

.swatch-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 7px;
}

.swatch-card {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 6px;
  border: 1px solid;
  border-radius: 5px;
}

.swatch-cover {
  flex: none;
  width: 15px;
  height: 20px;
  border-radius: 3px;
}

.swatch-lines {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.swatch-detail {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 8px 7px;
  border-left: 1px solid;
}

.swatch-stars {
  font-size: 9px;
  line-height: 1;
  letter-spacing: -0.5px;
}

.swatch-cta {
  margin-top: auto;
  width: 34px;
  height: 11px;
  border-radius: 3px;
}

.swatch-bar {
  display: block;
  height: 4px;
  border-radius: 999px;
}

.w-45 {
  width: 45%;
}

.w-50 {
  width: 50%;
}

.w-55 {
  width: 55%;
}

.w-60 {
  width: 60%;
}

.w-70 {
  width: 70%;
}

.w-75 {
  width: 75%;
}

.w-80 {
  width: 80%;
}

.w-90 {
  width: 90%;
}

.theme-meta {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.theme-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.theme-name {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text);
}

.theme-tag {
  padding: 0 6px;
  border-radius: 999px;
  background: var(--panel-alt);
  border: 1px solid var(--border);
  color: var(--text-dim);
  font-size: 11px;
  line-height: 1.6;
}

.theme-card.active .theme-tag {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}

.theme-check {
  margin-left: auto;
  width: 18px;
  height: 18px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1.5px solid var(--border-strong);
  border-radius: 50%;
  color: transparent;
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}

.theme-check.on {
  border-color: var(--accent);
  background: var(--accent);
  color: var(--accent-contrast);
}

.theme-desc {
  color: var(--text-dim);
  font-size: 12px;
  line-height: 1.55;
}

.theme-dots {
  display: flex;
  align-items: center;
  gap: 5px;
  padding-top: 2px;
}

.palette-dot {
  width: 13px;
  height: 13px;
  border: 1px solid;
  border-radius: 50%;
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
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  box-shadow: var(--shadow-card);
}

.preview-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.preview-title {
  font-weight: 600;
}

.preview-desc {
  color: var(--text-dim);
  font-size: 12px;
}

.preview-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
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
