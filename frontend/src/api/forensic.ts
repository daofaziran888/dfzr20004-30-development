/** 取证核对包接口：签发、下载、核验、再次取证与航迹交件登记。 */
import { request } from './client'
import type {
  ActionResult,
  DeliveryRow,
  DeliverySummary,
  EvidencePackage,
  VerifyResult,
} from '@/data/types'

export async function issuePackage(
  incidentId: number,
  windowStart: string,
  windowEnd: string,
  operator: string,
): Promise<ActionResult> {
  const response = await request('/api/forensic/packages', {
    method: 'POST',
    body: JSON.stringify({
      incident_id: incidentId,
      window_start: windowStart,
      window_end: windowEnd,
      operator,
    }),
  })
  return await response.json()
}

export async function listPackages(incidentId?: number): Promise<EvidencePackage[]> {
  const query = incidentId ? `?incident_id=${incidentId}` : ''
  const response = await request(`/api/forensic/packages${query}`)
  if (!response.ok) throw new Error('核对包列表读取失败')
  const payload = await response.json()
  return payload.items as EvidencePackage[]
}

export async function supplementPackage(
  packageId: number,
  operator: string,
): Promise<ActionResult> {
  const response = await request(`/api/forensic/packages/${packageId}/supplement`, {
    method: 'POST',
    body: JSON.stringify({ operator }),
  })
  return await response.json()
}

export async function verifyPackage(packageId: number): Promise<VerifyResult> {
  const response = await request(`/api/forensic/packages/${packageId}/verify`, {
    method: 'POST',
    body: JSON.stringify({}),
  })
  return await response.json()
}

export async function downloadPackage(pkg: EvidencePackage): Promise<void> {
  const response = await request(`/api/forensic/packages/${pkg.id}/download`)
  if (!response.ok) throw new Error('核对包下载失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${pkg.包编号}.json`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function receivePackage(content: unknown): Promise<ActionResult> {
  const response = await request('/api/forensic/receive', {
    method: 'POST',
    body: JSON.stringify({ content }),
  })
  return await response.json()
}

export async function listDeliveries(): Promise<{
  items: DeliveryRow[]
  total: number
  summary: DeliverySummary
}> {
  const response = await request('/api/forensic/deliveries')
  if (!response.ok) throw new Error('交件明细读取失败')
  return await response.json()
}
