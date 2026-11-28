<template>
  <div class="modal-backdrop" data-testid="forensic-panel">
    <div class="modal forensic-modal">
      <h3>取证核对 · {{ incident.事件类型 }}（{{ incident.登记编号 }}）</h3>
      <p class="forensic-scene">
        现场描述：{{ incident.备注说明 || '—' }}　处置结果：{{ incident.处置结果 || '—' }}
      </p>

      <form class="forensic-form" @submit.prevent="submitIssue">
        <label>
          <span>取证窗口开始</span>
          <input v-model="windowStart" data-testid="window-start" placeholder="2026-11-02 08:00" required />
        </label>
        <label>
          <span>取证窗口结束</span>
          <input v-model="windowEnd" data-testid="window-end" placeholder="2026-11-03 20:00" required />
        </label>
        <label>
          <span>签发人</span>
          <input v-model="operator" data-testid="operator" placeholder="值班调度" />
        </label>
        <button class="btn primary" data-testid="issue-package" type="submit" :disabled="busy">
          签发取证包
        </button>
      </form>

      <table class="data-table">
        <thead>
          <tr>
            <th>包编号</th><th>类型</th><th>取证窗口</th><th>证据数</th>
            <th>取证签名</th><th>状态</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="pkg in packages" :key="pkg.id">
            <tr :data-testid="`pkg-${pkg.id}`">
              <td>{{ pkg.包编号 }}</td>
              <td>{{ pkg.包类型 }}</td>
              <td>{{ pkg.取证窗口 }}</td>
              <td>{{ pkg.证据数量 }}</td>
              <td class="sig-cell" :title="pkg.取证签名">{{ shortSig(pkg.取证签名) }}</td>
              <td>{{ pkg.status }}</td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`download-${pkg.id}`" @click="onDownload(pkg)">下载</button>
                <button class="link" type="button" :data-testid="`verify-${pkg.id}`" @click="onVerify(pkg)">核验</button>
                <button class="link" type="button" :data-testid="`detail-${pkg.id}`" @click="toggleDetail(pkg.id)">明细</button>
                <button class="link" type="button" :data-testid="`supplement-${pkg.id}`" @click="onSupplement(pkg)">再次取证</button>
              </td>
            </tr>
            <tr v-if="expandedId === pkg.id" class="detail-row">
              <td colspan="7">
                <table class="data-table inner-table">
                  <thead>
                    <tr><th>位置报告</th><th>定位时间</th><th>经度</th><th>纬度</th><th>航速节</th><th>航向</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in pkg.payload?.证据 ?? []" :key="item.ais_id">
                      <td>#{{ item.ais_id }}</td>
                      <td>{{ item.定位时间 }}</td>
                      <td>{{ item.经度 }}</td>
                      <td>{{ item.纬度 }}</td>
                      <td>{{ item.航速节 }}</td>
                      <td>{{ item.航向角度 }}</td>
                    </tr>
                  </tbody>
                </table>
              </td>
            </tr>
          </template>
          <tr v-if="!packages.length">
            <td colspan="7" class="empty-state">尚未签发取证包，请先圈定取证窗口</td>
          </tr>
        </tbody>
      </table>

      <footer class="page-foot">
        <span v-if="message" :class="messageOk ? '' : 'error-text'" data-testid="forensic-message">{{ message }}</span>
        <span v-else></span>
        <button class="btn" type="button" @click="$emit('close')">关闭</button>
      </footer>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  downloadPackage,
  issuePackage,
  listPackages,
  supplementPackage,
  verifyPackage,
} from '@/api/forensic'
import type { EntryRow, EvidencePackage } from '@/data/types'

const props = defineProps<{ incident: EntryRow }>()
defineEmits<{ close: [] }>()

const packages = ref<EvidencePackage[]>([])
const windowStart = ref('')
const windowEnd = ref('')
const operator = ref('值班调度')
const message = ref('')
const messageOk = ref(true)
const busy = ref(false)
const expandedId = ref<number | null>(null)

function shortSig(sig: string): string {
  return sig ? `${sig.slice(0, 12)}…` : '—'
}

function toggleDetail(id: number) {
  expandedId.value = expandedId.value === id ? null : id
}

async function reload() {
  packages.value = await listPackages(Number(props.incident.id))
}

async function submitIssue() {
  busy.value = true
  try {
    const result = await issuePackage(
      Number(props.incident.id), windowStart.value, windowEnd.value, operator.value)
    messageOk.value = result.ok
    message.value = result.message
    await reload()
  } finally {
    busy.value = false
  }
}

async function onDownload(pkg: EvidencePackage) {
  await downloadPackage(pkg)
  messageOk.value = true
  message.value = `${pkg.包编号} 已下载，可离线复查当时采用的航迹`
}

async function onVerify(pkg: EvidencePackage) {
  const result = await verifyPackage(pkg.id)
  messageOk.value = result.valid
  message.value = `${pkg.包编号} 核验：${result.message}`
}

async function onSupplement(pkg: EvidencePackage) {
  const result = await supplementPackage(pkg.id, operator.value)
  messageOk.value = result.ok
  message.value = result.message
  await reload()
}

onMounted(reload)
</script>

<style scoped>
.forensic-modal { width: min(860px, 100%); }
.forensic-scene { color: var(--muted); font-size: 13px; }
.forensic-form { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin-bottom: 12px; }
.forensic-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.forensic-form input { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
.sig-cell { font-family: monospace; font-size: 12px; }
.detail-row td { background: #fafbfc; }
.inner-table th, .inner-table td { padding: 4px 8px; font-size: 12px; }
</style>
