'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Package,
  RotateCcw,
  ShieldCheck,
  TrafficCone,
  Wrench,
  X,
} from 'lucide-react'
import {
  Avatar,
  Button,
  EmptyState,
  HeaderStat,
  IconChip,
  Skeleton,
  Toast,
  cn,
  ic,
} from '../components/primitives'
import { CompareEvidence, InputField, MapBentoViewport } from '../components/data'
import { DispatcherRail } from '../components/nav'
import {
  DEMO_ID,
  clock,
  deadlineOf,
  getTickets,
  gpsDeviation,
  hydrateTicketDetail,
  isInitialBackendSyncDone,
  upsertBackendIncident,
  useTicketVersion,
  type Ticket,
} from '../data/tickets'
import { apiUpdateIncidentStatus, getStoredUser } from '../lib/backend-api'
import { loadTechAudit, plan } from './technicianData'

type Case = {
  id: string
  title: string
  address: string
  gps?: number
  ax: number
  ay: number
  bx?: number
  by?: number
  lat: number
  lng: number
  latB?: number
  lngB?: number
  measure: string
  material: string
  trafficNote: string
  ktvName: string
  unit: string
  time: string
  minutes: number
  onTime: boolean
  imageUrl?: string
  afterImageUrl?: string
}

function parseTechnicianReport(t: Ticket): { measure: string; material: string; trafficNote: string } {
  const tp = plan[t.kind]
  const audit = loadTechAudit(t.id, t.aiSteps ?? tp.steps, t.aiMaterials ?? tp.materials)
  const fallbackMeasure = audit.steps.map((s) => s.text.trim()).filter(Boolean).join('; ')
  const checkedMats = audit.materials.filter((m) => m.checked && m.text.trim()).map((m) => m.text.trim())
  const fallbackMaterial = (
    checkedMats.length > 0 ? checkedMats : audit.materials.map((m) => m.text.trim()).filter(Boolean)
  ).join(', ')

  const rawNote = t.note?.trim() ?? ''
  if (rawNote) {
    const marker = '. Vật tư: '
    const idx = rawNote.indexOf(marker)
    if (idx !== -1) {
      const measure = rawNote.slice(0, idx).trim() || fallbackMeasure
      const rest = rawNote.slice(idx + marker.length)
      const dotIdx = rest.lastIndexOf('. ')
      if (dotIdx !== -1) {
        return {
          measure,
          material: rest.slice(0, dotIdx).trim() || fallbackMaterial,
          trafficNote: rest.slice(dotIdx + 2).trim() || 'Đã hoàn tất xử lý hiện trường',
        }
      }
      return {
        measure,
        material: rest.trim() || fallbackMaterial,
        trafficNote: 'Đã hoàn tất xử lý hiện trường',
      }
    }
    return {
      measure: rawNote,
      material: fallbackMaterial,
      trafficNote: 'Đã ghi nhận biên bản từ hiện trường',
    }
  }
  return {
    measure: fallbackMeasure,
    material: fallbackMaterial,
    trafficNote: 'Chờ bổ sung ghi chú lưu thông',
  }
}

const buildCases = (): Case[] =>
  getTickets()
    .filter((t) => t.status === 'RESOLVED')
    .sort((a, b) => b.submittedAt - a.submittedAt || Number(b.id === DEMO_ID) - Number(a.id === DEMO_ID))
    .map((t) => {
      const hasAfterGps = Boolean(t.gpsAfter)
      const dev = hasAfterGps ? gpsDeviation(t) : undefined
      const start = t.at.IN_PROGRESS ?? t.submittedAt
      const end = t.at.RESOLVED ?? start
      const parsed = parseTechnicianReport(t)
      return {
        id: t.id,
        title: t.title,
        address: t.address,
        gps: dev,
        ax: t.x,
        ay: t.y,
        bx: hasAfterGps && dev !== undefined ? t.x + dev / 3 : undefined,
        by: hasAfterGps && dev !== undefined ? t.y + dev / 9 : undefined,
        lat: t.gps.lat,
        lng: t.gps.lng,
        latB: t.gpsAfter?.lat,
        lngB: t.gpsAfter?.lng,
        measure: parsed.measure,
        material: parsed.material,
        trafficNote: parsed.trafficNote,
        ktvName: t.ktv || 'Kỹ thuật viên hiện trường',
        unit: t.unit,
        time: `${clock(start)} – ${clock(end)}`,
        minutes: Math.max(1, Math.round((end - start) / 60000)),
        onTime: end <= deadlineOf(t),
        imageUrl: t.imageUrl,
        afterImageUrl: t.afterImageUrl,
      }
    })

