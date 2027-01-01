'use client'

import { useEffect, useState } from 'react'
import type { Level } from '../components/primitives'
import { WORK_BASE, agoText, clock, deadlineOf, distanceM, getTickets, gpsDeviation, levelOf, remainingSec, statusLabel, type Gps, type Kind as TKind, type Status, type Ticket } from '../data/tickets'
import { getStoredUser } from '../lib/backend-api'

export type Kind = TKind
export type Task = {
  id: string; title: string; address: string; kind: Kind; level: Level
  remaining: number; distance: string; eta: string; x: number; y: number
  done?: string; assigned: string
  status: Status; statusText: string; finished: boolean; gpsDev: number; hash: string
  startedAt?: string; resolvedAt?: string; gps: Gps; gpsAfter?: Gps
  aiSteps?: string[]; aiMaterials?: string[]; aiSummary?: string; aiHazard?: string; hasAiPlan: boolean
}
const OPEN: Status[] = ['ASSIGNED', 'IN_PROGRESS', 'REOPENED']
const DONE: Status[] = ['RESOLVED', 'CONFIRMED', 'CLOSED']
const toTask = (t: Ticket): Task => {
  const km = distanceM(DEFAULT_TECH_ORIGIN, t.gps) / 1000
  const finished = DONE.includes(t.status)
  const doneAt = t.at.RESOLVED ?? t.at.CONFIRMED ?? t.at.CLOSED
  const hasAiPlan = Boolean((t.aiSteps && t.aiSteps.length > 0) || (t.aiMaterials && t.aiMaterials.length > 0))
  return {
    id: t.id, title: t.title, address: t.address, kind: t.kind, level: levelOf(t), remaining: remainingSec(t),
    distance: `${km.toFixed(1).replace('.', ',')} km`, eta: finished ? '' : `${Math.max(3, Math.round(km * 3.8))} phút`, x: t.x, y: t.y,
    done: finished && doneAt ? `${agoText(doneAt)} trước` : undefined, assigned: t.at.ASSIGNED ? clock(t.at.ASSIGNED) : '--:--',
    status: t.status, statusText: statusLabel[t.status], finished, gpsDev: gpsDeviation(t), hash: t.hash,
    startedAt: t.at.IN_PROGRESS ? clock(t.at.IN_PROGRESS) : undefined, resolvedAt: doneAt ? clock(doneAt) : undefined, gps: t.gps, gpsAfter: t.gpsAfter,
    aiSteps: t.aiSteps, aiMaterials: t.aiMaterials, aiSummary: t.aiSummary, aiHazard: t.aiHazard, hasAiPlan,
  }
}

export function isTaskForCurrentUser(t: Ticket): boolean {
  const user = getStoredUser()
  if (!user || user.role !== 'TECHNICIAN') return true
  if (t.assignedTechnicianId && t.assignedTechnicianId === user.id) return true
  if (user.department_id && t.assignedDepartmentId && t.assignedDepartmentId === user.department_id) return true
  // Safe fallback if a technician account has no department_id or ticket has no assignment IDs
  if (!t.assignedTechnicianId && !t.assignedDepartmentId) return true
  if (!user.department_id) return false
  return false
}

/** Nhiệm vụ của kỹ thuật viên: lọc theo KTV/đơn vị đăng nhập khi có dữ liệu phân công. */
export const getTasks = (): Task[] => {
  const rank = { urgent: 0, high: 1, normal: 2, low: 3 }
  const all = getTickets().filter((t) => [...OPEN, ...DONE].includes(t.status) && isTaskForCurrentUser(t))
  all.sort((a, b) => Number(DONE.includes(a.status)) - Number(DONE.includes(b.status)) || rank[a.priority] - rank[b.priority] || deadlineOf(a) - deadlineOf(b))
  return all.map(toTask)
}
/** Tìm nhiệm vụ theo mã, bất kể trạng thái (dùng cho màn chi tiết và nghiệm thu). */
export const getTask = (id: string): Task | undefined => { const t = getTickets().find((x) => x.id === id); return t ? toTask(t) : undefined }
export const base = WORK_BASE // vị trí đội hiện tại

export function routeTo(t: { x: number; y: number }) {
  const lane = 41
  return [base, { x: base.x, y: lane }, { x: t.x, y: lane }, { x: t.x, y: t.y }]
}

export const fmtClock = (s: number) => {
  const p = (n: number) => String(n).padStart(2, '0')
  const a = Math.max(0, s)
  return `${p(Math.floor(a / 3600))}:${p(Math.floor((a % 3600) / 60))}:${p(a % 60)}`
}

