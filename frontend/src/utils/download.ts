/**
 * 让浏览器把一段二进制保存成文件。
 *
 * 说明：桌面版（PyWebView/WebView2）沿用同一套下载机制，文件会落到系统的下载目录。
 * 桥目前没有"把字节写到指定路径"的方法（只有 choose_save_path 返回路径），
 * 所以暂时不能由用户精确指定保存位置。要改成"选路径再写盘"需要成员八加一个桥方法。
 */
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
