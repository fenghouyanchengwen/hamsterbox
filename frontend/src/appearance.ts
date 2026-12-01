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

export type ThemeMode = 'light' | 'dark' | 'system'
export type Density = 'comfortable' | 'compact'
/** 条目在列表区的展示形态：列表（横向卡片）或图标（网格） */
export type EntryLayout = 'list' | 'grid'

export interface AppearanceSettings {
  theme: ThemeMode
  density: Density
  entryLayout: EntryLayout
}

const STORAGE_KEY = 'hamsterbox.appearance'
const DEFAULTS: AppearanceSettings = {
  theme: 'system',
  density: 'comfortable',
  entryLayout: 'list',
}

function isThemeMode(value: unknown): value is ThemeMode {
  return value === 'light' || value === 'dark' || value === 'system'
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

function systemPrefersDark(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false
  }
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

/** 把 'system' 解析成实际生效的明暗 */
export function resolvedTheme(mode: ThemeMode): 'light' | 'dark' {
  if (mode !== 'system') {
    return mode
  }
  return systemPrefersDark() ? 'dark' : 'light'
}

function apply(settings: AppearanceSettings): void {
  if (typeof document === 'undefined') {
    return
  }
  const theme = resolvedTheme(settings.theme)
  const root = document.documentElement
  root.dataset.theme = theme
  root.dataset.density = settings.density
  // 让原生控件（滚动条、下拉、日期选择器）跟随明暗
  root.style.colorScheme = theme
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

  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      // 只有"跟随系统"时才需要响应系统切换
      if (appearance.value.theme === 'system') {
        apply(appearance.value)
      }
    })
  }
}