export function useMedia(q: string) {
  const [m, setM] = useState(() => (typeof window !== 'undefined' ? window.matchMedia(q).matches : false))
  useEffect(() => {
    const mq = window.matchMedia(q)
    const f = () => setM(mq.matches)
    mq.addEventListener('change', f)
    return () => mq.removeEventListener('change', f)
  }, [q])
  return m
}

export function useTick() {
  const [n, setN] = useState(0)
  useEffect(() => { const t = setInterval(() => setN((x) => x + 1), 1000); return () => clearInterval(t) }, [])
  return n
}

export const plan: Record<Kind, { materials: string[]; steps: string[] }> = {
  flood: { materials: ['Máy bơm 1', 'Biển báo 2', 'Bao cát 20'], steps: ['Đặt biển cảnh báo', 'Thông cống thoát nước', 'Hút nước đọng'] },
  tree: { materials: ['Cưa máy 1', 'Xe cẩu 1', 'Cọc rào 6'], steps: ['Rào chắn khu vực', 'Cắt nhỏ thân cây', 'Dọn và thu gom'] },
  road: { materials: ['Nhựa nguội 4', 'Máy đầm 1', 'Cọc tiêu 4'], steps: ['Rào chắn làn đường', 'Cắt vá mặt đường', 'Đầm nén hoàn trả'] },
  light: { materials: ['Bóng LED 1', 'Xe thang 1', 'Cáp 10m'], steps: ['Ngắt nguồn điện', 'Thay bóng đèn', 'Kiểm tra tủ điều khiển'] },
  trash: { materials: ['Xe ép rác 1', 'Bao rác 30', 'Chổi quét 2'], steps: ['Thu gom rác tràn', 'Quét dọn vệ sinh', 'Phun khử mùi'] },
}

export const MATERIAL_CATALOG: Record<Kind, string[]> = {
  flood: ['Máy bơm chìm 5HP', 'Bao cát chắn nước (20 bao)', 'Biển cảnh báo ngập', 'Nắp hố ga gang D600', 'Ống xả mềm D100 (10m)'],
  tree: ['Cưa máy cầm tay', 'Xe cẩu thang nâng', 'Cọc rào chắn cảnh báo', 'Dây thừng chằng buộc', 'Xe tải vận chuyển cành'],
  road: ['Nhựa đường nguội (25kg/bao)', 'Đá dăm cấp phối', 'Máy đầm cóc', 'Cọc tiêu phản quang', 'Bình sơn kẻ đường'],
  light: ['Bóng đèn LED 120W', 'Driver nguồn LED', 'Xe nâng gầu cách điện', 'Dây cáp điện Cu/XLPE (10m)', 'Aptomat CB 32A'],
  trash: ['Bao rác công nghiệp 120L', 'Xe ép rác chuyên dụng', 'Dung dịch khử mùi vi sinh', 'Chổi tre & xẻng xúc', 'Găng tay & khẩu trang bảo hộ'],
}

export const DEFAULT_TECH_ORIGIN = {
  lng: 108.165,
  lat: 16.0712,
  label: 'Trạm đội trực Đà Nẵng',
}

export type TechStepItem = { text: string; done: boolean }
export type TechMaterialItem = { text: string; checked: boolean }
export type TechAuditPlan = {
  steps: TechStepItem[]
  materials: TechMaterialItem[]
  editedByTech: boolean
  updatedAt: number
}

const AUDIT_STORAGE_KEY = 'urbana.tech_audit.v1'

