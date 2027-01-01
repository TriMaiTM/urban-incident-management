'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, Check, Clock, ExternalLink, Navigation, Play, Plus, RotateCcw, Sparkles, Trash2, Wrench } from 'lucide-react'
import { Button, EmptyState, ErrorState, IconChip, Skeleton, StatusPill, Toast, cn, ic } from '../components/primitives'
import { EvidenceUploadCard, MapBentoViewport, Timeline } from '../components/data'
import { TechnicianNav } from '../components/nav'
import {
  DEFAULT_TECH_ORIGIN,
  MATERIAL_CATALOG,
  buildDefaultAuditPlan,
  fetchOsrmRoute,
  fmtClock,
  getTask,
  loadTechAudit,
  plan,
  routeTo,
  saveTechAudit,
  useMedia,
  type OsrmRouteResult,
  type TechAuditPlan,
} from './technicianData'
import { getTicket, hydrateTicketDetail, upsertBackendIncident, useTicketVersion } from '../data/tickets'
import { apiGetMe, apiUpdateIncidentStatus, apiUpdateShift, getStoredUser } from '../lib/backend-api'

function LiveClockBadge({ initialRemaining, frozen }: { initialRemaining: number; frozen?: boolean }) {
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    if (frozen) return
    const t = setInterval(() => setElapsed((n) => n + 1), 1000)
    return () => clearInterval(t)
  }, [frozen])
  return (
    <span className="inline-flex h-6 items-center gap-1 rounded-full bg-surface px-3 text-[12px] font-semibold tabular-nums">
      <Clock size={12} {...ic} />{fmtClock(Math.max(0, initialRemaining - elapsed))}
    </span>
  )
}

