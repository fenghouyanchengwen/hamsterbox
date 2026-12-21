/**
 * 外观设置：主题与界面密度。
 *
 * 纯前端能力，不依赖后端接口，因此可以独立于"库位置/重建索引"先做。
 * 设置保存在本机浏览器存储里（localStorage）。
 *
 * 注意：localStorage 按 origin 隔离，`localhost:5173` 与 `127.0.0.1:5173`、
 * 以及桌面版的 `127.0.0.1:8000` 是三份互不相通的存储。项目已统一使用
 * `127.0.0.1`（见 docs/frontend-guide.md），切换地址会表现为"设置丢了"。
 */

import { ref, watch } from 'vue'

export type ThemeId = 'light' | 'dark' | 'acorn'
export type ThemeMode = ThemeId
export type Density = 'comfortable' | 'compact'
/** 条目在列表区的展示形态：列表（横向卡片）或图标（网格） */
export type EntryLayout = 'list' | 'grid'

export interface ThemePreviewPalette {
  bg: string
  sidebar: string
  panel: string
  panelAlt: string
  border: string
  text: string
  textDim: string
  accent: string
  accentSoft: string
  warn: string
}

export interface ThemePreset {
  id: ThemeId
  label: string
  badge: string
  description: string
  colorScheme: 'light' | 'dark'
  preview: ThemePreviewPalette
}

export const THEME_PRESETS: readonly ThemePreset[] = [
  {
    id: 'light',
    label: '默认浅色',
    badge: '默认',
    description: '清爽明快的清风蓝白工作台，信息层级干净利落。',
    colorScheme: 'light',
    preview: {
      bg: '#f7f8fa',
      sidebar: '#ffffff',
      panel: '#ffffff',
      panelAlt: '#fbfcfe',
      border: '#e5e7eb',
      text: '#1f1f1f',
      textDim: '#5a6b85',
      accent: '#5b8ff9',
      accentSoft: '#eef3ff',
      warn: '#f6bd16',
    },
  },
  {
    id: 'dark',
    label: '深色主题',
    badge: '夜幕',
    description: '低眩光深灰夜幕底色，适合夜间浏览与暗室影音整理。',
    colorScheme: 'dark',
    preview: {
      bg: '#14161a',
      sidebar: '#1b1e24',
      panel: '#1b1e24',
      panelAlt: '#22262e',
      border: '#2c313a',
      text: '#e6e8ec',
      textDim: '#a3acbb',
      accent: '#7aa6ff',
      accentSoft: '#1e2a44',
      warn: '#f6c445',
    },
  },
  {
    id: 'acorn',
    label: '暖栗松果',
    badge: '木屋',
    description: '暖羊皮纸米杏底配胡桃木墨色与琥珀榛果橙，如温润的木质藏书盒。',
    colorScheme: 'light',
    preview: {
      bg: '#f4ede2',
      sidebar: '#fbf7f0',
      panel: '#fbf7f0',
      panelAlt: '#efe6d8',
      border: '#e2d5c3',
      text: '#2c2119',
      textDim: '#6b5747',
      accent: '#c46a2b',
      accentSoft: '#f5e3d0',
      warn: '#d9951a',
    },
  },
]

export interface AppearanceSettings {
  theme: ThemeMode
  density: Density
  entryLayout: EntryLayout
}

const STORAGE_KEY = 'hamsterbox.appearance'
const DEFAULTS: AppearanceSettings = {
  theme: 'light',
  density: 'comfortable',
  entryLayout: 'list',
}

export function isThemeMode(value: unknown): value is ThemeMode {
  return value === 'light' || value === 'dark' || value === 'acorn'
}

export function getThemePreset(theme: ThemeMode): ThemePreset {
  return THEME_PRESETS.find((preset) => preset.id === theme) ?? THEME_PRESETS[0]
}

function read(): AppearanceSettings {
  if (typeof localStorage === 'undefined') {
    return { ...DEFAULTS }
  }
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) {
      return { ...DEFAULTS }
    }
    const parsed = JSON.parse(raw) as Partial<AppearanceSettings>
    return {
      theme: isThemeMode(parsed.theme) ? parsed.theme : DEFAULTS.theme,
      density: parsed.density === 'compact' ? 'compact' : 'comfortable',
      entryLayout: parsed.entryLayout === 'grid' ? 'grid' : 'list',
    }
  } catch {
    // 存储被禁用或内容损坏时按默认值走，不让设置页崩掉
    return { ...DEFAULTS }
  }
}

function persist(value: AppearanceSettings): void {
  if (typeof localStorage === 'undefined') {
    return
  }
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(value))
  } catch {
    // 隐私模式下写入会失败，忽略即可：本次会话内设置仍然生效
  }
}

function apply(settings: AppearanceSettings): void {
  if (typeof document === 'undefined') {
    return
  }
  const preset = getThemePreset(settings.theme)
  const root = document.documentElement
  root.dataset.theme = preset.id
  root.dataset.density = settings.density
  // 让原生控件（滚动条、下拉、复选框）跟随主题明暗底色
  root.style.colorScheme = preset.colorScheme
}

/** 全局唯一的外观状态 */
export const appearance = ref<AppearanceSettings>(read())

export function setTheme(theme: ThemeMode): void {
  appearance.value = { ...appearance.value, theme }
}

export function setDensity(density: Density): void {
  appearance.value = { ...appearance.value, density }
}

export function setEntryLayout(entryLayout: EntryLayout): void {
  appearance.value = { ...appearance.value, entryLayout }
}

/** 由 main.ts 在挂载前调用：先应用一次，避免首屏闪白 */
export function initAppearance(): void {
  apply(appearance.value)

  watch(
    appearance,
    (value) => {
      apply(value)
      persist(value)
    },
    { deep: true },
  )
}