function readAuditMap(): Record<string, TechAuditPlan> {
  if (typeof window === 'undefined') return {}
  try {
    const raw = localStorage.getItem(AUDIT_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      ? (parsed as Record<string, TechAuditPlan>)
      : {}
  } catch {
    return {}
  }
}

export function buildDefaultAuditPlan(steps: string[], materials: string[]): TechAuditPlan {
  return {
    steps: steps.map((text) => ({ text, done: false })),
    materials: materials.map((text) => ({ text, checked: true })),
    editedByTech: false,
    updatedAt: Date.now(),
  }
}

export function loadTechAudit(taskId: string, fallbackSteps: string[], fallbackMaterials: string[]): TechAuditPlan {
  const map = readAuditMap()
  const existing = map[taskId]
  if (existing && Array.isArray(existing.steps) && Array.isArray(existing.materials)) {
    const steps = existing.steps.filter(
      (s): s is TechStepItem => Boolean(s) && typeof s.text === 'string' && typeof s.done === 'boolean',
    )
    const materials = existing.materials.filter(
      (m): m is TechMaterialItem => Boolean(m) && typeof m.text === 'string' && typeof m.checked === 'boolean',
    )
    return {
      steps,
      materials,
      editedByTech: Boolean(existing.editedByTech),
      updatedAt: typeof existing.updatedAt === 'number' ? existing.updatedAt : Date.now(),
    }
  }
  return buildDefaultAuditPlan(fallbackSteps, fallbackMaterials)
}

export function saveTechAudit(taskId: string, audit: TechAuditPlan): void {
  if (typeof window === 'undefined') return
  const map = readAuditMap()
  map[taskId] = { ...audit, updatedAt: Date.now() }
  try {
    localStorage.setItem(AUDIT_STORAGE_KEY, JSON.stringify(map))
  } catch {
    // ignore storage quota errors
  }
}

export type OsrmRouteResult = {
  points: { x: number; y: number; lng: number; lat: number }[]
  distanceKm: number
  durationMin: number
  isLiveRoad: boolean
}

function haversineKm(a: { lng: number; lat: number }, b: { lng: number; lat: number }): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180
  const R = 6371
  const dLat = toRad(b.lat - a.lat)
  const dLng = toRad(b.lng - a.lng)
  const s =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2
  return 2 * R * Math.atan2(Math.sqrt(s), Math.sqrt(1 - s))
}

const OSRM_ROUTE_CACHE = new Map<string, OsrmRouteResult>()

async function queryOsrm(
  from: { lng: number; lat: number },
  to: { lng: number; lat: number },
  overview: 'full' | 'simplified',
  fallback: OsrmRouteResult,
): Promise<OsrmRouteResult | null> {
  const ctrl = new AbortController()
  const timer = window.setTimeout(() => ctrl.abort(), 8000)
  try {
    const url = `https://router.project-osrm.org/route/v1/driving/${from.lng.toFixed(6)},${from.lat.toFixed(6)};${to.lng.toFixed(6)},${to.lat.toFixed(6)}?overview=${overview}&geometries=geojson`
    const res = await fetch(url, { signal: ctrl.signal })
    if (!res.ok) return null
    const data = (await res.json()) as {
      routes?: Array<{
        distance?: number
        duration?: number
        geometry?: { coordinates?: Array<[number, number]> }
      }>
    }
    const route = data.routes?.[0]
    const coords = route?.geometry?.coordinates
    if (coords && coords.length >= 2) {
      const distanceKm = route.distance ? +(route.distance / 1000).toFixed(1) : fallback.distanceKm
      const durationMin = route.duration ? Math.max(2, Math.round(route.duration / 60)) : fallback.durationMin
      return {
        points: coords.map(([lng, lat]) => ({ x: 0, y: 0, lng, lat })),
        distanceKm,
        durationMin,
        isLiveRoad: true,
      }
    }
  } catch {
    return null
  } finally {
    window.clearTimeout(timer)
  }
  return null
}

export async function fetchOsrmRoute(
  from: { lng: number; lat: number },
  to: { lng: number; lat: number },
): Promise<OsrmRouteResult> {
  const directKm = haversineKm(from, to)
  const fallback: OsrmRouteResult = {
    points: [
      { x: 0, y: 0, lng: from.lng, lat: from.lat },
      { x: 0, y: 0, lng: to.lng, lat: to.lat },
    ],
    distanceKm: +directKm.toFixed(1),
    durationMin: Math.max(3, Math.round(directKm * 3.5)),
    isLiveRoad: false,
  }
  if (typeof window === 'undefined') return fallback

  const cacheKey = `${from.lng.toFixed(4)},${from.lat.toFixed(4)}->${to.lng.toFixed(4)},${to.lat.toFixed(4)}`
  const cached = OSRM_ROUTE_CACHE.get(cacheKey)
  if (cached) return cached

  const fullRoute = await queryOsrm(from, to, 'full', fallback)
  if (fullRoute) {
    OSRM_ROUTE_CACHE.set(cacheKey, fullRoute)
    return fullRoute
  }

  const simplifiedRoute = await queryOsrm(from, to, 'simplified', fallback)
  if (simplifiedRoute) {
    OSRM_ROUTE_CACHE.set(cacheKey, simplifiedRoute)
    return simplifiedRoute
  }

  return fallback
}
