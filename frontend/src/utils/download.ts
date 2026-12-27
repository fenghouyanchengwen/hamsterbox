/**
 * 把一个二进制对象保存成文件。
 *
 * 两条路径：
 * - 桌面窗口（PyWebView）：先弹「另存为」让用户选路径，再通过桥的 save_bytes
 *   把 base64 字节写进去（可以精确控制位置）；
 * - 浏览器：退化为 `<a download>`，文件落到系统下载目录。
 */
import { chooseSavePath, hasBridge, saveBytes } from '../bridge'

export interface SaveResult {
  saved: boolean
  path?: string
  message: string
}

/** 浏览器下载方式；桌面端不再使用（改走 saveBlobWithDialog） */
export function saveBlob(blob: Blob, filename: string): void {
  if (typeof document === 'undefined') {
    return
  }
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.style.display = 'none'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 2000)
}

/** Blob → base64 字符串（去掉 data URL 前缀） */
export function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const text = String(reader.result ?? '')
      const index = text.indexOf(',')
      resolve(index >= 0 ? text.slice(index + 1) : text)
    }
    reader.onerror = () => reject(reader.error ?? new Error('读取文件内容失败'))
    reader.readAsDataURL(blob)
  })
}

/**
 * 保存二进制：桌面端让用户选保存路径后写入；浏览器端退化为下载。
 */
export async function saveBlobWithDialog(
  blob: Blob,
  filename: string,
  fileType = '',
): Promise<SaveResult> {
  if (!hasBridge()) {
    saveBlob(blob, filename)
    return {
      saved: true,
      message: `已开始下载 ${filename}（浏览器环境会保存到系统下载目录）`,
    }
  }

  let path: string | null
  try {
    path = await chooseSavePath(filename, fileType)
  } catch {
    return { saved: false, message: '无法打开保存对话框' }
  }
  if (!path) {
    return { saved: false, message: '已取消保存' }
  }

  let base64: string
  try {
    base64 = await blobToBase64(blob)
  } catch {
    return { saved: false, message: '读取导出内容失败' }
  }

  const result = await saveBytes(path, base64)
  if (!result.ok) {
    return { saved: false, message: result.message ?? '写入文件失败' }
  }
  return { saved: true, path, message: `已保存到 ${path}` }
}
