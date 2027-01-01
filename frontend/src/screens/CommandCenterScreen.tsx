'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Construction,
  Copy,
  Droplets,
  FileText,
  Lightbulb,
  Phone,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  TreeDeciduous,
  Truck,
  Users,
  Wrench,
} from 'lucide-react'
import {
  Avatar,
  Button,
  EmptyState,
  HeaderStat,
  IconChip,
  Skeleton,
  StatusPill,
  Toast,
  cn,
  ic,
  type Level,
} from '../components/primitives'
import {
  EvidenceUploadCard,
  IncidentListItem,
  InputField,
  MapBentoViewport,
} from '../components/data'
import { DispatcherRail } from '../components/nav'
import {
  KIND_TO_CATEGORY,
  UI_PRIO_TO_API,
  agoText,
  distanceM,
  getTickets,
  isInitialBackendSyncDone,
  remainingSec,
  resetTickets,
  upsertBackendIncident,
  useTicketVersion,
  type Kind,
  type Ticket as DataTicket,
} from '../data/tickets'
import {
  apiAssignIncident,
  apiGetIncidentDetail,
  apiGetIncidentTrust,
  apiListCategories,
  apiListDepartments,
  apiListUsers,
  apiMergeDuplicate,
  apiTriageIncident,
  apiUpdateIncidentStatus,
  getStoredUser,
  type ApiCategoryOut,
  type ApiDepartmentOut,
  type ApiIncidentDetailOut,
  type ApiIncidentTrustOut,
  type ApiUserOut,
} from '../lib/backend-api'

type QueueTicket = {
  id: string
  title: string
  address: string
  kind: Kind
  level: Level
  time: string
  x: number
  y: number
  remaining: number
  extra: number
  badPhoto?: boolean
  _t: DataTicket
}

const SLA_HOURS: Record<string, number> = { urgent: 4, high: 12, normal: 24, low: 48 }
const rank: Record<string, number> = { urgent: 0, high: 1, normal: 2, low: 3 }
const levels: Level[] = ['urgent', 'high', 'normal', 'low']
const kinds: Kind[] = ['flood', 'road', 'tree', 'trash', 'light']
const kindLabel: Record<Kind, string> = {
  flood: 'Ngập úng',
  road: 'Đường',
  tree: 'Cây đổ',
  trash: 'Rác',
  light: 'Đèn',
}
const kindIcon = {
  flood: Droplets,
  road: Construction,
  tree: TreeDeciduous,
  trash: Trash2,
  light: Lightbulb,
}
const DEFAULT_DEPT_BY_KIND: Record<Kind, string> = {
  flood: 'CTN_DN',
  road: 'SGTVT_DN',
  tree: 'CCX_DN',
  trash: 'CMT_DN',
  light: 'CCS_DN',
}

const queueTickets = (): QueueTicket[] =>
  getTickets()
    .filter((t) => t.status === 'SUBMITTED' || t.status === 'TRIAGED')
    .map((t) => ({
      id: t.id,
      title: t.title,
      address: t.address,
      kind: t.kind,
      level: t.priority,
      time: agoText(t.submittedAt),
      x: t.x,
      y: t.y,
      remaining: remainingSec(t),
      extra: t.supporters,
      badPhoto: t.badPhoto,
      _t: t,
    }))

