<template>
  <div class="modal-backdrop" data-testid="delivery-panel">
    <div class="modal delivery-modal">
      <h3>取证交件明细</h3>

      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">已交证据</span>
          <strong class="stat-value" data-testid="delivered-count">{{ summary?.已交 ?? 0 }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">待补报</span>
          <strong class="stat-value" data-testid="pending-count">{{ summary?.待补报 ?? 0 }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">已签发包</span>
          <strong class="stat-value">{{ summary?.已签发包 ?? 0 }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">补充包</span>
          <strong class="stat-value">{{ summary?.补充包 ?? 0 }}</strong>
        </article>
      </div>

      <h4>已发包与补充包</h4>
      <table class="data-table">
        <thead>
          <tr><th>包编号</th><th>类型</th><th>关联事件</th><th>证据数</th><th>状态</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="pkg in packages" :key="pkg.id" :data-testid="`delivery-pkg-${pkg.id}`">
            <td>{{ pkg.包编号 }}</td>
            <td>{{ pkg.包类型 }}</td>
            <td>{{ pkg.关联事件 }}</td>
            <td>{{ pkg.证据数量 }}</td>
            <td>{{ pkg.status }}</td>
            <td class="row-actions">
              <button class="link" type="button" @click="onVerify(pkg)">核验</button>
            </td>
          </tr>
          <tr v-if="!packages.length">
            <td colspan="6" class="empty-state">暂无已签发的核对包</td>
          </tr>
        </tbody>
      </table>

      <h4>实际交件记录</h4>
      <table class="data-table">
        <thead>
          <tr>
            <th>登记编号</th><th>包编号</th><th>事件</th><th>航次</th>
            <th>位置报告</th><th>定位时间</th><th>经度</th><th>纬度</th><th>状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in deliveries" :key="row.id" :data-testid="`delivery-${row.id}`">
            <td>{{ row.登记编号 }}</td>
            <td>{{ row.包编号 ?? '—' }}</td>
            <td>#{{ row.incident_id }}</td>
            <td>#{{ row.voyage_id }}</td>
            <td>#{{ row.ais_id }}</td>
            <td>{{ row.定位时间 }}</td>
            <td>{{ row.经度 }}</td>
            <td>{{ row.纬度 }}</td>
            <td>{{ row.状态 }}</td>
          </tr>
          <tr v-if="!deliveries.length">
            <td colspan="9" class="empty-state">暂无交件记录</td>
          </tr>
        </tbody>
      </table>

      <details class="receive-box">
        <summary>接收核对包文件（粘贴下载的 JSON）</summary>
        <textarea v-model="receiveText" data-testid="receive-text" rows="4"
          placeholder='{"文件类型":"航行事件取证核对包", ...}'></textarea>
        <button class="btn primary" type="button" data-testid="receive-submit" @click="onReceive">
          验证并登记交件
        </button>
      </details>

      <footer class="page-foot">
        <span v-if="message" :class="messageOk ? '' : 'error-text'" data-testid="delivery-message">{{ message }}</span>
        <span v-else></span>
        <span>
          <button class="btn ghost" type="button" @click="reload">刷新</button>
          <button class="btn" type="button" @click="$emit('close')">关闭</button>
        </span>
      </footer>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { listDeliveries, listPackages, receivePackage, verifyPackage } from '@/api/forensic'
import type { DeliveryRow, DeliverySummary, EvidencePackage } from '@/data/types'

defineEmits<{ close: [] }>()

const deliveries = ref<DeliveryRow[]>([])
const packages = ref<EvidencePackage[]>([])
const summary = ref<DeliverySummary | null>(null)
const receiveText = ref('')
const message = ref('')
const messageOk = ref(true)

async function reload() {
  const payload = await listDeliveries()
  deliveries.value = payload.items
  summary.value = payload.summary
  packages.value = await listPackages()
}

async function onVerify(pkg: EvidencePackage) {
  const result = await verifyPackage(pkg.id)
  messageOk.value = result.valid
  message.value = `${pkg.包编号} 核验：${result.message}`
}

async function onReceive() {
  try {
    const content = JSON.parse(receiveText.value)
    const result = await receivePackage(content)
    messageOk.value = result.ok
    message.value = result.message
    await reload()
  } catch {
    messageOk.value = false
    message.value = '文件不是有效的核对包 JSON'
  }
}

onMounted(reload)
</script>

<style scoped>
.delivery-modal { width: min(960px, 100%); }
.delivery-modal h4 { margin: 14px 0 6px; font-size: 13px; }
.receive-box { margin-top: 12px; font-size: 13px; }
.receive-box textarea { width: 100%; box-sizing: border-box; margin: 8px 0; font-family: monospace; font-size: 12px; }
</style>
