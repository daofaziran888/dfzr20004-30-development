/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 取证核对包：事件快照 + 窗口内航迹快照 + 取证签名。 */
export type EvidenceTrack = {
  ais_id: number
  定位时间: string
  经度: string
  纬度: string
  航速节: string
  航向角度: string
}

export type EvidencePackage = {
  id: number
  包编号: string
  包类型: string
  关联事件: string
  取证窗口: string
  证据数量: number
  取证签名: string
  负责人: string
  备注说明: string
  status: string
  incident_id: number
  voyage_id: number
  window_start: string
  window_end: string
  sequence: number
  父包编号: string | null
  payload: { 证据: EvidenceTrack[] } & Record<string, unknown>
  issued_at: string
  received_at: string | null
}

export type DeliveryRow = {
  id: number
  登记编号: string
  incident_id: number
  package_id: number | null
  包编号: string | null
  voyage_id: number
  ais_id: number
  定位时间: string
  经度: string
  纬度: string
  状态: string
  登记时间: string
  备注说明: string
}

export type DeliverySummary = {
  已交: number
  待补报: number
  已签发包: number
  补充包: number
}

export type VerifyResult = {
  valid: boolean
  message: string
  包编号?: string
  证据数量?: number
  证据明细?: EvidenceTrack[]
  issued?: boolean
}