const fmt = (s: number) => {
  const a = Math.abs(s)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${s < 0 ? 'Trễ ' : ''}${p(Math.floor(a / 3600))}:${p(Math.floor((a % 3600) / 60))}:${p(a % 60)}`
}

const meters = (a: QueueTicket, b: QueueTicket) => Math.round(distanceM(a._t.gps, b._t.gps))

const shortAddress = (t: QueueTicket) => t.address || t._t.district || 'Đà Nẵng'

function SlaStrip({ remaining, level, selected }: { remaining: number; level: Level; selected: boolean }) {
  const total = (SLA_HOURS[level] ?? 24) * 3600
  const ratio = Math.max(0, Math.min(1, remaining / total))
  const late = remaining < 0
  const crit = late || remaining < 1800 || ratio < 0.1
  return (
    <div className="flex items-center gap-3 px-3 pb-3">
      <span
        className={cn(
          'inline-flex h-6 shrink-0 items-center gap-1 rounded-full px-3 text-[12px] font-semibold tabular-nums',
          crit && 'animate-pulse',
          selected ? 'bg-white text-ink' : 'bg-card text-ink',
        )}
      >
        <Clock size={12} {...ic} />
        {fmt(remaining)}
      </span>
      <span className={cn('h-1.5 flex-1 overflow-hidden rounded-full', selected ? 'bg-white/20' : 'bg-card')}>
        <span
          className={cn('block h-full rounded-full transition-all duration-1000', selected ? 'bg-white' : 'bg-ink')}
          style={{ width: `${late ? 100 : ratio * 100}%` }}
        />
      </span>
    </div>
  )
}

export default function CommandCenterScreen() {
  const version = useTicketVersion()
  const booting = version === 0 && !isInitialBackendSyncDone()
  const [departments, setDepartments] = useState<ApiDepartmentOut[]>([])
  const [categories, setCategories] = useState<ApiCategoryOut[]>([])
  const [technicians, setTechnicians] = useState<ApiUserOut[]>([])
  const [removed, setRemoved] = useState<string[]>([])
  const [extras, setExtras] = useState<Record<string, number>>({})
  const [tick, setTick] = useState(0)
  const [sel, setSel] = useState<string>('')
  const [leaving, setLeaving] = useState<string[]>([])
  const [actionBusy, setActionBusy] = useState(false)
  const [rejectOpen, setRejectOpen] = useState(false)
  const [rejectReason, setRejectReason] = useState('')
  const [edits, setEdits] = useState<
    Record<string, { kind?: Kind; level?: Level; deptId?: string; techId?: string }>
  >({})
  const [fixed, setFixed] = useState<string[]>([])
  const [detailState, setDetailState] = useState<{ id: string; detail: ApiIncidentDetailOut } | null>(null)
  const [trust, setTrust] = useState<ApiIncidentTrustOut | null>(null)
  const [trustLoading, setTrustLoading] = useState(false)
  const [toast, setToast] = useState<null | { kind: 'success' | 'error' | 'info'; text: string }>(null)
  const timer = useRef<number | undefined>(undefined)

  const currentUserName = getStoredUser()?.full_name || 'Điều phối viên IOC'

  useEffect(() => {
    const t = setInterval(() => setTick((n) => n + 1), 1000)
    return () => clearInterval(t)
  }, [])

  useEffect(() => {
    let active = true
    Promise.all([
      apiListDepartments().catch(() => [] as ApiDepartmentOut[]),
      apiListCategories().catch(() => [] as ApiCategoryOut[]),
      apiListUsers({ role: 'TECHNICIAN', page: 1, page_size: 100 })
        .then((r) => r.items.filter((u) => !u.is_locked))
        .catch(() => [] as ApiUserOut[]),
    ]).then(([depts, cats, techs]) => {
      if (!active) return
      setDepartments(depts)
      setCategories(cats)
      setTechnicians(techs)
    })
    return () => {
      active = false
    }
  }, [])

  const show = (kind: 'success' | 'error' | 'info', text: string) => {
    setToast({ kind, text })
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setToast(null), 2600)
  }

  const live = useMemo(() => {
    void version
    void tick
    return queueTickets()
      .filter((t) => !removed.includes(t.id))
      .map((t) => ({
        ...t,
        kind: edits[t.id]?.kind ?? t.kind,
        level: edits[t.id]?.level ?? t.level,
        extra: t.extra + (extras[t.id] ?? 0),
      }))
  }, [version, removed, extras, edits, tick])

  const queue = useMemo(
    () =>
      [...live].sort(
        (a, b) =>
          Number(b._t.status === 'SUBMITTED') - Number(a._t.status === 'SUBMITTED') ||
          b._t.submittedAt - a._t.submittedAt ||
          rank[a.level] - rank[b.level] ||
          a.remaining - b.remaining,
      ),
    [live],
  )
  const active = queue.filter((t) => !leaving.includes(t.id))
  const cur = active.find((t) => t.id === sel) ?? active[0]
  const curId = cur?.id

  useEffect(() => {
    if (!curId) return
    let activeReq = true
    queueMicrotask(() => {
      if (activeReq) setTrustLoading(true)
    })
    apiGetIncidentTrust(curId)
      .then((res) => {
        if (activeReq) setTrust(res)
      })
      .catch(() => {
        if (activeReq) setTrust(null)
      })
      .finally(() => {
        if (activeReq) setTrustLoading(false)
      })
    apiGetIncidentDetail(curId)
      .then((res) => {
        if (activeReq) setDetailState({ id: curId, detail: res })
      })
      .catch(() => {
        if (activeReq) setDetailState((prev) => (prev?.id === curId ? null : prev))
      })
    return () => {
      activeReq = false
    }
  }, [curId])

  const activeDetail = cur && detailState?.id === cur.id ? detailState.detail : null

  const selectedDept = (() => {
    if (!cur) return undefined
    const editedDeptId = edits[cur.id]?.deptId
    if (editedDeptId) {
      const found = departments.find((d) => d.id === editedDeptId)
      if (found) return found
    }
    if (cur._t.assignedDepartmentId) {
      const found = departments.find((d) => d.id === cur._t.assignedDepartmentId)
      if (found) return found
    }
    const defaultCode = DEFAULT_DEPT_BY_KIND[cur.kind]
    return departments.find((d) => d.code === defaultCode) ?? departments[0]
  })()

  const deptTechs = selectedDept
    ? [...technicians]
        .filter((u) => u.department_id === selectedDept.id)
        .sort((a, b) => Number(Boolean(b.is_on_shift)) - Number(Boolean(a.is_on_shift)))
    : []

  const selectedTechId = (() => {
    if (!cur) return ''
    const edited = edits[cur.id]?.techId
    if (edited !== undefined) return edited
    return deptTechs.find((u) => u.is_on_shift)?.id ?? ''
  })()

  const dup = cur ? active.find((t) => t.id !== cur.id && meters(cur, t) <= 50) : undefined
  const soon = active.filter((t) => t.remaining < 1800).length
  const others = cur ? active.filter((t) => t.id !== cur.id) : []
  const dupIdx = dup ? others.findIndex((o) => o.id === dup.id) : -1

  const remove = (id: string, then: () => void) => {
    setLeaving((l) => [...l, id])
    setTimeout(() => {
      then()
      setLeaving((l) => l.filter((x) => x !== id))
    }, 400)
  }

  const nextAfter = (id: string) => {
    const rest = active.filter((t) => t.id !== id)
    setSel(rest[0]?.id ?? '')
    setRejectOpen(false)
    setRejectReason('')
  }

  const approve = async () => {
    if (!cur || actionBusy) return
    if (!selectedDept) {
      show('error', 'Chưa tải được danh sách đơn vị xử lý')
      return
    }
    const catCode = KIND_TO_CATEGORY[cur.kind] ?? 'ROAD_DAMAGE'
    const catObj = categories.find((c) => c.code === catCode) ?? categories[0]
    if (!catObj) {
      show('error', 'Chưa tải được danh mục sự cố')
      return
    }
    const prio = cur.level === 'done' ? 'NORMAL' : (UI_PRIO_TO_API[cur.level] ?? 'NORMAL')
    setActionBusy(true)
    try {
      const triaged = await apiTriageIncident(cur.id, {
        category_id: catObj.id,
        priority: prio,
        assigned_department_id: selectedDept.id,
        note: `Điều phối viên IOC phân loại và chọn đơn vị ${selectedDept.name}`,
      })
      upsertBackendIncident(triaged)
      const assigned = await apiAssignIncident(cur.id, {
        assigned_department_id: selectedDept.id,
        assigned_technician_id: selectedTechId || undefined,
        note: `Giao việc cho ${selectedDept.name}`,
      })
      upsertBackendIncident(assigned)
      const id = cur.id
      nextAfter(id)
      remove(id, () => setRemoved((l) => [...l, id]))
      show('success', `Đã giao việc cho ${selectedDept.name}`)
    } catch (err) {
      show('error', err instanceof Error ? err.message : 'Không thể giao việc lúc này')
    } finally {
      setActionBusy(false)
    }
  }

  const reject = async () => {
    if (!cur || actionBusy) return
    const reason = rejectReason.trim()
    if (reason.length < 5) {
      show('error', 'Vui lòng nhập lý do từ chối (tối thiểu 5 ký tự)')
      return
    }
    setActionBusy(true)
    try {
      const updated = await apiUpdateIncidentStatus(cur.id, {
        to_status: 'REJECTED',
        note: reason,
      })
      upsertBackendIncident(updated)
      const id = cur.id
      nextAfter(id)
      remove(id, () => setRemoved((l) => [...l, id]))
      show('success', 'Đã từ chối tiếp nhận phản ánh')
    } catch (err) {
      show('error', err instanceof Error ? err.message : 'Không thể từ chối phiếu lúc này')
    } finally {
      setActionBusy(false)
    }
  }

  const merge = async () => {
    if (!cur || !dup || actionBusy) return
    setActionBusy(true)
    const keep = cur.id
    const dupId = dup.id
    try {
      await apiMergeDuplicate(keep, dupId)
      remove(dupId, () => setRemoved((l) => [...l, dupId]))
      setExtras((e) => ({ ...e, [keep]: (e[keep] ?? 0) + 1 }))
      show('success', 'Đã gộp phiếu trùng lặp')
    } catch (err) {
      show('error', err instanceof Error ? err.message : 'Không thể gộp phiếu trùng lặp')
    } finally {
      setActionBusy(false)
    }
  }

  const edit = (patch: { kind?: Kind; level?: Level; deptId?: string; techId?: string }) =>
    cur && setEdits((e) => ({ ...e, [cur.id]: { ...e[cur.id], ...patch } }))

  const reload = () => {
    setRemoved([])
    setExtras({})
    setEdits({})
    setFixed([])
    setRejectOpen(false)
    setRejectReason('')
    resetTickets()
  }

  const aiKind = cur?.kind ?? 'flood'
  const TI = kindIcon[aiKind]
  const chip =
    'flex items-center gap-2 rounded-full bg-white/10 p-1 pr-4 text-[14px] font-semibold text-white transition hover:bg-white/20'
  const photoState = !cur
    ? 'empty'
    : booting
      ? 'scanning'
      : cur.badPhoto && !fixed.includes(cur.id)
        ? 'error'
        : 'done'

  return (
    <div className="fixed inset-0 overflow-auto bg-page">
      {toast && (
        <div className="fixed top-6 left-1/2 z-50 -translate-x-1/2 animate-rise">
          <Toast kind={toast.kind} text={toast.text} />
        </div>
      )}
      <div className="mx-auto flex h-dvh min-h-[680px] w-full max-w-[1440px] gap-4 p-4">
        <div className="shrink-0"><DispatcherRail /></div>

        <div className="flex min-w-0 flex-1 flex-col gap-4">
          <header className="flex items-center justify-between">
            <div className="animate-rise">
              <h1 className="text-[24px] font-bold">Bàn tác chiến</h1>
              <p className="mt-1 text-[12px] text-muted">Duyệt, ghép, giao việc</p>
            </div>
            <div className="flex items-center gap-4">
              <HeaderStat dark title="Chờ duyệt" value={active.length} icon={Users} />
              <HeaderStat title="Sắp trễ" value={soon} icon={AlertTriangle} tone="urgent" />
              <a
                href="/dispatcher/field-units"
                className="inline-flex h-12 items-center gap-2 rounded-full bg-card px-5 text-[14px] font-semibold shadow-card transition hover:bg-surface active:scale-95"
              >
                <Truck size={16} {...ic} />
                Điều động đội
              </a>
              <a href="/profile" aria-label="Hồ sơ">
                <Avatar name={currentUserName} size={48} online />
              </a>
            </div>
          </header>

          <div className="flex min-h-0 flex-1 gap-4">
            {/* Cột 1: hàng đợi */}
            <section className="flex w-[400px] shrink-0 flex-col rounded-card bg-card p-4 shadow-card">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-[16px] font-semibold">Hàng đợi</h2>
                <span className="inline-flex h-6 items-center rounded-full bg-surface px-3 text-[12px] font-semibold tabular-nums">
                  {active.length}
                </span>
              </div>
              <div className="-mr-2 flex-1 overflow-y-auto pr-2">
                {booting && [0, 1, 2, 3].map((i) => <Skeleton key={i} className="mb-3 h-[116px]" />)}
                {!booting && active.length === 0 && leaving.length === 0 && (
                  <div className="flex h-full flex-col items-center justify-center gap-2">
                    <EmptyState icon={CheckCircle2} tone="done" text="Hàng đợi trống" />
                    <Button variant="subtle" onClick={reload}>Nạp lại</Button>
                  </div>
                )}
                {!booting &&
                  queue.map((t) => {
                    const out = leaving.includes(t.id)
                    const isSel = cur?.id === t.id
                    return (
                      <div
                        key={t.id}
                        className={cn(
                          'overflow-hidden transition-all duration-500 ease-in',
                          out ? 'max-h-0 translate-x-24 opacity-0' : 'mb-3 max-h-[140px]',
                        )}
                      >
                        <div
                          role="button"
                          onClick={() => {
                            setSel(t.id)
                            setRejectOpen(false)
                            setRejectReason('')
                          }}
                          className={cn(
                            'animate-rise cursor-pointer rounded-card transition',
                            isSel ? 'bg-ink' : 'bg-surface',
                          )}
                        >
                          <IncidentListItem
                            kind={t.kind}
                            imageUrl={t._t.imageUrl}
                            title={t.title}
                            address={shortAddress(t)}
                            time={t.time}
                            level={t.level}
                            status={isSel ? 'selected' : 'default'}
                          />
                          <SlaStrip remaining={t.remaining} level={t.level} selected={isSel} />
                        </div>
                      </div>
                    )
                  })}
              </div>
            </section>

            {/* Cột 2: bản đồ */}
            <section className="relative min-w-0 flex-1 overflow-hidden rounded-card shadow-card">
              <MapBentoViewport
                fill
                detailed
                controls="bottom"
                state={!cur && !booting ? 'empty' : booting ? 'loading' : 'normal'}
                pins={others.map((o) => ({
                  x: o.x,
                  y: o.y,
                  lat: o._t.gps.lat,
                  lng: o._t.gps.lng,
                  level: o.level,
                }))}
                selectedPin={dupIdx >= 0 ? dupIdx : undefined}
                onPinClick={(i) => setSel(others[i].id)}
                userPin={
                  cur
                    ? {
                        x: cur.x,
                        y: cur.y,
                        lat: cur._t.gps.lat,
                        lng: cur._t.gps.lng,
                        level: cur.level,
                        radius: 38,
                      }
                    : undefined
                }
              />
              {cur && (
                <div className="absolute top-4 left-4 z-10 flex items-center gap-3 rounded-full bg-card p-1 pr-2 shadow-card">
                  <IconChip icon={Wrench} tone="ink" size={32} />
                  <span className="max-w-[300px] truncate text-[14px] font-semibold">
                    {shortAddress(cur)}
                  </span>
                  <span
                    key={cur.extra}
                    className="animate-rise inline-flex h-6 items-center gap-1 rounded-full bg-surface px-3 text-[12px] font-semibold tabular-nums"
                  >
                    <Users size={12} {...ic} />+{cur.extra}
                  </span>
                </div>
              )}
              {cur && dup && (
                <div
                  key={dup.id}
                  className="absolute right-4 bottom-4 left-4 z-10 max-w-[460px] animate-rise rounded-card bg-card p-4 shadow-card ring-1 ring-high"
                >
                  <div className="mb-3 flex items-center gap-3">
                    <IconChip icon={AlertTriangle} tone="high" />
                    <h2 className="text-[16px] font-semibold">Trùng lặp {meters(cur, dup)}m</h2>
                  </div>
                  <IncidentListItem
                    kind={dup.kind}
                    title={dup.title}
                    address={shortAddress(dup)}
                    time={dup.time}
                    level={dup.level}
                  />
                  <div className="mt-3">
                    <Button loading={actionBusy} onClick={() => void merge()}>
                      Gộp phiếu
                    </Button>
                  </div>
                </div>
              )}
            </section>

            {/* Cột 3: kiểm duyệt */}
            <div className="flex min-h-0 w-[400px] shrink-0 flex-col gap-3">
              {!cur && !booting ? (
                <section className="flex flex-1 items-center justify-center rounded-card bg-card p-6 shadow-card">
                  <EmptyState icon={CheckCircle2} tone="done" text="Đã xử lý hết" />
                </section>
              ) : (
                <>
                  <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
                    <section className="shrink-0 rounded-card bg-card p-2 shadow-card">
                      <EvidenceUploadCard
                        state={photoState}
                        imageUrl={cur?._t.imageUrl}
                        height={184}
                        onChoose={
                          cur?.badPhoto ? () => cur && setFixed((f) => [...f, cur.id]) : undefined
                        }
                      />
                    </section>

                    <section
                      className="relative shrink-0 overflow-hidden rounded-card p-5 text-white shadow-card transition hover:-translate-y-0.5"
                    style={{
                      background:
                        'radial-gradient(120% 140% at 100% 100%, rgba(229,37,27,0.6) 0%, rgba(229,37,27,0) 60%), #111111',
                    }}
                  >
                    <div className="mb-3 flex items-center justify-between">
                      <h2 className="text-[16px] font-semibold">AI gợi ý & Điều phối</h2>
                      <IconChip icon={Sparkles} size={32} />
                    </div>
                    {booting || !cur ? (
                      <div className="flex flex-wrap gap-2">
                        <Skeleton dark className="h-10 w-28 rounded-full" />
                        <Skeleton dark className="h-10 w-24 rounded-full" />
                      </div>
                    ) : (
                      <div key={cur.id} className="animate-rise space-y-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            title="Đổi loại"
                            onClick={() =>
                              edit({ kind: kinds[(kinds.indexOf(cur.kind) + 1) % kinds.length] })
                            }
                            className={chip}
                          >
                            <IconChip icon={TI} size={32} />
                            {kindLabel[cur.kind]}
                          </button>
                          <button
                            title="Đổi mức"
                            onClick={() =>
                              edit({
                                level: levels[(levels.indexOf(cur.level) + 1) % levels.length],
                              })
                            }
                            className="transition active:scale-95"
                          >
                            <StatusPill level={cur.level} />
                          </button>
                        </div>
                        <div className="space-y-1">
                          <label className="text-[11px] font-medium text-white/70">
                            Đơn vị xử lý
                          </label>
                          <select
                            value={selectedDept?.id ?? ''}
                            onChange={(e) => edit({ deptId: e.target.value, techId: '' })}
                            className="h-10 w-full rounded-full bg-white px-4 text-[13px] font-semibold text-ink outline-none"
                          >
                            {departments.map((d) => (
                              <option key={d.id} value={d.id}>
                                {d.name}
                              </option>
                            ))}
                          </select>
                        </div>
                        {deptTechs.length > 0 && (
                          <div className="space-y-1">
                            <label className="text-[11px] font-medium text-white/70">
                              Kỹ thuật viên phụ trách (tùy chọn)
                            </label>
                            <select
                              value={selectedTechId}
                              onChange={(e) => edit({ techId: e.target.value })}
                              className="h-10 w-full rounded-full bg-white px-4 text-[13px] font-semibold text-ink outline-none"
                            >
                              <option value="">Giao về hàng đợi đơn vị (không chỉ định KTV)</option>
                              {deptTechs.map((tech) => (
                                <option key={tech.id} value={tech.id} disabled={!tech.is_on_shift}>
                                  {tech.full_name} {tech.is_on_shift ? '(Đang trực)' : '(Nghỉ ca — không thể chỉ định)'}
                                </option>
                              ))}
                            </select>
                          </div>
                        )}
                      </div>
                    )}
                  </section>

                  <section className="shrink-0 rounded-card bg-card p-4 shadow-card">
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2 text-[14px] font-semibold">
                        <FileText size={16} {...ic} className="text-ink" />
                        Thông tin phản ánh
                      </span>
                      {cur ? (
                        <span className="rounded-full bg-surface px-2 py-0.5 text-[11px] font-semibold text-muted tabular-nums">
                          {cur.id}
                        </span>
                      ) : (
                        <Skeleton className="h-5 w-24 rounded-full" />
                      )}
                    </div>
                    {booting || !cur ? (
                      <div className="mt-2.5 space-y-2">
                        <Skeleton className="h-4 w-full rounded-full" />
                        <Skeleton className="h-4 w-3/4 rounded-full" />
                      </div>
                    ) : (
                      <>
                        <p className="mt-2.5 text-[13px] leading-relaxed text-ink">
                          {activeDetail?.description || cur.title}
                        </p>
                        <div className="mt-3 flex items-center justify-between gap-2 rounded-tile bg-surface px-3 py-2">
                          <div className="flex min-w-0 items-center gap-2">
                            <Phone size={14} {...ic} className="shrink-0 text-muted" />
                            {activeDetail?.citizen_contact ? (
                              <a
                                href={`tel:${activeDetail.citizen_contact}`}
                                className="truncate text-[13px] font-semibold text-ink tabular-nums hover:underline"
                              >
                                {activeDetail.citizen_contact}
                              </a>
                            ) : (
                              <span className="text-[12px] text-muted">
                                {activeDetail ? 'Không đính kèm số điện thoại' : 'Đang tải thông tin liên hệ…'}
                              </span>
                            )}
                          </div>
                          {activeDetail?.citizen_contact && (
                            <button
                              type="button"
                              onClick={() => {
                                if (!activeDetail.citizen_contact) return
                                void navigator.clipboard
                                  ?.writeText(activeDetail.citizen_contact)
                                  .then(() => show('info', 'Đã sao chép số điện thoại'))
                                  .catch(() => show('error', 'Không thể sao chép số điện thoại'))
                              }}
                              aria-label="Sao chép số điện thoại"
                              className="inline-flex h-7 shrink-0 items-center gap-1 rounded-full bg-card px-2.5 text-[11px] font-semibold text-ink shadow-card transition hover:bg-ink hover:text-white"
                            >
                              <Copy size={12} {...ic} />
                              Chép
                            </button>
                          )}
                        </div>
                      </>
                    )}
                  </section>

                  <section className="shrink-0 rounded-card bg-card p-4 shadow-card">
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2 text-[14px] font-semibold">
                        {trust?.trust_level === 'LOW' ? (
                          <ShieldAlert size={16} {...ic} className="text-urgent" />
                        ) : (
                          <ShieldCheck
                            size={16}
                            {...ic}
                            className={trust?.trust_level === 'MEDIUM' ? 'text-high' : 'text-done'}
                          />
                        )}
                        Độ tin cậy phản ánh
                      </span>
                      {trustLoading ? (
                        <Skeleton className="h-6 w-20 rounded-full" />
                      ) : trust ? (
                        <span
                          className={cn(
                            'inline-flex h-6 items-center rounded-full px-2.5 text-[12px] font-semibold tabular-nums',
                            trust.trust_level === 'HIGH'
                              ? 'bg-done/10 text-done'
                              : trust.trust_level === 'MEDIUM'
                                ? 'bg-high/15 text-high'
                                : 'bg-urgent/10 text-urgent',
                          )}
                        >
                          {trust.trust_level === 'HIGH'
                            ? 'Tin cậy cao'
                            : trust.trust_level === 'MEDIUM'
                              ? 'Cần kiểm tra'
                              : 'Cảnh báo spam'}{' '}
                          · {trust.trust_score}/100
                        </span>
                      ) : (
                        <span className="text-[12px] text-muted">Chưa có dữ liệu</span>
                      )}
                    </div>
                    {trust && (
                      <div className="mt-2.5 space-y-1.5 text-[12px]">
                        <p className="text-muted">
                          Lịch sử người gửi:{' '}
                          <span className="font-semibold text-ink">
                            {trust.reporter_verified_reports}/{trust.reporter_total_reports}
                          </span>{' '}
                          hợp lệ
                          {trust.reporter_rejected_reports > 0 && (
                            <span className="ml-1 font-semibold text-urgent">
                              ({trust.reporter_rejected_reports} bị từ chối)
                            </span>
                          )}
                        </p>
                        {trust.flags.map((flag) => (
                          <p key={flag} className="flex items-start gap-1.5 font-medium text-urgent">
                            <AlertTriangle size={13} {...ic} className="mt-0.5 shrink-0" />
                            <span>{flag}</span>
                          </p>
                        ))}
                        {trust.positives.slice(0, 2).map((pos) => (
                          <p key={pos} className="flex items-start gap-1.5 text-done">
                            <CheckCircle2 size={13} {...ic} className="mt-0.5 shrink-0" />
                            <span>{pos}</span>
                          </p>
                        ))}
                      </div>
                    )}
                  </section>
                  </div>

                  {rejectOpen && (
                    <section className="shrink-0 animate-rise space-y-2 rounded-card bg-card p-3.5 shadow-card ring-1 ring-urgent/40">
                      <InputField
                        kind="textarea"
                        height={64}
                        placeholder="Nhập lý do từ chối tiếp nhận (bắt buộc)…"
                        value={rejectReason}
                        onChange={setRejectReason}
                        disabled={actionBusy}
                      />
                      <div className="flex justify-end gap-2">
                        <Button
                          size="sm"
                          variant="subtle"
                          disabled={actionBusy}
                          onClick={() => {
                            setRejectOpen(false)
                            setRejectReason('')
                          }}
                        >
                          Hủy
                        </Button>
                        <Button
                          size="sm"
                          variant="danger"
                          loading={actionBusy}
                          disabled={actionBusy || rejectReason.trim().length < 5}
                          onClick={() => void reject()}
                        >
                          Xác nhận từ chối
                        </Button>
                      </div>
                    </section>
                  )}

                  <div className="grid shrink-0 grid-cols-2 gap-3">
                    <Button
                      variant="secondary"
                      size="lg"
                      disabled={!cur || booting || actionBusy}
                      onClick={() => setRejectOpen((v) => !v)}
                    >
                      Từ chối tiếp nhận
                    </Button>
                    <Button
                      size="lg"
                      loading={actionBusy}
                      disabled={!cur || booting || actionBusy}
                      onClick={() => void approve()}
                    >
                      Duyệt & Giao việc
                    </Button>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
