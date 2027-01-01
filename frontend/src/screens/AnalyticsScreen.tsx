'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import { Activity, AlertTriangle, Clock, Download, MapPin, Smile, Target } from 'lucide-react'
import { Avatar, Button, EmptyState, ErrorState, IconChip, PillTab, Skeleton, cn, ic } from '../components/primitives'
import { MapBentoViewport, MetricBentoCard } from '../components/data'
import { AdminRail } from '../components/nav'
import { getTickets, remainingSec, useTicketVersion } from '../data/tickets'
import { API_BASE_URL, apiGetAnalyticsSummary, getAuthToken, getStoredUser, type ApiAnalyticsSummaryOut } from '../lib/backend-api'

type DistrictStat = {
  name: string
  x: number
  y: number
  lng: number
  lat: number
  count: number
  doneCount: number
  doneRate: number
}

const DISTRICT_CENTERS: { name: string; x: number; y: number; lng: number; lat: number }[] = [
  { name: 'Hải Châu', x: 48, y: 68, lng: 108.216, lat: 16.058 },
  { name: 'Thanh Khê', x: 48, y: 22, lng: 108.191, lat: 16.068 },
  { name: 'Sơn Trà', x: 70, y: 20, lng: 108.248, lat: 16.085 },
  { name: 'Ngũ Hành Sơn', x: 70, y: 72, lng: 108.252, lat: 16.002 },
  { name: 'Liên Chiểu', x: 22, y: 22, lng: 108.14, lat: 16.095 },
  { name: 'Cẩm Lệ', x: 25, y: 70, lng: 108.193, lat: 16.015 },
  { name: 'Hòa Vang', x: 14, y: 52, lng: 108.055, lat: 16.025 },
]

const PERIODS = ['7 ngày', '30 ngày']
const KIND_FILTERS: { id: 'all' | 'flood' | 'road' | 'tree' | 'trash' | 'light'; label: string }[] = [
  { id: 'all', label: 'Tất cả' },
  { id: 'flood', label: 'Ngập úng' },
  { id: 'road', label: 'Đường' },
  { id: 'tree', label: 'Cây đổ' },
  { id: 'trash', label: 'Rác' },
  { id: 'light', label: 'Đèn' },
]

