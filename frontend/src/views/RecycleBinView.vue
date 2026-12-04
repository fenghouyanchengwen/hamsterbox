<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { clearRecycleLog, loadRecycleLog, type RecycleLogEntry } from '../utils/recycleLog'
import { formatBytes, formatDateTime } from '../utils/format'

/**
 * 回收站说明页。
 *
 * 后端删除文件时调用的是**系统回收站**（`adapters/recycle_bin.py`），没有提供
 * "列出回收站内容 / 恢复" 的接口 —— 那是重复实现 Windows 的能力，也有越权风险。
 * 因此这里只做两件事：说明删除去向、展示本机的最近删除记录，并给出恢复路径。
 */
const entries = ref<RecycleLogEntry[]>([])

function refresh(): void {
  entries.value = loadRecycleLog()
}

onMounted(refresh)

function clear(): void {
  clearRecycleLog()
  refresh()
}
</script>

<template>
  <div class="recycle">
    <header class="head">
      <div>
        <h2 class="title">回收站</h2>
        <p class="faint">删除的文件进入系统回收站，仓鼠盒不另行保存副本</p>
      </div>
      <button class="btn" type="button" :disabled="entries.length === 0" @click="clear">
        清空本页记录
      </button>
    </header>

    <div class="panel">
      <div class="panel-head">
        <span class="panel-title">怎么找回文件</span>
      </div>
      <div class="panel-body">
        <ol class="steps">
          <li>按 <code>Win + E</code> 打开资源管理器。</li>
          <li>在地址栏输入 <code>shell:RecycleBinFolder</code> 并回车，打开系统回收站。</li>
          <li>找到对应文件，右键选择「还原」，文件会回到删除前的位置。</li>
        </ol>
        <p class="faint">
          注意：清空系统回收站后无法恢复。仓鼠盒只负责把文件**移入**回收站，
          不做永久删除，也不代替系统管理回收站内容。
        </p>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head">
        <span class="panel-title">最近删除</span>
        <span class="badge">{{ entries.length }} 批</span>
      </div>
      <div class="panel-body">
        <p v-if="entries.length === 0" class="faint">
          还没有删除记录。删除文件后，这里会留下一份本机日志，方便回忆删了什么。
        </p>

        <div v-for="(entry, index) in entries" :key="`${entry.at}-${index}`" class="batch">
          <p class="batch-head">
            <span>{{ formatDateTime(entry.at) }}</span>
            <span class="faint">{{ entry.files.length }} 个文件</span>
          </p>
          <ul class="file-list">
            <li v-for="file in entry.files" :key="file.name + String(file.size)" class="file">
              <span class="file-name">{{ file.name }}</span>
              <span class="faint">{{ formatBytes(file.size) }}</span>
            </li>
          </ul>
        </div>
      </div>
    </div>

    <p class="faint note">
      这份记录只保存在本机浏览器存储里，按地址隔离（<code>127.0.0.1</code> 与
      <code>localhost</code> 各一份），最多保留最近 20 批。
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

.steps {
  margin: 0;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.9;
}

.batch {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: hidden;
}

.batch-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  background: var(--panel-alt);
  font-size: 12.5px;
}

.file-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.file {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 5px 10px;
  border-top: 1px solid var(--border);
  font-size: 12.5px;
}

.file-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.note {
  padding: 0 2px;
}

code {
  padding: 1px 4px;
  border-radius: 4px;
  background: var(--panel-alt);
  font-family: Consolas, "Courier New", monospace;
  font-size: 11.5px;
}
</style>