const emptyCase: Case = {
  id: '—',
  title: '',
  address: '',
  ax: 50,
  ay: 50,
  lat: 16.0678,
  lng: 108.2208,
  measure: '',
  material: '',
  trafficNote: '',
  ktvName: 'Kỹ thuật viên hiện trường',
  unit: '',
  time: '',
  minutes: 0,
  onTime: true,
}

const RADIUS_PX = 110

function Confetti() {
  const dots = useMemo(
    () =>
      Array.from({ length: 28 }, (_, i) => ({
        left: (i * 37) % 100,
        delay: (i % 7) * 0.12,
        size: 6 + (i % 3) * 3,
        c: ['bg-white', 'bg-accent', 'bg-done'][i % 3],
      })),
    [],
  )
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden">
      {dots.map((d, i) => (
        <span
          key={i}
          className={cn('absolute top-0 rounded-sm', d.c)}
          style={{
            left: `${d.left}%`,
            width: d.size,
            height: d.size,
            animation: `fall 1.6s ease-in ${d.delay}s both`,
          }}
        />
      ))}
    </div>
  )
}

export default function VerifyScreen() {
  const version = useTicketVersion()
  const loading = version === 0 && !isInitialBackendSyncDone()
  const cases = useMemo(() => {
    void version
    return buildCases()
  }, [version])
  const [idx, setIdx] = useState(0)
  const [pickerOpen, setPickerOpen] = useState(false)
  const [closed, setClosed] = useState<string[]>([])
  const [reopened, setReopened] = useState<string[]>([])
  const [actionBusy, setActionBusy] = useState(false)
  const [redoOpen, setRedoOpen] = useState(false)
  const [redoReason, setRedoReason] = useState('')
  const [toast, setToast] = useState<null | { kind: 'success' | 'error' | 'info'; text: string }>(null)
  const [burst, setBurst] = useState(0)
  const timer = useRef<number | undefined>(undefined)

  const currentUserName = getStoredUser()?.full_name || 'Điều phối viên IOC'

  const safeIdx = Math.min(idx, Math.max(0, cases.length - 1))
  const c = cases[safeIdx] ?? emptyCase

  useEffect(() => {
    if (!c.id || c.id === '—') return
    void hydrateTicketDetail(c.id)
  }, [c.id])

  const isClosed = closed.includes(c.id)
  const isReopened = reopened.includes(c.id)
  const gpsOk = c.gps !== undefined && c.gps < 150
  const hasPhotos = Boolean(c.imageUrl && c.afterImageUrl)
  const hasReport = Boolean(c.measure.trim() && c.material.trim())
  const checks = [
    {
      label: c.gps !== undefined ? `GPS ${c.gps}m (ngưỡng 150m)` : 'Chưa có GPS ảnh sau',
      ok: gpsOk,
    },
    { label: 'Ảnh hiện trường Trước & Sau', ok: hasPhotos },
    { label: 'Biên bản xử lý đầy đủ', ok: hasReport },
    { label: 'Đúng hạn SLA', ok: c.onTime },
  ]
  const pass = checks.every((x) => x.ok)
  const allDone = cases.length === 0 || cases.every((x) => closed.includes(x.id))

  const show = (kind: 'success' | 'error' | 'info', text: string) => {
    setToast({ kind, text })
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setToast(null), 2600)
  }

  const approve = async () => {
    if (!c.id || c.id === '—' || actionBusy) return
    setActionBusy(true)
    try {
      const updated = await apiUpdateIncidentStatus(c.id, {
        to_status: 'CONFIRMED',
        note: 'Điều phối viên IOC duyệt nghiệm thu đạt yêu cầu',
      })
      upsertBackendIncident(updated)
      setClosed((l) => [...l, c.id])
      setBurst((b) => b + 1)
      show('success', 'Đã duyệt nghiệm thu phiếu')
    } catch (err) {
      show('error', err instanceof Error ? err.message : 'Không thể duyệt nghiệm thu lúc này')
    } finally {
      setActionBusy(false)
    }
  }

  const redo = async () => {
    if (!c.id || c.id === '—' || actionBusy) return
    const reason = redoReason.trim()
    if (reason.length < 5) {
      show('error', 'Vui lòng nhập lý do yêu cầu làm lại (tối thiểu 5 ký tự)')
      return
    }
    setActionBusy(true)
    try {
      const updated = await apiUpdateIncidentStatus(c.id, {
        to_status: 'REOPENED',
        note: reason,
      })
      upsertBackendIncident(updated)
      setReopened((l) => [...l, c.id])
      setRedoOpen(false)
      setRedoReason('')
      show('info', 'Đã yêu cầu kỹ thuật viên xử lý lại')
    } catch (err) {
      show('error', err instanceof Error ? err.message : 'Không thể mở lại phiếu lúc này')
    } finally {
      setActionBusy(false)
    }
  }

  const reload = () => {
    setClosed([])
    setReopened([])
    setRedoOpen(false)
    setRedoReason('')
    setIdx(0)
  }

  const busy = isClosed || isReopened || actionBusy
  const afterPins =
    c.latB !== undefined && c.lngB !== undefined && c.bx !== undefined && c.by !== undefined
      ? [{ x: c.bx, y: c.by, lat: c.latB, lng: c.lngB, level: 'done' as const, label: 'B' }]
      : []

  const body = allDone ? (
    <div className="flex flex-1 items-center justify-center">
      <div className="rounded-card bg-card p-8 text-center shadow-card">
        <EmptyState icon={CheckCircle2} tone="done" text="Đã nghiệm thu hết" />
        <Button variant="subtle" onClick={reload}>Nạp lại</Button>
      </div>
    </div>
  ) : (
    <div className="grid min-h-0 flex-1 grid-cols-12 gap-3.5 overflow-hidden">
      <div className="col-span-7 flex min-h-0 flex-col gap-3.5">
        <section className="animate-rise shrink-0 rounded-card bg-card p-2 shadow-card">
          {loading ? (
            <div className="grid grid-cols-2 gap-3">
              <Skeleton className="h-[280px]" />
              <Skeleton className="h-[280px]" />
            </div>
          ) : (
            <CompareEvidence photos beforeUrl={c.imageUrl} afterUrl={c.afterImageUrl} height={280} />
          )}
        </section>

        <section className="relative min-h-0 flex-1 overflow-hidden rounded-card shadow-card">
          <MapBentoViewport
            fill
            detailed
            controls="bottom"
            state={loading ? 'loading' : 'normal'}
            pins={afterPins}
            userPin={{
              x: c.ax,
              y: c.ay,
              lat: c.lat,
              lng: c.lng,
              level: 'low',
              radius: RADIUS_PX,
              label: 'A',
            }}
          />
          <div className="pointer-events-none absolute top-3 left-3 z-10 flex items-center gap-2 rounded-full bg-card p-1 pr-3.5 shadow-card">
            <IconChip icon={ShieldCheck} tone="ink" size={32} />
            <span className="text-[13px] font-semibold">Ngưỡng GPS 150m</span>
          </div>
        </section>
      </div>

      <div className="col-span-5 flex min-h-0 flex-col gap-3.5">
        <section className="animate-rise flex min-h-0 flex-1 flex-col overflow-y-auto rounded-card bg-card p-4 shadow-card" style={{ animationDelay: '80ms' }}>
          <h2 className="mb-3 shrink-0 text-[15px] font-semibold">Biên bản</h2>
          {loading ? (
            <div className="space-y-2.5">
              {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-10" />)}
            </div>
          ) : (
            <div key={c.id} className="animate-rise flex flex-1 flex-col justify-between gap-2.5 text-[13px]">
              {([
                [Wrench, c.measure],
                [Package, c.material],
                [Clock, `${c.time} · ${c.minutes} phút`],
                [TrafficCone, c.trafficNote],
              ] as const).map(([I, v], i) => (
                <div key={i} className="flex items-start gap-2.5">
                  <IconChip icon={I} size={32} />
                  <span className="pt-1 leading-snug">{v}</span>
                </div>
              ))}
              <div className="mt-auto flex items-center gap-2.5 rounded-tile bg-surface p-2.5 text-[12px] text-muted">
                <Avatar name={c.ktvName} size={32} />
                <span className="min-w-0 truncate">
                  <span className="font-semibold text-ink">{c.ktvName}</span>
                  <br />
                  {c.unit ? `${c.unit} · ` : ''}Nộp lúc{' '}
                  <span className="font-semibold text-ink tabular-nums">
                    {c.time.split('–')[1]?.trim() || '--:--'}
                  </span>
                </span>
              </div>
            </div>
          )}
        </section>

        <section
          className="relative shrink-0 overflow-hidden rounded-card p-4 text-white shadow-card"
          style={{
            background: isClosed
              ? 'radial-gradient(120% 140% at 100% 100%, rgba(22,163,74,0.55) 0%, rgba(22,163,74,0) 60%), #111111'
              : 'radial-gradient(120% 140% at 100% 100%, rgba(229,37,27,0.5) 0%, rgba(229,37,27,0) 60%), #111111',
          }}
        >
          {isClosed && <Confetti key={burst} />}
          <div className="relative flex items-center justify-between">
            <h2 className="text-[15px] font-semibold">Tổng kết</h2>
            <span className="relative flex size-8 items-center justify-center">
              {isClosed && <span className="absolute inset-0 animate-pulse-soft rounded-full bg-done" />}
              <IconChip icon={isClosed ? CheckCircle2 : pass ? Check : X} tone={isClosed || pass ? 'done' : 'urgent'} size={32} />
            </span>
          </div>
          <div className="relative mt-2 flex items-end justify-between gap-4">
            <p key={String(isClosed) + String(isReopened)} className="animate-rise text-[26px] leading-none font-bold">
              {isClosed ? 'Đã xác nhận' : isReopened ? 'Mở lại' : pass ? 'Đạt' : 'Cần rà soát'}
            </p>
            <ul className="grid grid-cols-2 gap-x-3 gap-y-1">
              {checks.map((k) => (
                <li key={k.label} className="flex items-center gap-1.5 text-[11px] text-white/85">
                  {k.ok ? (
                    <Check size={13} {...ic} className="shrink-0 text-done" />
                  ) : (
                    <X size={13} {...ic} className="shrink-0 text-urgent" />
                  )}
                  {k.label}
                </li>
              ))}
            </ul>
          </div>
        </section>

        {redoOpen && (
          <div className="animate-rise space-y-2 rounded-card bg-card p-3 shadow-card ring-1 ring-urgent/40">
            <InputField
              kind="textarea"
              height={56}
              placeholder="Nhập lý do yêu cầu KTV xử lý lại…"
              value={redoReason}
              disabled={actionBusy}
              onChange={setRedoReason}
            />
            <div className="flex justify-end gap-2">
              <Button
                size="sm"
                variant="subtle"
                disabled={actionBusy}
                onClick={() => {
                  setRedoOpen(false)
                  setRedoReason('')
                }}
              >
                Hủy
              </Button>
              <Button
                size="sm"
                variant="danger"
                loading={actionBusy}
                disabled={actionBusy || redoReason.trim().length < 5}
                onClick={() => void redo()}
              >
                Gửi yêu cầu làm lại
              </Button>
            </div>
          </div>
        )}

        <div className="flex shrink-0 items-center justify-end gap-2.5">
          <Button
            size="md"
            variant="secondary"
            icon={RotateCcw}
            disabled={busy}
            onClick={() => setRedoOpen((v) => !v)}
          >
            Yêu cầu làm lại
          </Button>
          <Button
            size="md"
            icon={Check}
            loading={actionBusy}
            disabled={busy || !hasPhotos || loading}
            onClick={() => void approve()}
          >
            Duyệt nghiệm thu
          </Button>
        </div>
      </div>
    </div>
  )

  return (
    <div className="fixed inset-0 overflow-hidden bg-page">
      {toast && (
        <div className="fixed top-6 left-1/2 z-50 -translate-x-1/2 animate-rise">
          <Toast kind={toast.kind} text={toast.text} />
        </div>
      )}
      <div className="mx-auto flex h-dvh w-full max-w-[1440px] gap-4 p-4">
        <div className="shrink-0"><DispatcherRail /></div>
        <div className="flex min-w-0 flex-1 flex-col gap-3">
          <header className="flex shrink-0 items-center justify-between gap-4">
            <div className="min-w-0 animate-rise">
              <h1 className="text-[22px] leading-tight font-bold">Nghiệm thu</h1>
              <p className="mt-0.5 truncate text-[12px] text-muted">
                {c.id} · {c.address}
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-3">
              <HeaderStat
                dark
                title="Chờ nghiệm thu"
                value={cases.filter((x) => !closed.includes(x.id)).length}
                icon={Clock}
              />

              <div className="relative flex h-12 items-center gap-1 rounded-full bg-card p-1 shadow-card">
                <button
                  type="button"
                  aria-label="Phiếu trước"
                  disabled={cases.length <= 1}
                  onClick={() => {
                    setIdx((safeIdx - 1 + cases.length) % Math.max(1, cases.length))
                    setRedoOpen(false)
                    setRedoReason('')
                  }}
                  className="flex size-9 items-center justify-center rounded-full bg-surface text-ink transition hover:bg-page disabled:opacity-40"
                >
                  <ChevronLeft size={16} {...ic} />
                </button>
                <button
                  type="button"
                  onClick={() => setPickerOpen((o) => !o)}
                  className="flex h-9 items-center gap-2 rounded-full bg-ink px-3.5 text-[12px] font-semibold text-white transition hover:bg-ink/90"
                >
                  <span className="font-mono tabular-nums">{c.id.slice(-4)}</span>
                  <span className="rounded-full bg-white/20 px-1.5 py-0.5 text-[10px] tabular-nums">
                    {cases.length ? `${safeIdx + 1}/${cases.length}` : '0/0'}
                  </span>
                  <ChevronDown size={14} {...ic} className={cn('transition-transform', pickerOpen && 'rotate-180')} />
                </button>
                <button
                  type="button"
                  aria-label="Phiếu tiếp theo"
                  disabled={cases.length <= 1}
                  onClick={() => {
                    setIdx((safeIdx + 1) % Math.max(1, cases.length))
                    setRedoOpen(false)
                    setRedoReason('')
                  }}
                  className="flex size-9 items-center justify-center rounded-full bg-surface text-ink transition hover:bg-page disabled:opacity-40"
                >
                  <ChevronRight size={16} {...ic} />
                </button>

                {pickerOpen && cases.length > 0 && (
                  <div className="animate-rise absolute top-14 right-0 z-50 max-h-[320px] w-[300px] overflow-y-auto rounded-card bg-card p-1.5 shadow-card ring-1 ring-black/5">
                    {cases.map((item, i) => {
                      const active = i === safeIdx
                      const done = closed.includes(item.id)
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            setIdx(i)
                            setPickerOpen(false)
                            setRedoOpen(false)
                            setRedoReason('')
                          }}
                          className={cn(
                            'flex w-full items-center justify-between gap-2 rounded-tile px-3 py-2 text-left text-[12px] transition',
                            active ? 'bg-ink text-white' : 'text-ink hover:bg-surface',
                          )}
                        >
                          <div className="min-w-0">
                            <p className="font-mono font-bold tabular-nums">{item.id}</p>
                            <p className={cn('truncate text-[11px]', active ? 'text-white/70' : 'text-muted')}>
                              {item.title}
                            </p>
                          </div>
                          {done && (
                            <span className="shrink-0 rounded-full bg-done px-2 py-0.5 text-[10px] font-semibold text-white">
                              Đã duyệt
                            </span>
                          )}
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>

              <a href="/profile" aria-label="Hồ sơ">
                <Avatar name={currentUserName} size={48} online />
              </a>
            </div>
          </header>
          {body}
        </div>
      </div>
    </div>
  )
}
