'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import { Crosshair, RefreshCw, Sparkles, Users, X, Wrench } from 'lucide-react'
import { Button, cn, ic } from '../components/primitives'
import GoongBentoMap from '../components/GoongBentoMap'
import {
  apiAssignIncident,
  apiListFieldUnits,
  apiListIncidents,
  type ApiFieldUnitOut,
  type ApiIncidentOut,
} from '../lib/backend-api'
import DispatcherShell, { type ToastState } from './DispatcherShell'

type Status = 'idle' | 'moving' | 'working'

const meta: Record<Status, { label: string; pin: string; dot: string }> = {
  idle: { label: 'Rảnh', pin: 'bg-done text-white', dot: 'bg-done' },
  moving: { label: 'Di chuyển', pin: 'bg-high text-white', dot: 'bg-high' },
  working: { label: 'Thi công', pin: 'bg-ink text-white', dot: 'bg-ink' },
}

const DEFAULT_CENTER: [number, number] = [108.2185, 16.0678]

export default function FieldUnitsScreen() {
  const [units, setUnits] = useState<ApiFieldUnitOut[]>([])
  const [incidents, setIncidents] = useState<ApiIncidentOut[]>([])
  const [selectedIncidentId, setSelectedIncidentId] = useState<string>('')
  const [loading, setLoading] = useState(true)
  const [dispatchingId, setDispatchingId] = useState<string | null>(null)
  const [suggest, setSuggest] = useState(false)
  const [sel, setSel] = useState<string | null>(null)
  const [assignedUnitId, setAssignedUnitId] = useState<string | null>(null)
  const [toast, setToast] = useState<ToastState>(null)

  const showToast = useCallback((kind: 'success' | 'info' | 'error', text: string) => {
    setToast({ kind, text })
    setTimeout(() => setToast(null), 2800)
  }, [])

  const loadData = useCallback(async () => {
    setLoading(true)
    try {
      const [unitList, incPage] = await Promise.all([
        apiListFieldUnits(),
        apiListIncidents({ page: 1, page_size: 30 }),
      ])
      setUnits(unitList)
      const actionable = incPage.items.filter((i) =>
        ['TRIAGED', 'ASSIGNED', 'IN_PROGRESS', 'REOPENED'].includes(i.status),
      )
      const list = actionable.length > 0 ? actionable : incPage.items
      setIncidents(list)
      setSelectedIncidentId((prev) =>
        prev && list.some((i) => i.id === prev) ? prev : (list[0]?.id ?? ''),
      )
    } catch (err) {
      showToast(
        'error',
        err instanceof Error ? err.message : 'Không thể tải danh sách đội hiện trường.',
      )
    } finally {
      setLoading(false)
    }
  }, [showToast])

  useEffect(() => {
    queueMicrotask(() => {
      void loadData()
    })
  }, [loadData])

  const activeIncident = useMemo(
    () => incidents.find((i) => i.id === selectedIncidentId) ?? incidents[0] ?? null,
    [incidents, selectedIncidentId],
  )

  const incidentLngLat: [number, number] = activeIncident
    ? [activeIncident.longitude, activeIncident.latitude]
    : DEFAULT_CENTER

  const dist = useCallback(
    (u: ApiFieldUnitOut) =>
      Math.hypot(
        (u.lng - incidentLngLat[0]) * 106,
        (u.lat - incidentLngLat[1]) * 111,
      ),
    [incidentLngLat],
  )

  const nearest = useMemo(() => {
    const idleUnits = units.filter((u) => u.status === 'idle')
    const pool = idleUnits.length > 0 ? idleUnits : units
    return [...pool].sort((a, b) => dist(a) - dist(b))[0] ?? null
  }, [units, dist])

  const counts = (s: Status) => units.filter((u) => u.status === s).length
  const best = units.find((u) => u.id === assignedUnitId) ?? (suggest ? nearest : null)

  const dispatch = async (u: ApiFieldUnitOut) => {
    if (!activeIncident) {
      showToast('error', 'Chưa có sự cố nào để điều động.')
      return
    }
    setDispatchingId(u.id)
    try {
      await apiAssignIncident(activeIncident.ticket_code, {
        assigned_department_id: u.department_id,
        note: `Điều động trực tiếp từ bản đồ đội cơ động (${u.name}).`,
      })
      setAssignedUnitId(u.id)
      setSel(u.id)
      showToast(
        u.status === 'idle' ? 'success' : 'info',
        `Đã điều động ${u.name} tới phiếu ${activeIncident.ticket_code}`,
      )
      await loadData()
    } catch (err) {
      showToast(
        'error',
        err instanceof Error ? err.message : 'Không thể điều động đội xử lý.',
      )
    } finally {
      setDispatchingId(null)
    }
  }

  const unitMarkers = units.map((u0) => {
    const u = u0.id === assignedUnitId ? { ...u0, status: 'moving' as Status } : u0
    const on = best?.id === u.id
    return {
      id: u.id,
      name: u.name,
      status: u.status,
      lngLat: [u.lng, u.lat] as [number, number],
      selected: sel === u.id,
      highlighted: on,
      dimmed: !!best && !on,
    }
  })

  return (
    <DispatcherShell
      title="Điều động đội"
      subtitle={
        activeIncident
          ? `${units.length} đội hiện trường · sự cố ${activeIncident.ticket_code}`
          : `${units.length} đội hiện trường`
      }
      toast={toast}
      actions={
        <div className="flex items-center gap-2">
          <Button size="lg" variant="subtle" icon={RefreshCw} onClick={loadData} disabled={loading}>
            Làm mới
          </Button>
          {(suggest || assignedUnitId) && (
            <Button
              size="lg"
              variant="subtle"
              icon={X}
              onClick={() => {
                setSuggest(false)
                setAssignedUnitId(null)
              }}
            >
              Bỏ gợi ý
            </Button>
          )}
          <Button
            size="lg"
            variant="hero"
            icon={Sparkles}
            disabled={!nearest}
            onClick={() => {
              if (!nearest) return
              setSuggest(true)
              setSel(nearest.id)
            }}
          >
            Gợi ý đội gần nhất
          </Button>
        </div>
      }
    >
      <div className="grid grid-cols-[1fr_380px] gap-4">
        <section className="relative h-[calc(100dvh-104px)] min-h-[480px] overflow-hidden rounded-card shadow-card">
          <GoongBentoMap
            fill
            controls="bottom"
            initialCenter={incidentLngLat}
            initialZoom={12.8}
            userPin={
              activeIncident
                ? {
                    x: 45,
                    y: 62,
                    lng: incidentLngLat[0],
                    lat: incidentLngLat[1],
                    level: 'urgent',
                    bad: true,
                    radius: 50,
                  }
                : undefined
            }
            fieldUnits={unitMarkers}
            onSelectFieldUnit={setSel}
            dispatchRoute={best ? { from: [best.lng, best.lat], to: incidentLngLat } : null}
          />
          <div className="absolute bottom-4 left-4 z-10 flex gap-3 rounded-full bg-card px-4 py-2 shadow-card">
            {(Object.keys(meta) as Status[]).map((s) => (
              <span key={s} className="flex items-center gap-2 text-[12px] font-semibold">
                <span className={cn('size-2.5 rounded-full', meta[s].dot)} />
                {meta[s].label} {counts(s)}
              </span>
            ))}
          </div>
          {best && (
            <div className="absolute top-4 left-4 z-10 flex animate-rise items-center gap-3 rounded-card bg-ink p-4 text-white shadow-card">
              <Crosshair size={20} {...ic} />
              <div>
                <p className="text-[12px] text-white/70">Đội đề xuất</p>
                <p className="text-[14px] font-semibold">
                  {best.name} · {dist(best).toFixed(1)} km · ~{Math.max(3, Math.round(dist(best) * 3))} phút
                </p>
              </div>
            </div>
          )}
        </section>

        <aside className="flex h-[calc(100dvh-104px)] min-h-[480px] flex-col gap-3 overflow-auto rounded-card bg-surface p-3">
          {incidents.length > 0 && (
            <div className="rounded-card bg-card p-3 shadow-card">
              <label className="text-[12px] font-semibold text-muted">Phiếu cần điều động</label>
              <select
                value={activeIncident?.id ?? ''}
                onChange={(e) => {
                  setSelectedIncidentId(e.target.value)
                  setAssignedUnitId(null)
                }}
                className="mt-1.5 w-full rounded-tile bg-surface px-3 py-2 text-[13px] font-medium outline-none"
              >
                {incidents.map((inc) => (
                  <option key={inc.id} value={inc.id}>
                    {inc.ticket_code} · {inc.title.slice(0, 42)}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="flex items-center justify-between px-2 pt-1">
            <h2 className="text-[16px] font-semibold">Danh sách đội</h2>
            <span className="text-[12px] text-muted">Sắp theo khoảng cách</span>
          </div>

          {loading && units.length === 0 ? (
            <div className="rounded-card bg-card p-4 text-[13px] text-muted shadow-card">
              Đang tải dữ liệu đội hiện trường…
            </div>
          ) : (
            [...units]
              .sort((a, b) => dist(a) - dist(b))
              .map((u) => {
                const on = best?.id === u.id
                const done =
                  assignedUnitId === u.id ||
                  activeIncident?.assigned_department_code === u.code
                const busy = dispatchingId === u.id
                return (
                  <article
                    key={u.id}
                    onClick={() => setSel(u.id)}
                    className={cn(
                      'cursor-pointer rounded-card bg-card p-4 shadow-card transition',
                      on ? 'ring-2 ring-done' : sel === u.id && 'ring-2 ring-ink',
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="truncate text-[14px] font-semibold">{u.name}</h3>
                        <p className="mt-0.5 truncate text-[12px] text-muted">{u.note}</p>
                      </div>
                      <span className="flex shrink-0 items-center gap-1 text-[12px] font-semibold">
                        <span className={cn('size-2 rounded-full', meta[u.status].dot)} />
                        {meta[u.status].label}
                      </span>
                    </div>
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      <span className="inline-flex h-6 items-center gap-1 rounded-full bg-surface px-2.5 text-[12px] font-medium">
                        <Users size={12} {...ic} />
                        {u.on_shift_count !== undefined
                          ? `${u.on_shift_count}/${u.crew_count} đang trực`
                          : `${u.crew_count} kỹ thuật viên`}
                      </span>
                      <span className="inline-flex h-6 items-center gap-1 rounded-full bg-surface px-2.5 text-[12px] font-medium">
                        Đang giữ {u.active_incidents} phiếu
                      </span>
                    </div>
                    <div className="mt-3 flex items-center justify-between">
                      <span className="text-[12px] text-muted tabular-nums">
                        {dist(u).toFixed(1)} km tới sự cố
                      </span>
                      <Button
                        size="sm"
                        variant={done ? 'subtle' : u.status === 'idle' ? 'primary' : 'secondary'}
                        icon={Wrench}
                        disabled={done || busy || !activeIncident}
                        onClick={() => dispatch(u)}
                      >
                        {busy ? 'Đang gửi…' : done ? 'Đã điều động' : u.status === 'idle' ? 'Điều động' : 'Điều sang'}
                      </Button>
                    </div>
                  </article>
                )
              })
          )}
        </aside>
      </div>
    </DispatcherShell>
  )
}