export default function AnalyticsScreen() {
  const ticketVer = useTicketVersion()
  const [period, setPeriod] = useState(PERIODS[0])
  const [kindFilter, setKindFilter] = useState<'all' | 'flood' | 'road' | 'tree' | 'trash' | 'light'>('all')
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [sel, setSel] = useState('Hải Châu')
  const [nowMs, setNowMs] = useState(() => Date.now())
  const [summary, setSummary] = useState<ApiAnalyticsSummaryOut | null>(null)

  const loadSummary = useCallback(async () => {
    try {
      const res = await apiGetAnalyticsSummary()
      setSummary(res)
      setFailed(false)
    } catch {
      setFailed(true)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    queueMicrotask(() => {
      void loadSummary()
    })
  }, [loadSummary, ticketVer])

  const switchPeriod = (v: string) => {
    setPeriod(v)
    setNowMs(Date.now())
  }

  const allRealTickets = useMemo(() => {
    void ticketVer
    const days = period === PERIODS[0] ? 7 : 30
    const cutoff = nowMs - days * 86_400_000
    return getTickets().filter(
      (t) => t.submittedAt >= cutoff && (kindFilter === 'all' || t.kind === kindFilter),
    )
  }, [ticketVer, period, kindFilter, nowMs])

  const districtStats = useMemo<DistrictStat[]>(() => {
    return DISTRICT_CENTERS.map((dc) => {
      const inDist = allRealTickets.filter(
        (t) => t.district.trim().toLowerCase().includes(dc.name.toLowerCase()),
      )
      const count = inDist.length
      const doneCount = inDist.filter((t) =>
        ['RESOLVED', 'CONFIRMED', 'CLOSED'].includes(t.status),
      ).length
      const doneRate = count > 0 ? Math.round((doneCount / count) * 100) : 0
      return {
        ...dc,
        count,
        doneCount,
        doneRate,
      }
    })
  }, [allRealTickets])

  const totalIncidents = allRealTickets.length || summary?.total_incidents || 0
  const empty = totalIncidents === 0

  const slaComplianceRate = useMemo(() => {
    if (allRealTickets.length > 0) {
      const within = allRealTickets.filter((t) => remainingSec(t) >= 0).length
      return Math.round((within / allRealTickets.length) * 100)
    }
    return Math.round(summary?.sla_compliance?.compliance_rate ?? 0)
  }, [allRealTickets, summary])

  const avgResolutionMinutes = useMemo(() => {
    const resolved = allRealTickets.filter(
      (t) => ['RESOLVED', 'CONFIRMED', 'CLOSED'].includes(t.status) && t.at.RESOLVED,
    )
    if (resolved.length > 0) {
      const sumMin = resolved.reduce(
        (acc, t) => acc + Math.max(1, Math.round(((t.at.RESOLVED ?? t.submittedAt) - t.submittedAt) / 60000)),
        0,
      )
      return Math.round(sumMin / resolved.length)
    }
    return Math.round(summary?.avg_resolution_time_minutes ?? 0)
  }, [allRealTickets, summary])

  const satisfactionScore = useMemo(() => {
    const rated = allRealTickets.filter((t) => typeof t.rated === 'number' && t.rated > 0)
    if (rated.length > 0) {
      const avgStars = rated.reduce((s, t) => s + (t.rated ?? 5), 0) / rated.length
      return Math.round(avgStars * 20)
    }
    if (summary?.satisfaction_score) return Math.round(summary.satisfaction_score)
    const completed = allRealTickets.filter((t) => ['CONFIRMED', 'CLOSED'].includes(t.status))
    return completed.length > 0 ? 100 : 0
  }, [allRealTickets, summary])

  const current = districtStats.find((d) => d.name === sel) ?? districtStats[0]
  const activeDistricts = districtStats.filter((d) => d.count > 0)
  const avgCompletion =
    activeDistricts.length > 0
      ? Math.round(activeDistricts.reduce((s, d) => s + d.doneRate, 0) / activeDistricts.length)
      : 0
  const lowest =
    activeDistricts.length > 0
      ? activeDistricts.reduce((a, b) => (b.doneRate < a.doneRate ? b : a)).name
      : ''

  const pick = (x: number, y: number) => {
    const n = districtStats.reduce((a, b) =>
      Math.hypot(b.x - x, b.y - y) < Math.hypot(a.x - x, a.y - y) ? b : a,
    )
    setSel(n.name)
  }

  const body = failed ? (
    <div className="flex flex-1 items-center justify-center">
      <div className="rounded-card bg-card p-8 text-center shadow-card">
        <ErrorState text="Không tải được số liệu" />
        <Button variant="subtle" onClick={() => { setLoading(true); void loadSummary() }}>
          Thử lại
        </Button>
      </div>
    </div>
  ) : (
    <>
      <div className="grid grid-cols-4 gap-4">
        <MetricBentoCard
          title="Tổng sự cố"
          value={totalIncidents}
          icon={Activity}
          chart="bars"
          series={districtStats.map((d) => Math.max(1, d.count))}
          caption={period}
          state={loading ? 'loading' : 'normal'}
        />
        <MetricBentoCard
          dark
          title="Đúng hạn SLA"
          value={slaComplianceRate}
          suffix="%"
          icon={Target}
          chart="spark"
          series={[80, 90, 95, 100, Math.max(1, slaComplianceRate)]}
          caption={period}
          state={loading ? 'loading' : 'normal'}
        />
        <MetricBentoCard
          title="Giải quyết TB"
          value={avgResolutionMinutes}
          suffix=" phút"
          icon={Clock}
          chart="spark"
          series={[15, 25, 20, 18, Math.max(1, avgResolutionMinutes)]}
          caption={period}
          state={loading ? 'loading' : 'normal'}
        />
        <MetricBentoCard
          title="Hài lòng"
          value={satisfactionScore}
          suffix="/100"
          icon={Smile}
          tone="done"
          chart="bars"
          series={[80, 85, 90, 95, Math.max(1, satisfactionScore)]}
          caption={period}
          state={loading ? 'loading' : 'normal'}
        />
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-[1fr_440px] gap-4">
        <section className="relative overflow-hidden rounded-card shadow-card">
          <MapBentoViewport
            fill
            detailed
            controls="bottom"
            state={loading ? 'loading' : 'normal'}
            pins={allRealTickets.map((t) => ({
              x: t.x,
              y: t.y,
              lat: t.gps.lat,
              lng: t.gps.lng,
              level: ['CONFIRMED', 'CLOSED'].includes(t.status) ? 'done' : t.priority,
            }))}
            onPick={pick}
          />
          <div className="absolute top-4 left-4 right-4 z-10 flex flex-wrap items-center justify-between gap-2 pointer-events-none">
            <div className="pointer-events-auto flex items-center gap-2 rounded-full bg-card/95 p-1 pr-4 shadow-card backdrop-blur-md">
              <IconChip icon={MapPin} tone="ink" size={32} />
              <span className="text-[14px] font-semibold">Bản đồ phân bố sự cố ({totalIncidents})</span>
            </div>
            <div className="pointer-events-auto flex flex-wrap items-center gap-1.5 rounded-full bg-card/95 p-1 shadow-card backdrop-blur-md">
              {KIND_FILTERS.map((kf) => (
                <button
                  key={kf.id}
                  onClick={() => setKindFilter(kf.id)}
                  className={cn(
                    'h-7 rounded-full px-3 text-[12px] font-semibold transition',
                    kindFilter === kf.id ? 'bg-ink text-white' : 'text-muted hover:bg-surface hover:text-ink',
                  )}
                >
                  {kf.label}
                </button>
              ))}
            </div>
          </div>
          {!loading && current && (
            <div
              key={current.name + period}
              className="absolute bottom-4 left-4 flex animate-rise items-center gap-4 rounded-card bg-card p-4 shadow-card"
            >
              <IconChip icon={AlertTriangle} tone={current.count > 0 ? 'urgent' : 'neutral'} size={48} />
              <div>
                <p className="text-[16px] font-semibold">{current.name}</p>
                <p className="mt-1 text-[12px] text-muted tabular-nums">
                  {current.count} sự cố · {current.doneRate}% hoàn thành ({current.doneCount}/{current.count})
                </p>
              </div>
            </div>
          )}
        </section>

        <section
          className="animate-rise flex flex-col rounded-card bg-card p-6 shadow-card"
          style={{ animationDelay: '100ms' }}
        >
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-[16px] font-semibold">Hoàn thành theo Quận/Huyện</h2>
            <span className="inline-flex h-6 items-center rounded-full bg-surface px-3 text-[12px] font-semibold tabular-nums">
              TB {avgCompletion}%
            </span>
          </div>
          {loading ? (
            <div className="flex flex-1 items-end gap-3">
              {districtStats.map((d) => (
                <Skeleton key={d.name} className="h-[75%] flex-1 rounded-full" />
              ))}
            </div>
          ) : empty ? (
            <div className="flex flex-1 items-center justify-center">
              <EmptyState icon={Activity} text="Chưa có sự cố nào trong kỳ" />
            </div>
          ) : (
            <div className="flex flex-1 items-stretch gap-2.5">
              {districtStats.map((d) => {
                const on = d.name === sel
                return (
                  <button
                    key={d.name}
                    onClick={() => setSel(d.name)}
                    onMouseEnter={() => setSel(d.name)}
                    className="group flex flex-1 flex-col items-center gap-2"
                  >
                    <span
                      className={cn(
                        'text-[11px] font-semibold tabular-nums transition',
                        on ? 'text-accent' : 'text-muted',
                      )}
                    >
                      {d.count > 0 ? `${d.doneRate}%` : `${d.count} vụ`}
                    </span>
                    <span className="relative flex w-full flex-1 items-end overflow-hidden rounded-full bg-surface">
                      <span
                        className={cn(
                          'w-full rounded-full transition-all duration-700 ease-out group-hover:opacity-90',
                          on ? 'bg-accent' : d.count > 0 ? 'bg-ink' : 'bg-low/40',
                        )}
                        style={{ height: `${d.count > 0 ? Math.max(12, d.doneRate) : 6}%` }}
                      />
                    </span>
                    <span
                      className={cn(
                        'h-8 text-center text-[11px] leading-4 transition',
                        on ? 'font-semibold text-ink' : 'text-muted',
                      )}
                    >
                      {d.name}
                    </span>
                  </button>
                )
              })}
            </div>
          )}
          {!loading && !empty && sel === lowest && lowest !== '' && (
            <p className="mt-3 flex items-center gap-2 text-[12px] text-muted">
              <AlertTriangle size={14} {...ic} />
              Tỷ lệ hoàn thành thấp nhất trong {period}
            </p>
          )}
        </section>
      </div>
    </>
  )

  return (
    <div className="fixed inset-0 overflow-auto bg-page">
      <div className="mx-auto flex h-dvh min-h-[660px] w-full max-w-[1440px] gap-4 p-4">
        <div className="shrink-0">
          <AdminRail />
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-4">
          <header className="flex items-center justify-between">
            <div className="animate-rise">
              <h1 className="text-[24px] font-bold">Bảng chỉ số</h1>
              <p className="mt-1 text-[12px] text-muted">
                Số liệu thời gian thực từ PostgreSQL ({totalIncidents} phiếu sự cố thật)
              </p>
            </div>
            <div className="flex items-center gap-4">
              <Button
                variant="subtle"
                icon={Download}
                onClick={async () => {
                  const token = getAuthToken()
                  const res = await fetch(`${API_BASE_URL}/api/v1/incidents/analytics/export`, {
                    headers: token ? { Authorization: `Bearer ${token}` } : {},
                  })
                  if (!res.ok) return
                  const blob = await res.blob()
                  const url = URL.createObjectURL(blob)
                  const a = document.createElement('a')
                  a.href = url
                  a.download = 'danang_incidents_report.csv'
                  a.click()
                  URL.revokeObjectURL(url)
                }}
              >
                Xuất CSV
              </Button>
              <PillTab tone="ink" items={PERIODS} value={period} onChange={switchPeriod} />
              <a href="/profile" aria-label="Hồ sơ">
                <Avatar name={getStoredUser()?.full_name || 'Quản trị hệ thống'} size={48} online />
              </a>
            </div>
          </header>
          {body}
        </div>
      </div>
    </div>
  )
}
