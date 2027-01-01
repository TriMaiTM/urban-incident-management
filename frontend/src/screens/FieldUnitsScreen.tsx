'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, Crosshair, MapPin, RefreshCw, Sparkles, Users, Wrench, X } from 'lucide-react'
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
type UnitFilter = 'all' | 'specialist' | 'district' | 'idle'

const meta: Record<Status, { label: string; dot: string }> = {
  idle: { label: 'Rảnh', dot: 'bg-done' },
  moving: { label: 'Di chuyển', dot: 'bg-high' },
  working: { label: 'Thi công', dot: 'bg-ink' },
}

const incidentStatusMeta: Record<string, { label: string; cls: string }> = {
  SUBMITTED: { label: 'Mới gửi', cls: 'bg-surface text-ink' },
  TRIAGED: { label: 'Chờ điều động', cls: 'bg-high/15 text-high' },
  ASSIGNED: { label: 'Đã giao', cls: 'bg-accent/15 text-accent' },
  IN_PROGRESS: { label: 'Đang xử lý', cls: 'bg-ink text-white' },
  REOPENED: { label: 'Mở lại', cls: 'bg-accent/15 text-accent' },
}

const priorityMeta: Record<ApiIncidentOut['priority'], { label: string; cls: string }> = {
  LOW: { label: 'Thấp', cls: 'bg-surface text-muted' },
  NORMAL: { label: 'Bình thường', cls: 'bg-surface text-ink' },
  HIGH: { label: 'Cao', cls: 'bg-high/15 text-high' },
  EMERGENCY: { label: 'Khẩn cấp', cls: 'bg-accent text-white' },
}

const CATEGORY_SPECIALIST_MAP: Record<string, string> = {
  ROAD_DAMAGE: 'SGTVT_DN',
  FLOODING: 'CTN_DN',
  FALLEN_TREE: 'CCX_DN',
  GARBAGE: 'CMT_DN',
  STREETLIGHT: 'CCS_DN',
}

const DISTRICT_UBND_MAP: Record<string, string> = {
  'hải châu': 'UBND_HC',
  'hai chau': 'UBND_HC',
  'thanh khê': 'UBND_TK',
  'thanh khe': 'UBND_TK',
  'sơn trà': 'UBND_ST',
  'son tra': 'UBND_ST',
  'cẩm lệ': 'UBND_CL',
  'cam le': 'UBND_CL',
  'ngũ hành sơn': 'UBND_NHS',
  'ngu hanh son': 'UBND_NHS',
  'liên chiểu': 'UBND_LC',
  'lien chieu': 'UBND_LC',
  'hòa vang': 'UBND_HV',
  'hoa vang': 'UBND_HV',
}

const DEFAULT_CENTER: [number, number] = [108.2185, 16.0678]

function isDistrictGov(u: ApiFieldUnitOut): boolean {
  if (u.level) return u.level === 'DISTRICT_GOV'
  return u.code.startsWith('UBND_')
}

function matchDistrictCode(district: string | null): string | null {
  if (!district) return null
  const normalized = district.toLowerCase().trim()
  for (const [key, code] of Object.entries(DISTRICT_UBND_MAP)) {
    if (normalized.includes(key)) return code
  }
  return null
}