export default function TaskDetailScreen({ id }: { id: string }) {
  const desktop = useMedia('(min-width: 768px)')
  const version = useTicketVersion()
  const task = useMemo(() => {
    void version
    return getTask(id)
  }, [id, version])
  const tk = getTicket(id)
  const [loading, setLoading] = useState(true)
  const [toast, setToast] = useState<null | { kind: 'success' | 'error' | 'info'; text: string }>(null)
  const [actionBusy, setActionBusy] = useState(false)
  const [onShift, setOnShift] = useState(() => Boolean(getStoredUser()?.is_on_shift))
  const [shiftBusy, setShiftBusy] = useState(false)
  const [returnOpen, setReturnOpen] = useState(false)
  const [returnReason, setReturnReason] = useState('')
  const p = plan[task?.kind ?? 'road']
  const defaultSteps = task?.aiSteps ?? p.steps
  const defaultMaterials = task?.aiMaterials ?? p.materials
  const [audit, setAudit] = useState<TechAuditPlan>(() =>
    loadTechAudit(id, defaultSteps, defaultMaterials),
  )
  const auditRef = useRef(audit)
  useEffect(() => {
    auditRef.current = audit
  }, [audit])
  const [newStepText, setNewStepText] = useState('')
  const [newMaterialText, setNewMaterialText] = useState('')
  const [origin, setOrigin] = useState(DEFAULT_TECH_ORIGIN)
  const [liveRoute, setLiveRoute] = useState<OsrmRouteResult | null>(null)

  useEffect(() => {
    const t = setTimeout(() => setLoading(false), 600)
    return () => clearTimeout(t)
  }, [])

  useEffect(() => {
    let active = true
    apiGetMe()
      .then((me) => {
        if (active) setOnShift(Boolean(me.is_on_shift))
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    let active = true
    void hydrateTicketDetail(id).then((hydrated) => {
      if (!active || !hydrated || auditRef.current.editedByTech) return
      const tp = plan[hydrated.kind]
      const steps = hydrated.aiSteps ?? tp.steps
      const mats = hydrated.aiMaterials ?? tp.materials
      const refreshed = buildDefaultAuditPlan(steps, mats)
      setAudit(refreshed)
      saveTechAudit(id, refreshed)
    })
    return () => {
      active = false
    }
  }, [id])

  useEffect(() => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) return
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const { latitude, longitude } = pos.coords
        if (latitude >= 15.9 && latitude <= 16.3 && longitude >= 107.8 && longitude <= 108.4) {
          setOrigin({
            lng: +longitude.toFixed(6),
            lat: +latitude.toFixed(6),
            label: 'Vị trí KTV (GPS)',
          })
        }
      },
      () => {},
      { enableHighAccuracy: true, timeout: 4500, maximumAge: 60000 },
    )
  }, [])

  const taskLat = task?.gps.lat
  const taskLng = task?.gps.lng
  useEffect(() => {
    if (taskLat === undefined || taskLng === undefined) return
    let active = true
    void fetchOsrmRoute({ lng: origin.lng, lat: origin.lat }, { lng: taskLng, lat: taskLat }).then(
      (res) => {
        if (active) setLiveRoute(res)
      },
    )
    return () => {
      active = false
    }
  }, [origin.lng, origin.lat, taskLat, taskLng])

  const routePoints = useMemo(() => {
    if (liveRoute?.points) return liveRoute.points
    if (task) return routeTo({ x: task.x, y: task.y })
    return undefined
  }, [liveRoute, task])

  const routeMarkers = useMemo(() => {
    if (!task) return undefined
    return {
      origin,
      destination: { lng: task.gps.lng, lat: task.gps.lat, label: 'Điểm cuối · Hiện trường' },
    }
  }, [origin, task])

  const userPin = useMemo(() => {
    if (!task) return undefined
    return { x: task.x, y: task.y, lng: task.gps.lng, lat: task.gps.lat, level: task.level, radius: 34 }
  }, [task])

  const back = () => { window.location.href = '/technician/tasks' }

  if (!task)
    return (
      <div className="flex min-h-screen items-center justify-center bg-page p-4">
        <div className="rounded-card bg-card p-8 text-center shadow-card">
          <ErrorState text="Không tìm thấy nhiệm vụ" />
          <Button onClick={back}>Về danh sách</Button>
        </div>
      </div>
    )

  const arrived = task.startedAt ?? null
  const started = task.status === 'IN_PROGRESS'
  const canReturn = ['ASSIGNED', 'IN_PROGRESS', 'REOPENED'].includes(task.status)
  const showToast = (kind: 'success' | 'error' | 'info', text: string) => {
    setToast({ kind, text })
    setTimeout(() => setToast(null), 2800)
  }
  const enableShiftNow = async () => {
    if (shiftBusy) return
    setShiftBusy(true)
    try {
      const updated = await apiUpdateShift(true)
      setOnShift(Boolean(updated.is_on_shift))
      showToast('success', 'Đã bật ca trực. Bạn có thể bắt đầu xử lý ngay.')
    } catch (err) {
      showToast('error', err instanceof Error ? err.message : 'Không thể bật ca trực lúc này.')
    } finally {
      setShiftBusy(false)
    }
  }
  const start = async () => {
    if (actionBusy || !onShift) return
    setActionBusy(true)
    try {
      const updated = await apiUpdateIncidentStatus(task.id, {
        to_status: 'IN_PROGRESS',
        note: 'Kỹ thuật viên đã có mặt tại hiện trường và bắt đầu xử lý',
      })
      upsertBackendIncident(updated)
      showToast('success', 'Đã ghi nhận có mặt và bắt đầu xử lý')
    } catch (err) {
      showToast('error', err instanceof Error ? err.message : 'Không thể bắt đầu xử lý phiếu.')
    } finally {
      setActionBusy(false)
    }
  }
  const returnToIoc = async () => {
    const clean = returnReason.trim()
    if (clean.length < 5 || actionBusy) {
      showToast('error', 'Nhập lý do trả phiếu tối thiểu 5 ký tự')
      return
    }
    setActionBusy(true)
    try {
      await apiUpdateIncidentStatus(task.id, {
        to_status: 'TRIAGED',
        note: clean,
      })
      showToast('info', 'Đã trả phiếu về IOC để điều phối lại')
      window.location.href = '/technician/tasks'
    } catch (err) {
      showToast('error', err instanceof Error ? err.message : 'Không thể trả phiếu về IOC.')
    } finally {
      setActionBusy(false)
    }
  }

  const commitAudit = (next: TechAuditPlan) => {
    const stamped = { ...next, editedByTech: true }
    auditRef.current = stamped
    setAudit(stamped)
    saveTechAudit(task.id, stamped)
  }
  const toggleMaterial = (idx: number) => {
    commitAudit({
      ...audit,
      materials: audit.materials.map((m, i) => (i === idx ? { ...m, checked: !m.checked } : m)),
    })
  }
  const updateMaterialText = (idx: number, text: string) => {
    commitAudit({
      ...audit,
      materials: audit.materials.map((m, i) => (i === idx ? { ...m, text } : m)),
    })
  }
  const removeMaterial = (idx: number) => {
    commitAudit({
      ...audit,
      materials: audit.materials.filter((_, i) => i !== idx),
    })
  }
  const addMaterial = () => {
    const clean = newMaterialText.trim()
    if (!clean) return
    commitAudit({
      ...audit,
      materials: [...audit.materials, { text: clean, checked: true }],
    })
    setNewMaterialText('')
  }
  const toggleStepDone = (idx: number) => {
    commitAudit({
      ...audit,
      steps: audit.steps.map((s, i) => (i === idx ? { ...s, done: !s.done } : s)),
    })
  }
  const updateStepText = (idx: number, text: string) => {
    commitAudit({
      ...audit,
      steps: audit.steps.map((s, i) => (i === idx ? { ...s, text } : s)),
    })
  }
  const removeStep = (idx: number) => {
    commitAudit({
      ...audit,
      steps: audit.steps.filter((_, i) => i !== idx),
    })
  }
  const addStep = () => {
    const clean = newStepText.trim()
    if (!clean) return
    commitAudit({
      ...audit,
      steps: [...audit.steps, { text: clean, done: false }],
    })
    setNewStepText('')
  }
  const resetAudit = () => {
    const fresh = buildDefaultAuditPlan(task.aiSteps ?? p.steps, task.aiMaterials ?? p.materials)
    auditRef.current = fresh
    setAudit(fresh)
    saveTechAudit(task.id, fresh)
  }

  const sourceBadge = audit.editedByTech
    ? 'Đã hiệu chỉnh tay'
    : task.hasAiPlan
      ? 'Từ AI Vision'
      : 'Quy chuẩn mặc định'
  const distanceLabel = liveRoute
    ? `${liveRoute.distanceKm.toFixed(1).replace('.', ',')} km`
    : task.distance
  const etaLabel = liveRoute ? `${liveRoute.durationMin} phút` : task.eta
  const googleMapsUrl = `https://www.google.com/maps/dir/?api=1&origin=${origin.lat},${origin.lng}&destination=${task.gps.lat},${task.gps.lng}&travelmode=driving`

  const photo = (
    <section className="animate-rise rounded-card bg-card p-2 shadow-card">
      <EvidenceUploadCard state={loading ? 'scanning' : 'done'} imageUrl={tk?.imageUrl} height={desktop ? 360 : 240} />
    </section>
  )
  const ai = (
    <section
      className="animate-rise relative overflow-hidden rounded-card p-4 text-white shadow-card transition hover:-translate-y-0.5 md:p-6"
      style={{ animationDelay: '120ms', background: 'radial-gradient(120% 140% at 100% 100%, rgba(229,37,27,0.6) 0%, rgba(229,37,27,0) 60%), #111111' }}
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-[16px] font-semibold">AI đề xuất</h2>
          <span className="rounded-full bg-white/15 px-2.5 py-0.5 text-[11px] font-medium text-white/90">{sourceBadge}</span>
        </div>
        <div className="flex items-center gap-2">
          {audit.editedByTech && (
            <button
              type="button"
              onClick={resetAudit}
              title="Khôi phục đề xuất ban đầu"
              className="inline-flex h-7 items-center gap-1 rounded-full bg-white/10 px-2.5 text-[11px] font-medium text-white/80 transition hover:bg-white/20 hover:text-white"
            >
              <RotateCcw size={12} {...ic} />Mặc định
            </button>
          )}
          <IconChip icon={Sparkles} size={32} />
        </div>
      </div>
      {loading ? (
        <div className="space-y-3"><Skeleton dark className="h-10 w-2/3 rounded-full" /><Skeleton dark className="h-10 w-1/2 rounded-full" /></div>
      ) : (
        <div className="animate-rise space-y-4">
          {task.aiHazard && (
            <p className="rounded-tile bg-amber-400/15 px-3 py-2 text-[12px] leading-snug text-amber-200">
              Cảnh báo an toàn: {task.aiHazard}
            </p>
          )}

          <div>
            <p className="mb-2 text-[12px] font-semibold uppercase tracking-wide text-white/60">
              Vật tư tiêu hao ({audit.materials.filter((m) => m.checked).length}/{audit.materials.length})
            </p>
            <div className="space-y-1.5">
              {audit.materials.map((m, idx) => (
                <div key={idx} className="flex items-center gap-2 rounded-tile bg-white/10 px-2.5 py-1.5">
                  <button
                    type="button"
                    onClick={() => toggleMaterial(idx)}
                    aria-label="Chọn vật tư"
                    className={cn(
                      'flex size-5 shrink-0 items-center justify-center rounded-full border transition',
                      m.checked ? 'border-done bg-done text-white' : 'border-white/30 bg-transparent text-transparent',
                    )}
                  >
                    <Check size={12} {...ic} />
                  </button>
                  <Wrench size={13} className="shrink-0 text-white/55" />
                  <input
                    type="text"
                    value={m.text}
                    onChange={(e) => updateMaterialText(idx, e.target.value)}
                    className={cn(
                      'min-w-0 flex-1 bg-transparent text-[13px] font-medium text-white outline-none placeholder:text-white/40',
                      !m.checked && 'text-white/45 line-through',
                    )}
                  />
                  <button
                    type="button"
                    onClick={() => removeMaterial(idx)}
                    aria-label="Xóa vật tư"
                    className="rounded p-1 text-white/45 transition hover:bg-white/10 hover:text-white"
                  >
                    <Trash2 size={13} {...ic} />
                  </button>
                </div>
              ))}
            </div>
            <div className="mt-2 flex items-center gap-2">
              <input
                type="text"
                value={newMaterialText}
                onChange={(e) => setNewMaterialText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    addMaterial()
                  }
                }}
                placeholder="Thêm vật tư & số lượng (vd: Bao cát 10)…"
                className="h-8 min-w-0 flex-1 rounded-full bg-white/10 px-3 text-[12px] text-white outline-none placeholder:text-white/45 focus:bg-white/15"
              />
              <button
                type="button"
                onClick={addMaterial}
                className="inline-flex h-8 shrink-0 items-center gap-1 rounded-full bg-white/20 px-3 text-[12px] font-semibold text-white transition hover:bg-white/30"
              >
                <Plus size={13} {...ic} />Thêm
              </button>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {MATERIAL_CATALOG[task.kind]
                .filter((item) => !audit.materials.some((m) => m.text.trim().toLowerCase() === item.toLowerCase()))
                .map((item) => (
                  <button
                    key={item}
                    type="button"
                    onClick={() =>
                      commitAudit({
                        ...audit,
                        materials: [...audit.materials, { text: item, checked: true }],
                      })
                    }
                    className="rounded-full bg-white/10 px-2.5 py-1 text-[11px] font-medium text-white/80 transition hover:bg-white/20 hover:text-white"
                  >
                    + {item}
                  </button>
                ))}
            </div>
          </div>

          <div>
            <p className="mb-2 text-[12px] font-semibold uppercase tracking-wide text-white/60">
              Các bước chi tiết ({audit.steps.filter((s) => s.done).length}/{audit.steps.length})
            </p>
            <ol className="space-y-1.5">
              {audit.steps.map((s, idx) => (
                <li key={idx} className="flex items-center gap-2 rounded-tile bg-white/10 px-2.5 py-1.5 text-[13px]">
                  <button
                    type="button"
                    onClick={() => toggleStepDone(idx)}
                    title="Đánh dấu đã xong bước này"
                    className={cn(
                      'flex size-6 shrink-0 items-center justify-center rounded-full text-[12px] font-semibold transition',
                      s.done ? 'bg-done text-white' : 'bg-white/15 text-white hover:bg-white/25',
                    )}
                  >
                    {s.done ? <Check size={12} {...ic} /> : idx + 1}
                  </button>
                  <input
                    type="text"
                    value={s.text}
                    onChange={(e) => updateStepText(idx, e.target.value)}
                    className={cn(
                      'min-w-0 flex-1 bg-transparent text-[13px] text-white outline-none placeholder:text-white/40',
                      s.done && 'text-white/55 line-through',
                    )}
                  />
                  <button
                    type="button"
                    onClick={() => removeStep(idx)}
                    aria-label="Xóa bước"
                    className="rounded p-1 text-white/45 transition hover:bg-white/10 hover:text-white"
                  >
                    <Trash2 size={13} {...ic} />
                  </button>
                </li>
              ))}
            </ol>
            <div className="mt-2 flex items-center gap-2">
              <input
                type="text"
                value={newStepText}
                onChange={(e) => setNewStepText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    addStep()
                  }
                }}
                placeholder="Thêm bước thực hiện mới…"
                className="h-8 min-w-0 flex-1 rounded-full bg-white/10 px-3 text-[12px] text-white outline-none placeholder:text-white/45 focus:bg-white/15"
              />
              <button
                type="button"
                onClick={addStep}
                className="inline-flex h-8 shrink-0 items-center gap-1 rounded-full bg-white/20 px-3 text-[12px] font-semibold text-white transition hover:bg-white/30"
              >
                <Plus size={13} {...ic} />Thêm
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
  const map = (
    <section className="animate-rise relative h-[300px] overflow-hidden rounded-card shadow-card md:h-auto md:min-h-[420px] md:flex-1" style={{ animationDelay: '60ms' }}>
      <MapBentoViewport
        fill
        detailed
        controls="bottom"
        state={loading ? 'loading' : 'normal'}
        pins={[]}
        route={routePoints}
        routeMarkers={routeMarkers}
        userPin={userPin}
      />
      <div className="absolute top-3 left-3 z-10 flex max-w-[calc(100%-24px)] flex-wrap items-center gap-2">
        <div className="flex items-center gap-2.5 rounded-full bg-card p-1 pr-3.5 shadow-card">
          <IconChip icon={Navigation} tone="ink" size={32} />
          <div className="min-w-0">
            <p className="text-[13px] font-semibold leading-tight">
              {distanceLabel}{etaLabel ? ` · ${etaLabel}` : ''}
            </p>
            <p className="truncate text-[11px] text-muted">Từ: {origin.label}</p>
          </div>
        </div>
        <a
          href={googleMapsUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex h-9 items-center gap-1.5 rounded-full bg-ink px-3.5 text-[12px] font-semibold text-white shadow-card transition hover:opacity-90"
        >
          <ExternalLink size={13} {...ic} />Google Maps
        </a>
      </div>
      <div className="pointer-events-none absolute top-3 right-3 z-10 flex items-center gap-3 rounded-full bg-card/95 px-3 py-1.5 text-[11px] font-semibold shadow-card">
        <span className="inline-flex items-center gap-1.5 text-ink">
          <span className="size-2.5 rounded-full bg-done ring-2 ring-done/25" />Điểm đầu
        </span>
        <span className="inline-flex items-center gap-1.5 text-ink">
          <span className="size-2.5 rounded-full bg-urgent ring-2 ring-urgent/25" />Điểm cuối
        </span>
      </div>
    </section>
  )
  const status = (
    <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '180ms' }}>
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-[16px] font-semibold">Trạng thái</h2>
        <LiveClockBadge key={`${task.id}-${task.remaining}`} initialRemaining={task.remaining} frozen={task.finished} />
      </div>
      <Timeline
        current={task.finished ? 2 : started ? 1 : 0}
        steps={[
          { label: 'Đã giao', time: task.assigned },
          { label: 'Đang xử lý', time: arrived ?? '--:--' },
          { label: 'Đã xử lý', time: task.resolvedAt ?? '--:--' },
        ]}
      />
    </section>
  )

  return (
    <div className="min-h-screen bg-page pb-32">
      {toast && <div className="fixed top-6 left-1/2 z-50 -translate-x-1/2 animate-rise"><Toast kind={toast.kind} text={toast.text} /></div>}
      <div className="mx-auto flex w-full max-w-[1440px] gap-4 p-4">
        <div className="hidden shrink-0 md:block"><TechnicianNav mode="rail" /></div>
        <div className="min-w-0 flex-1">
          <header className="animate-rise mb-4 flex items-center gap-3">
            <Button variant="subtle" icon={ArrowLeft} onClick={back} />
            <div className="min-w-0 flex-1">
              <h1 className="truncate text-[24px] font-bold">{task.title}</h1>
              <p className="mt-1 text-[12px] text-muted">{task.id} · {task.address}</p>
            </div>
            <StatusPill level={task.level} />
          </header>
          {task.finished && !loading && (
            <div className="mb-4 rounded-card bg-card p-4 shadow-card"><EmptyState icon={Check} tone="done" text="Nhiệm vụ đã hoàn tất" /></div>
          )}
          <div className="flex flex-col gap-4 md:flex-row">
            <div className="flex min-w-0 flex-1 flex-col gap-4">{photo}{ai}</div>
            <div className="flex min-w-0 flex-1 flex-col gap-4">{map}{status}</div>
          </div>
        </div>
      </div>

      <div className="fixed inset-x-0 bottom-0 z-40 flex flex-col items-center gap-2 bg-gradient-to-t from-page via-page/90 to-transparent p-4 pt-8 md:pl-[80px]">
        {!onShift && !task.finished && (
          <div className="flex w-full max-w-[560px] animate-rise items-center justify-between gap-3 rounded-card bg-high/15 px-4 py-2.5 text-ink shadow-card ring-1 ring-high/40">
            <span className="text-[12px] font-semibold">
              Bạn đang nghỉ ca — hãy bật ca trực để nhận và xử lý phiếu.
            </span>
            <Button size="sm" loading={shiftBusy} disabled={shiftBusy} onClick={() => void enableShiftNow()}>
              Bật ca trực ngay
            </Button>
          </div>
        )}
        {returnOpen && canReturn && (
          <div className="w-full max-w-[560px] animate-rise space-y-2 rounded-card bg-card p-3 shadow-card ring-1 ring-urgent/40">
            <input
              type="text"
              value={returnReason}
              disabled={actionBusy}
              onChange={(e) => setReturnReason(e.target.value)}
              placeholder="Lý do trả phiếu về IOC (sai đơn vị, thiếu thiết bị…)"
              className="h-10 w-full rounded-tile bg-surface px-3 text-[13px] outline-none focus:ring-2 focus:ring-ink"
            />
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="subtle" disabled={actionBusy} onClick={() => { setReturnOpen(false); setReturnReason('') }}>Hủy</Button>
              <Button size="sm" variant="danger" loading={actionBusy} disabled={actionBusy || returnReason.trim().length < 5} onClick={() => void returnToIoc()}>Xác nhận trả phiếu</Button>
            </div>
          </div>
        )}
        <div className="flex w-full max-w-[560px] items-center gap-2">
          {canReturn && (
            <Button variant="secondary" size="lg" disabled={actionBusy} onClick={() => setReturnOpen((v) => !v)}>
              Trả phiếu về IOC
            </Button>
          )}
          <div className="flex-1 [&>button]:w-full">
            {started ? (
              <div className="animate-rise flex h-14 items-center justify-between rounded-full bg-ink pr-2 pl-6 text-white shadow-card">
                <span className="flex items-center gap-3 text-[14px] font-semibold">
                  <span className="relative flex size-3"><span className="absolute inset-0 animate-pulse-soft rounded-full bg-white" /><span className="relative size-3 rounded-full bg-white" /></span>
                  Đang xử lý · Có mặt {arrived}
                </span>
                <Button
                  variant="subtle"
                  icon={Check}
                  disabled={!onShift}
                  onClick={() => {
                    window.location.href = `/technician/tasks/${task.id}/resolve`
                  }}
                >
                  Nghiệm thu
                </Button>
              </div>
            ) : (
              <Button size="lg" icon={Play} loading={actionBusy} disabled={loading || task.finished || actionBusy || !onShift} onClick={() => void start()}>
                <span className={cn('text-[16px]')}>Bắt đầu xử lý</span>
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
