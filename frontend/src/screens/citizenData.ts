'use client'

import type { Level } from '../components/primitives'
import {
  agoText,
  citizenStep,
  dateText,
  getTickets,
  gpsDeviation,
  levelOf,
  statusLabel,
  timesOf,
  type Status as LifeStatus,
  type Ticket,
} from '../data/tickets'

export type Kind = 'road' | 'flood' | 'tree' | 'trash' | 'light'
export type Status = 'received' | 'processing' | 'done' | 'rejected'
export type Report = {
  id: string
  title: string
  address: string
  district: string
  kind: Kind
  level: Level
  status: Status
  label: string
  raw: LifeStatus
  gpsDev?: number
  hasAfterGps: boolean
  step: number
  date: string
  ago: string
  unit: string
  x: number
  y: number
  lat: number
  lng: number
  citizenId?: string | null
  submittedAt: number
  times: string[]
  reason?: string
  rated?: number
  ktv?: string
  note?: string
  imageUrl?: string
  afterImageUrl?: string
}
export const steps = ['Tiếp nhận', 'Phân loại', 'Giao việc', 'Đang xử lý', 'Đã khắc phục']

export const toReport = (t: Ticket): Report => ({
  id: t.id,
  title: t.title,
  address: t.address,
  district: t.district,
  kind: t.kind,
  level: levelOf(t),
  step: citizenStep(t.status),
  status:
    t.status === 'REJECTED'
      ? 'rejected'
      : t.status === 'CONFIRMED' || t.status === 'CLOSED'
        ? 'done'
        : t.status === 'SUBMITTED' || t.status === 'TRIAGED'
          ? 'received'
          : 'processing',
  label: statusLabel[t.status],
  raw: t.status,
  gpsDev: t.gpsAfter ? gpsDeviation(t) : undefined,
  hasAfterGps: Boolean(t.gpsAfter),
  date: dateText(t.submittedAt),
  ago: agoText(t.submittedAt),
  unit: t.unit,
  x: t.x,
  y: t.y,
  lat: t.gps.lat,
  lng: t.gps.lng,
  citizenId: t.citizenId ?? null,
  submittedAt: t.submittedAt,
  times: timesOf(t),
  reason: t.reason,
  rated: t.rated,
  ktv: t.ktv,
  note: t.note,
  imageUrl: t.imageUrl,
  afterImageUrl: t.afterImageUrl,
})

/** Danh sách phản ánh của công dân, lấy trực tiếp từ nguồn dữ liệu thật (phiếu mới nhất lên đầu). */
export const getReports = (): Report[] =>
  [...getTickets()]
    .sort((a, b) => b.submittedAt - a.submittedAt)
    .map(toReport)

export const reports: Report[] = getReports()

/** Both CONFIRMED (awaiting citizen rating) and CLOSED belong under "Đã hoàn tất". */
export const statusTab = (r: Report) =>
  r.raw === 'CONFIRMED' || r.raw === 'CLOSED'
    ? 'Đã hoàn tất'
    : r.status === 'rejected'
      ? 'Bị từ chối'
      : 'Đang xử lý'

/** Compute a real 7-day bucket count series ending today from epoch timestamps. */
export function build7DaySeries(timestamps: number[]): number[] {
  const counts = [0, 0, 0, 0, 0, 0, 0]
  const now = new Date()
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const dayMs = 86_400_000
  for (const ts of timestamps) {
    const diffDays = Math.floor((todayStart + dayMs - 1 - ts) / dayMs)
    if (diffDays >= 0 && diffDays < 7) {
      counts[6 - diffDays] += 1
    }
  }
  return counts
}