export default function FieldUnitsScreen() {
  const [units, setUnits] = useState<ApiFieldUnitOut[]>([])
  const [incidents, setIncidents] = useState<ApiIncidentOut[]>([])
  const [selectedIncidentId, setSelectedIncidentId] = useState<string>('')
  const [pickerOpen, setPickerOpen] = useState(false)
  const [filter, setFilter] = useState<UnitFilter>('all')
  const [loading, setLoading] = useState(true)
  const [dispatchingId, setDispatchingId] = useState<string | null>(null)
  const [suggest, setSuggest] = useState(false)
  const [sel, setSel] = useState<string | null>(null)
  const [assignedUnitId, setAssignedUnitId] = useState<string | null>(null)
  const [toast, setToast] = useState<ToastState>(null)
  const pickerRef = useRef<HTMLDivElement | null>(null)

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

  useEffect(() => {
    if (!pickerOpen) return
    const onPointerDown = (ev: MouseEvent) => {
      if (pickerRef.current && !pickerRef.current.contains(ev.target as Node)) {
        setPickerOpen(false)
      }
    }
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setPickerOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [pickerOpen])

  const activeIncident = useMemo(
    () => incidents.find((i) => i.id === selectedIncidentId) ?? incidents[0] ?? null,
    [incidents, selectedIncidentId],
  )

  const incidentLngLat = useMemo<[number, number]>(
    () => (activeIncident ? [activeIncident.longitude, activeIncident.latitude] : DEFAULT_CENTER),
    [activeIncident],
  )

  const dist = useCallback(
    (u: ApiFieldUnitOut) =>
      Math.hypot(
        (u.lng - incidentLngLat[0]) * 106,
        (u.lat - incidentLngLat[1]) * 111,
      ),
    [incidentLngLat],
  )

  const recommendation = useMemo<{ unit: ApiFieldUnitOut | null; reason: string }>(() => {
    if (units.length === 0) return { unit: null, reason: '' }

    if (activeIncident) {
      const catCode = activeIncident.category_code ?? ''
      const specialistCode = CATEGORY_SPECIALIST_MAP[catCode]
      if (specialistCode) {
        const specialist = units.find((u) => u.code === specialistCode)
        if (specialist) {
          return { unit: specialist, reason: 'Đúng chuyên ngành' }
        }
      }

      const districtCode = matchDistrictCode(activeIncident.district)
      if (districtCode) {
        const districtUnit = units.find((u) => u.code === districtCode)
        if (districtUnit) {
          return { unit: districtUnit, reason: 'Phụ trách địa bàn' }
        }
      }
    }

    const idleUnits = units.filter((u) => u.status === 'idle')
    if (idleUnits.length > 0) {
      const nearestIdle = [...idleUnits].sort((a, b) => dist(a) - dist(b))[0]
      return { unit: nearestIdle, reason: 'Đội rảnh gần nhất' }
    }

    return {
      unit: [...units].sort((a, b) => dist(a) - dist(b))[0] ?? null,
      reason: 'Gần nhất hiện trường',
    }
  }, [units, activeIncident, dist])

  const counts = useMemo(() => {
    let idle = 0
    let moving = 0
    let working = 0
    let specialist = 0
    let district = 0
    for (const u of units) {
      if (u.status === 'idle') idle += 1
      else if (u.status === 'moving') moving += 1
      else working += 1
      if (isDistrictGov(u)) district += 1
      else specialist += 1
    }
    return { idle, moving, working, specialist, district }
  }, [units])

  const assignedUnit = useMemo(() => {
    if (assignedUnitId) return units.find((u) => u.id === assignedUnitId) ?? null
    if (activeIncident?.assigned_department_code) {
      return units.find((u) => u.code === activeIncident.assigned_department_code) ?? null
    }
    return null
  }, [units, assignedUnitId, activeIncident])

  const focusedUnit = useMemo(() => {
    if (sel) {
      const picked = units.find((u) => u.id === sel)
      if (picked) return picked
    }
    if (assignedUnit) return assignedUnit
    if (suggest) return recommendation.unit
    return null
  }, [sel, units, assignedUnit, suggest, recommendation.unit])

  const highlightedUnit = useMemo(() => {
    if (assignedUnitId) return units.find((u) => u.id === assignedUnitId) ?? null
    if (suggest) return recommendation.unit
    return null
  }, [assignedUnitId, units, suggest, recommendation.unit])

  const focusLabel = useMemo(() => {
    if (!focusedUnit) return ''
    if (assignedUnit && focusedUnit.id === assignedUnit.id) return 'Đội đang phụ trách'
    if (recommendation.unit && focusedUnit.id === recommendation.unit.id) {
      return `Đội đề xuất · ${recommendation.reason}`
    }
    return isDistrictGov(focusedUnit) ? 'Đội đang xem · UBND Quận/Huyện' : 'Đội đang xem · Chuyên ngành'
  }, [focusedUnit, assignedUnit, recommendation])

  const visibleUnits = useMemo(() => {
    const filtered = units.filter((u) => {
      if (filter === 'specialist') return !isDistrictGov(u)
      if (filter === 'district') return isDistrictGov(u)
      if (filter === 'idle') return u.status === 'idle'
      return true
    })
    return [...filtered].sort((a, b) => {
      const aRec = recommendation.unit?.id === a.id ? 0 : 1
      const bRec = recommendation.unit?.id === b.id ? 0 : 1
      if (filter === 'all' && aRec !== bRec) return aRec - bRec
      return dist(a) - dist(b)
    })
  }, [units, filter, recommendation.unit, dist])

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
    const isHighlighted = highlightedUnit?.id === u.id
    const isSelected = sel === u.id
    return {
      id: u.id,
      name: u.name,
      status: u.status,
      lngLat: [u.lng, u.lat] as [number, number],
      selected: isSelected,
      highlighted: isHighlighted,
      dimmed: !!focusedUnit && focusedUnit.id !== u.id,
    }
  })

  const filterOptions: Array<{ id: UnitFilter; label: string; count: number }> = [
    { id: 'all', label: 'Tất cả', count: units.length },
    { id: 'specialist', label: 'Chuyên ngành', count: counts.specialist },
    { id: 'district', label: 'UBND', count: counts.district },
    { id: 'idle', label: 'Rảnh', count: counts.idle },
  ]

  return (
    <DispatcherShell
      title="Điều động đội"
      subtitle={
        activeIncident
          ? `${units.length} đơn vị (${counts.specialist} chuyên ngành · ${counts.district} UBND) · phiếu ${activeIncident.ticket_code}`
          : `${units.length} đơn vị hiện trường`
      }
      toast={toast}
      actions={
        <div className="flex items-center gap-2">
          <Button size="lg" variant="subtle" icon={RefreshCw} onClick={loadData} disabled={loading}>
            Làm mới
          </Button>
          {(suggest || sel || assignedUnitId) && (
            <Button
              size="lg"
              variant="subtle"
              icon={X}
              onClick={() => {
                setSuggest(false)
                setSel(null)
                setAssignedUnitId(null)
              }}
            >
              Bỏ chọn
            </Button>
          )}
          <Button
            size="lg"
            variant="hero"
            icon={Sparkles}
            disabled={!recommendation.unit}
            onClick={() => {
              if (!recommendation.unit) return
              setSuggest(true)
              setSel(recommendation.unit.id)
            }}
          >
            Gợi ý đội phù hợp
          </Button>
        </div>
      }
    >
      <div className="grid grid-cols-[1fr_400px] gap-4">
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
            onSelectFieldUnit={(id) => {
              setSel((prev) => (prev === id ? null : id))
            }}
            dispatchRoute={
              focusedUnit && activeIncident
                ? { from: [focusedUnit.lng, focusedUnit.lat], to: incidentLngLat }
                : null
            }
          />
          <div className="absolute bottom-4 left-4 z-10 flex gap-3 rounded-full bg-card px-4 py-2 shadow-card">
            {(Object.keys(meta) as Status[]).map((s) => (
              <span key={s} className="flex items-center gap-2 text-[12px] font-semibold">
                <span className={cn('size-2.5 rounded-full', meta[s].dot)} />
                {meta[s].label} {counts[s]}
              </span>
            ))}
          </div>
          {focusedUnit && (
            <div className="absolute top-4 left-4 z-10 flex max-w-[380px] animate-rise items-center gap-3 rounded-card bg-ink p-4 text-white shadow-card">
              <Crosshair size={20} className="shrink-0 text-done" {...ic} />
              <div className="min-w-0">
                <p className="text-[11px] font-medium text-white/70">{focusLabel}</p>
                <p className="truncate text-[14px] font-semibold">{focusedUnit.name}</p>
                <p className="mt-0.5 text-[12px] text-white/80 tabular-nums">
                  {dist(focusedUnit).toFixed(1)} km · ~{Math.max(3, Math.round(dist(focusedUnit) * 3))} phút di chuyển
                </p>
              </div>
            </div>
          )}
        </section>

        <aside className="flex h-[calc(100dvh-104px)] min-h-[480px] flex-col gap-3 rounded-card bg-surface p-3">
          {activeIncident && (
            <div ref={pickerRef} className="relative shrink-0 rounded-card bg-card p-3 shadow-card">
              <div className="flex items-center justify-between">
                <span className="text-[12px] font-semibold text-muted">Phiếu cần điều động</span>
                <span className="text-[11px] font-medium text-muted">{incidents.length} phiếu</span>
              </div>
              <button
                type="button"
                aria-expanded={pickerOpen}
                onClick={() => setPickerOpen((prev) => !prev)}
                className="mt-2 flex w-full items-start justify-between gap-2 rounded-tile bg-surface p-2.5 text-left transition hover:bg-surface/80"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[12px] font-bold text-ink tabular-nums">
                      {activeIncident.ticket_code}
                    </span>
                    <span
                      className={cn(
                        'rounded-full px-2 py-0.5 text-[10px] font-semibold',
                        incidentStatusMeta[activeIncident.status]?.cls ?? 'bg-card text-muted',
                      )}
                    >
                      {incidentStatusMeta[activeIncident.status]?.label ?? activeIncident.status}
                    </span>
                    <span
                      className={cn(
                        'rounded-full px-2 py-0.5 text-[10px] font-semibold',
                        priorityMeta[activeIncident.priority]?.cls ?? 'bg-card text-muted',
                      )}
                    >
                      {priorityMeta[activeIncident.priority]?.label ?? activeIncident.priority}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[13px] font-medium text-ink">
                    {activeIncident.title}
                  </p>
                  <p className="mt-0.5 flex items-center gap-1 truncate text-[11px] text-muted">
                    <MapPin size={11} className="shrink-0" {...ic} />
                    <span className="truncate">
                      {activeIncident.district || activeIncident.address_text}
                    </span>
                  </p>
                </div>
                <ChevronDown
                  size={16}
                  className={cn('mt-1 shrink-0 text-muted transition-transform', pickerOpen && 'rotate-180')}
                  {...ic}
                />
              </button>

              {pickerOpen && (
                <div className="absolute right-3 left-3 z-30 mt-1.5 max-h-72 overflow-y-auto rounded-card border border-line bg-card p-1.5 shadow-card">
                  {incidents.map((inc) => {
                    const selected = inc.id === activeIncident.id
                    return (
                      <button
                        key={inc.id}
                        type="button"
                        onClick={() => {
                          setSelectedIncidentId(inc.id)
                          setAssignedUnitId(null)
                          setSel(null)
                          setPickerOpen(false)
                        }}
                        className={cn(
                          'w-full rounded-tile p-2.5 text-left transition',
                          selected ? 'bg-ink text-white' : 'hover:bg-surface',
                        )}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[12px] font-bold tabular-nums">{inc.ticket_code}</span>
                          <span
                            className={cn(
                              'rounded-full px-2 py-0.5 text-[10px] font-semibold',
                              selected
                                ? 'bg-white/20 text-white'
                                : (incidentStatusMeta[inc.status]?.cls ?? 'bg-surface text-muted'),
                            )}
                          >
                            {incidentStatusMeta[inc.status]?.label ?? inc.status}
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-2 text-[12px] font-medium">{inc.title}</p>
                        <p
                          className={cn(
                            'mt-0.5 truncate text-[11px]',
                            selected ? 'text-white/75' : 'text-muted',
                          )}
                        >
                          {inc.district || inc.address_text}
                        </p>
                      </button>
                    )
                  })}
                </div>
              )}
            </div>
          )}

          <div className="flex shrink-0 flex-wrap gap-1.5 px-0.5">
            {filterOptions.map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setFilter(opt.id)}
                className={cn(
                  'inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[12px] font-semibold transition',
                  filter === opt.id
                    ? 'bg-ink text-white'
                    : 'bg-card text-muted shadow-card hover:text-ink',
                )}
              >
                {opt.label}
                <span
                  className={cn(
                    'tabular-nums text-[11px]',
                    filter === opt.id ? 'text-white/80' : 'text-muted/80',
                  )}
                >
                  {opt.count}
                </span>
              </button>
            ))}
          </div>

          <div className="flex shrink-0 items-center justify-between px-1.5">
            <h2 className="text-[14px] font-semibold text-ink">Danh sách đơn vị</h2>
            <span className="text-[11px] text-muted">
              {filter === 'all' ? 'Đề xuất lên đầu · theo km' : 'Sắp theo khoảng cách'}
            </span>
          </div>

          <div className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto pr-0.5">
            {loading && units.length === 0 ? (
              <div className="rounded-card bg-card p-4 text-[13px] text-muted shadow-card">
                Đang tải dữ liệu đội hiện trường…
              </div>
            ) : visibleUnits.length === 0 ? (
              <div className="rounded-card bg-card p-4 text-center text-[13px] text-muted shadow-card">
                Không có đơn vị nào phù hợp bộ lọc.
              </div>
            ) : (
              visibleUnits.map((u) => {
                const isRec = recommendation.unit?.id === u.id
                const isSel = sel === u.id
                const isAssigned =
                  assignedUnitId === u.id ||
                  activeIncident?.assigned_department_code === u.code
                const busy = dispatchingId === u.id
                const isDistrict = isDistrictGov(u)
                return (
                  <article
                    key={u.id}
                    onClick={() => setSel((prev) => (prev === u.id ? null : u.id))}
                    className={cn(
                      'cursor-pointer rounded-card bg-card p-3.5 shadow-card transition hover:bg-card/90',
                      isAssigned
                        ? 'ring-2 ring-done'
                        : isSel
                          ? 'ring-2 ring-ink'
                          : isRec && suggest && 'ring-2 ring-done',
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={cn(
                              'rounded-full px-2 py-0.5 text-[10px] font-semibold',
                              isDistrict ? 'bg-surface text-muted' : 'bg-ink/10 text-ink',
                            )}
                          >
                            {isDistrict ? 'UBND' : 'Chuyên ngành'}
                          </span>
                          {isAssigned && (
                            <span className="rounded-full bg-done/15 px-2 py-0.5 text-[10px] font-semibold text-done">
                              Đang phụ trách
                            </span>
                          )}
                          {isRec && !isAssigned && (
                            <span className="rounded-full bg-high/15 px-2 py-0.5 text-[10px] font-semibold text-high">
                              Đề xuất
                            </span>
                          )}
                        </div>
                        <h3 className="mt-1.5 line-clamp-2 text-[14px] font-semibold leading-snug">
                          {u.name}
                        </h3>
                        <p className="mt-0.5 truncate text-[12px] text-muted">{u.note}</p>
                      </div>
                      <span className="flex shrink-0 items-center gap-1.5 pt-0.5 text-[11px] font-semibold">
                        <span className={cn('size-2 rounded-full', meta[u.status].dot)} />
                        {meta[u.status].label}
                      </span>
                    </div>
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      <span className="inline-flex h-6 items-center gap-1 rounded-full bg-surface px-2.5 text-[11px] font-medium">
                        <Users size={11} {...ic} />
                        {u.on_shift_count !== undefined
                          ? `${u.on_shift_count}/${u.crew_count} đang trực`
                          : `${u.crew_count} kỹ thuật viên`}
                      </span>
                      <span className="inline-flex h-6 items-center gap-1 rounded-full bg-surface px-2.5 text-[11px] font-medium">
                        Đang giữ {u.active_incidents} phiếu
                      </span>
                    </div>
                    <div className="mt-3 flex items-center justify-between">
                      <span className="text-[12px] font-medium text-muted tabular-nums">
                        {dist(u).toFixed(1)} km · ~{Math.max(3, Math.round(dist(u) * 3))} phút
                      </span>
                      <div onClick={(ev) => ev.stopPropagation()}>
                        <Button
                          size="sm"
                          variant={isAssigned ? 'subtle' : u.status === 'idle' ? 'primary' : 'secondary'}
                          icon={Wrench}
                          disabled={isAssigned || busy || !activeIncident}
                          onClick={() => {
                            void dispatch(u)
                          }}
                        >
                          {busy
                            ? 'Đang gửi…'
                            : isAssigned
                              ? 'Đã giao'
                              : u.status === 'idle'
                                ? 'Điều động'
                                : 'Điều sang'}
                        </Button>
                      </div>
                    </div>
                  </article>
                )
              })
            )}
          </div>
        </aside>
      </div>
    </DispatcherShell>
  )
}
