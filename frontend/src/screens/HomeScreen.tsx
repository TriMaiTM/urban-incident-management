'use client'

import { useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { CheckCircle2, ChevronUp, History, Plus, Search, Siren, Users, Wrench, X } from 'lucide-react'
import { Button, EmptyState, ErrorState, IconChip, Toast, cn, ic, type Level } from '../components/primitives'
import { CivicSpotLockup } from '../components/BrandLogo'
import { IncidentListItem, InputField, MapBentoViewport, MetricBentoCard } from '../components/data'
import { CitizenTabBar, TopPillNav } from '../components/nav'
import {
  agoText,
  getTickets,
  isInitialBackendSyncDone,
  levelOf,
  upsertBackendIncident,
  useTicketVersion,
  type Ticket,
} from '../data/tickets'
import { apiGetIncidentDetail, apiVoteDuplicate } from '../lib/backend-api'
import { build7DaySeries } from './citizenData'

export type Kind = 'road' | 'flood' | 'tree' | 'trash' | 'light'
export type Incident = {
  code: string
  title: string
  address: string
  district: string
  time: string
  submittedAt: number
  completedAt?: number
  status: Ticket['status']
  kind: Kind
  level: Level
  x: number
  y: number
  lat: number
  lng: number
  supporters: number
  imageUrl?: string
}
export const kindLabel: Record<Kind, string> = {
  road: 'Đường',
  flood: 'Ngập úng',
  tree: 'Cây đổ',
  trash: 'Rác',
  light: 'Đèn',
}

const SEVEN_DAYS_MS = 7 * 86_400_000
const THIRTY_DAYS_MS = 30 * 86_400_000

const toIncident = (t: Ticket): Incident => ({
  code: t.id,
  title: t.title,
  address: t.address || `${t.district}, Đà Nẵng`,
  district: t.district,
  time: agoText(t.submittedAt),
  submittedAt: t.submittedAt,
  completedAt: t.at.CLOSED ?? t.at.CONFIRMED ?? t.at.RESOLVED,
  status: t.status,
  kind: t.kind,
  level: levelOf(t),
  x: t.x,
  y: t.y,
  lat: t.gps.lat,
  lng: t.gps.lng,
  supporters: t.supporters,
  imageUrl: t.imageUrl,
})

/** Sự cố công khai (không gồm phiếu bị từ chối), đọc từ nguồn dữ liệu chung. */
export const getIncidents = (): Incident[] =>
  getTickets()
    .filter((t) => t.status !== 'REJECTED')
    .map(toIncident)

export const incidents: Incident[] = getIncidents()

export const districts = ['Tất cả quận', 'Hải Châu', 'Thanh Khê', 'Sơn Trà', 'Ngũ Hành Sơn', 'Liên Chiểu', 'Cẩm Lệ', 'Hòa Vang']
export const kinds = ['Tất cả loại', ...Object.values(kindLabel)]
export const statuses = ['Mọi tình trạng', 'Đang xử lý', 'Hoàn tất']

function useMedia(q: string) {
  const [m, setM] = useState(() => (typeof window !== 'undefined' ? window.matchMedia(q).matches : false))
  useEffect(() => {
    const mq = window.matchMedia(q)
    const f = () => setM(mq.matches)
    mq.addEventListener('change', f)
    return () => mq.removeEventListener('change', f)
  }, [q])
  return m
}

function FilterBar({
  district,
  kind,
  status,
  onDistrict,
  onKind,
  onStatus,
  showAllHistory,
  onToggleHistory,
}: {
  district: string
  kind: string
  status: string
  onDistrict: (v: string) => void
  onKind: (v: string) => void
  onStatus: (v: string) => void
  showAllHistory: boolean
  onToggleHistory: () => void
}) {
  return (
    <div className="no-scrollbar flex gap-2 overflow-x-auto md:overflow-visible">
      <div className="w-[136px] shrink-0 rounded-full shadow-card md:w-[150px]">
        <InputField pill kind="select" placeholder="Quận" value={district} options={districts} onChange={onDistrict} />
      </div>
      <div className="w-[126px] shrink-0 rounded-full shadow-card md:w-[140px]">
        <InputField pill kind="select" placeholder="Loại" value={kind} options={kinds} onChange={onKind} />
      </div>
      <div className="w-[146px] shrink-0 rounded-full shadow-card md:w-[160px]">
        <InputField pill kind="select" placeholder="Tình trạng" value={status} options={statuses} onChange={onStatus} />
      </div>
      <button
        type="button"
        onClick={onToggleHistory}
        className={cn(
          'inline-flex h-10 shrink-0 items-center gap-1.5 rounded-full px-3.5 text-[12px] font-semibold shadow-card transition',
          showAllHistory ? 'bg-ink text-white' : 'bg-card text-ink hover:bg-surface',
        )}
      >
        <History size={14} {...ic} />
        {showAllHistory ? 'Tất cả lịch sử' : '7 ngày gần nhất'}
      </button>
    </div>
  )
}

function PinDetailCard({
  item,
  supporters,
  voting,
  voted,
  onJoin,
  onClose,
}: {
  item: Incident
  supporters: number
  voting: boolean
  voted: boolean
  onJoin: () => void
  onClose: () => void
}) {
  return (
    <section key={item.code} className="animate-rise rounded-card bg-card p-3 shadow-card md:p-4">
      <div className="mb-2 flex items-center justify-between gap-2 md:mb-3">
        <h2 className="text-[15px] font-semibold tabular-nums md:text-[16px]">{item.code}</h2>
        <Button size="sm" variant="subtle" icon={X} onClick={onClose} />
      </div>
      <IncidentListItem
        layout="card"
        kind={item.kind}
        imageUrl={item.imageUrl}
        title={item.title}
        address={item.address}
        time={item.time}
        level={item.level}
      />
      <div className="mt-3 flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-[14px] font-semibold">
          <IconChip icon={Users} size={32} />
          {supporters}
        </span>
        <div className="flex gap-2">
          {item.level !== 'done' && (
            <Button size="sm" variant="subtle" loading={voting} disabled={voted || voting} onClick={onJoin}>
              {voted ? 'Đã xác nhận' : 'Tôi cũng gặp'}
            </Button>
          )}
          <Button size="sm" onClick={() => { window.location.href = `/tracking/${item.code}` }}>
            Xem tiến độ
          </Button>
        </div>
      </div>
    </section>
  )
}

export default function HomeScreen() {
  const desktop = useMedia('(min-width: 768px)')
  const [failed, setFailed] = useState(false)
  const [district, setDistrict] = useState('Tất cả quận')
  const [kind, setKind] = useState('Tất cả loại')
  const [status, setStatus] = useState('Mọi tình trạng')
  const [showAllHistory, setShowAllHistory] = useState(false)
  const [query, setQuery] = useState('')
  const [sel, setSel] = useState<string | null>(null)
  const [zoom, setZoom] = useState(1)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [serverCounts, setServerCounts] = useState<Record<string, number>>({})
  const [votedMap, setVotedMap] = useState<Record<string, boolean>>({})
  const [votingCode, setVotingCode] = useState<string | null>(null)
  const [toast, setToast] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)
  const [lookupError, setLookupError] = useState<string | null>(null)
  const [resetKey, setResetKey] = useState(0)
  const [nowMs, setNowMs] = useState(() => Date.now())

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 60_000)
    return () => window.clearInterval(id)
  }, [])

  const version = useTicketVersion()
  const loading = version === 0 && !isInitialBackendSyncDone()

  const showToast = (kindTone: 'success' | 'error', text: string) => {
    setToast({ kind: kindTone, text })
    setTimeout(() => setToast(null), 2600)
  }

  const all = useMemo(() => {
    void version
    return getIncidents()
  }, [version])

  const stat = useMemo(() => {
    void version
    const cutoff = nowMs - THIRTY_DAYS_MS
    const ts = getTickets().filter((t) => t.submittedAt >= cutoff)
    const freshList = ts.filter((t) => ['SUBMITTED', 'TRIAGED'].includes(t.status))
    const workingList = ts.filter((t) => ['ASSIGNED', 'IN_PROGRESS', 'REOPENED', 'RESOLVED'].includes(t.status))
    const closedList = ts.filter((t) => ['CONFIRMED', 'CLOSED'].includes(t.status))
    return {
      fresh: freshList.length,
      working: workingList.length,
      closed: closedList.length,
      freshSeries: build7DaySeries(freshList.map((t) => t.submittedAt)),
      workingSeries: build7DaySeries(workingList.map((t) => t.submittedAt)),
      closedSeries: build7DaySeries(closedList.map((t) => t.at.CLOSED ?? t.at.CONFIRMED ?? t.submittedAt)),
    }
  }, [version, nowMs])

  const list = useMemo(() => {
    const sevenDaysAgo = nowMs - SEVEN_DAYS_MS
    return all.filter((i) => {
      const isDone = i.level === 'done'
      if (!showAllHistory && status !== 'Hoàn tất' && isDone) {
        const refTime = i.completedAt ?? i.submittedAt
        if (refTime < sevenDaysAgo && sel !== i.code) return false
      }
      return (
        (district === 'Tất cả quận' || i.district === district) &&
        (kind === 'Tất cả loại' || kindLabel[i.kind] === kind) &&
        (status === 'Mọi tình trạng' || (status === 'Hoàn tất' ? isDone : !isDone))
      )
    })
  }, [all, district, kind, status, showAllHistory, sel, nowMs])

  const code = query.trim().toUpperCase()
  useEffect(() => {
    if (!code) return
    const localMatch = all.find((i) => i.code === code)
    if (localMatch) {
      queueMicrotask(() => {
        setLookupError(null)
        setSel(localMatch.code)
      })
      return
    }
    if (/^DN-\d{6}-[A-Z0-9]{4}$/.test(code)) {
      let active = true
      apiGetIncidentDetail(code)
        .then((detail) => {
          if (!active) return
          const mapped = upsertBackendIncident(detail)
          setShowAllHistory(true)
          setSel(mapped.id)
          setLookupError(null)
        })
        .catch(() => {
          if (active) setLookupError('Mã không tồn tại')
        })
      return () => {
        active = false
      }
    }
    if (code.length >= 14) {
      queueMicrotask(() => setLookupError('Mã không tồn tại'))
    }
  }, [code, all])

  const selected = list.find((i) => i.code === sel) ?? all.find((i) => i.code === sel) ?? null
  const clearFilters = () => {
    setDistrict('Tất cả quận')
    setKind('Tất cả loại')
    setStatus('Mọi tình trạng')
    setShowAllHistory(false)
    setResetKey((k) => k + 1)
  }
  const choose = (c: string) => {
    setSel(c)
    setSheetOpen(false)
  }

  const join = async () => {
    if (!selected || votingCode || votedMap[selected.code]) return
    const targetCode = selected.code
    setVotingCode(targetCode)
    try {
      const res = await apiVoteDuplicate(targetCode)
      setServerCounts((prev) => ({ ...prev, [targetCode]: res.duplicate_count }))
      setVotedMap((prev) => ({ ...prev, [targetCode]: true }))
      showToast('success', 'Đã xác nhận cùng gặp sự cố')
    } catch (err) {
      showToast('error', err instanceof Error ? err.message : 'Không thể xác nhận trùng lặp lúc này.')
    } finally {
      setVotingCode(null)
    }
  }

  const goReport = () => {
    window.location.href = '/report'
  }

  const search = (
    <div className="rounded-full shadow-card md:w-[300px]">
      <InputField
        kind="search"
        placeholder="Tìm mã phiếu"
        value={query}
        onChange={(v) => {
          setQuery(v)
          setLookupError(null)
        }}
        error={lookupError ?? undefined}
      />
    </div>
  )
  const filters = (
    <FilterBar
      key={resetKey}
      district={district}
      kind={kind}
      status={status}
      onDistrict={setDistrict}
      onKind={setKind}
      onStatus={setStatus}
      showAllHistory={showAllHistory}
      onToggleHistory={() => setShowAllHistory((v) => !v)}
    />
  )
  const metrics = (
    <>
      <div className="grid grid-cols-3 gap-1.5 md:hidden">
        <div className="rounded-tile bg-ink px-2.5 py-1.5 text-white shadow-card">
          <p className="truncate text-[10px] font-medium text-white/75">Tiếp nhận</p>
          <p className="text-[17px] leading-tight font-bold tabular-nums">{stat.fresh}</p>
        </div>
        <div className="rounded-tile bg-card/95 px-2.5 py-1.5 text-ink shadow-card backdrop-blur-sm">
          <p className="flex items-center gap-1 truncate text-[10px] font-medium text-muted">
            <span className="size-1.5 shrink-0 rounded-full bg-high" />
            <span className="truncate">Đang xử lý</span>
          </p>
          <p className="text-[17px] leading-tight font-bold tabular-nums">{stat.working}</p>
        </div>
        <div className="rounded-tile bg-card/95 px-2.5 py-1.5 text-ink shadow-card backdrop-blur-sm">
          <p className="flex items-center gap-1 truncate text-[10px] font-medium text-muted">
            <span className="size-1.5 shrink-0 rounded-full bg-done" />
            <span className="truncate">Hoàn tất</span>
          </p>
          <p className="text-[17px] leading-tight font-bold tabular-nums">{stat.closed}</p>
        </div>
      </div>
      <div className="hidden md:grid md:w-[640px] md:grid-cols-3 md:gap-4">
        <MetricBentoCard compact dark title="Tiếp nhận (30 ngày)" value={stat.fresh} icon={Plus} chart="bars" series={stat.freshSeries} caption="30 ngày qua" />
        <MetricBentoCard compact title="Đang xử lý" value={stat.working} icon={Wrench} tone="high" chart="spark" series={stat.workingSeries} caption="30 ngày qua" />
        <MetricBentoCard compact title="Đã hoàn tất" value={stat.closed} icon={CheckCircle2} tone="done" chart="bars" series={stat.closedSeries} caption="30 ngày qua" />
      </div>
    </>
  )

  const emptyBlock = !loading && !failed && list.length === 0 && (
    <div className="animate-rise absolute top-1/2 left-1/2 z-20 w-[300px] -translate-x-1/2 -translate-y-1/2 rounded-card bg-card p-6 text-center shadow-card">
      <EmptyState icon={Search} text="Không có sự cố" />
      <div className="mt-2 flex justify-center">
        <Button variant="subtle" onClick={clearFilters}>Xóa lọc</Button>
      </div>
    </div>
  )
  const errorBlock = failed && (
    <div className="absolute inset-0 z-20 flex items-center justify-center bg-card/70 backdrop-blur-sm">
      <div className="animate-rise rounded-card bg-card p-6 text-center shadow-card">
        <ErrorState text="Không tải được bản đồ" />
        <Button onClick={() => setFailed(false)}>Thử lại</Button>
      </div>
    </div>
  )
  const loadingBlock = loading && (
    <div className="absolute inset-0 z-20 flex items-center justify-center bg-card/50 backdrop-blur-sm">
      <div className="size-12 animate-spin rounded-full border-4 border-card border-t-ink" />
    </div>
  )

  const hero = (
    <span className="relative inline-flex">
      <span className="pointer-events-none absolute -inset-1 animate-pulse-halo rounded-full bg-accent/70 blur-md" />
      <Button variant="hero" size="lg" icon={Siren} onClick={goReport}>Báo sự cố ngay</Button>
    </span>
  )

  const selectedIdx = selected ? list.findIndex((x) => x.code === selected.code) : -1

  return (
    <div className="fixed inset-0 overflow-hidden bg-page">
      <div className="absolute inset-0 [&>div]:rounded-none">
        <MapBentoViewport
          fill
          image="/danang-map.png"
          controls={desktop ? 'bottom-left' : 'middle-right'}
          pins={list}
          selectedPin={selectedIdx >= 0 ? selectedIdx : undefined}
          onPinClick={(i) => setSel(list[i].code)}
          zoom={zoom}
          onZoom={(d) => setZoom((z) => (d === 0 ? 1 : Math.min(2, Math.max(1, z + d * 0.3))))}
          onPick={() => setSel(null)}
        />
      </div>
      <div className="pointer-events-none absolute inset-x-0 top-0 h-44 bg-gradient-to-b from-page/80 to-transparent" />

      <div className="pointer-events-none absolute inset-x-0 top-0 flex flex-col gap-2 px-3 pt-[max(0.75rem,env(safe-area-inset-top))] pb-2 md:gap-3 md:p-6 [&>*]:pointer-events-auto">
        {desktop && <TopPillNav active={0} />}
        {desktop ? (
          <div className="flex flex-col gap-2 md:flex-row md:items-start md:gap-3">
            {search}
            {filters}
          </div>
        ) : (
          <>
            <div className="flex items-center gap-2">
              <Link
                href="/"
                aria-label="CivicSpot Đà Nẵng"
                className="shrink-0 drop-shadow-[0_1px_6px_rgba(255,255,255,0.9)]"
              >
                <CivicSpotLockup size="sm" variant="light" />
              </Link>
              <div className="min-w-0 flex-1">{search}</div>
            </div>
            {filters}
          </>
        )}
        {metrics}
      </div>

      {loadingBlock}
      {errorBlock}
      {emptyBlock}

      {selected && (
        <div
          className={cn(
            'absolute z-30',
            desktop
              ? 'top-[210px] right-6 w-[380px]'
              : 'inset-x-3 bottom-[calc(84px+env(safe-area-inset-bottom))]',
          )}
        >
          <PinDetailCard
            item={selected}
            supporters={serverCounts[selected.code] ?? selected.supporters}
            voting={votingCode === selected.code}
            voted={Boolean(votedMap[selected.code])}
            onJoin={() => void join()}
            onClose={() => setSel(null)}
          />
        </div>
      )}
      {toast && (
        <div className="absolute top-24 left-1/2 z-40 -translate-x-1/2 animate-rise md:top-28">
          <Toast kind={toast.kind} text={toast.text} />
        </div>
      )}

      {desktop ? (
        <div className="absolute bottom-6 left-1/2 z-20 -translate-x-1/2">{hero}</div>
      ) : (
        <>
          <div className={cn('absolute bottom-[calc(210px+env(safe-area-inset-bottom))] left-1/2 z-20 -translate-x-1/2 transition duration-300', (sheetOpen || !!selected) && 'pointer-events-none translate-y-4 opacity-0')}>{hero}</div>
          {!selected && (
            <div
              className="fixed inset-x-0 bottom-[calc(76px+env(safe-area-inset-bottom))] z-30 flex flex-col rounded-t-[20px] bg-page shadow-[0_-8px_32px_rgba(0,0,0,0.12)] transition-[height] duration-500 ease-out"
              style={{ height: sheetOpen ? 'calc(100dvh - 180px - env(safe-area-inset-bottom))' : 122 }}
            >
              <button onClick={() => setSheetOpen(!sheetOpen)} aria-label="Mở danh sách" className="flex shrink-0 items-center justify-between px-4 py-2.5">
                <span className="text-[15px] font-semibold">Sự cố gần đây</span>
                <span className="flex h-6 items-center gap-2 rounded-full bg-card px-3 text-[12px] font-semibold shadow-card">
                  {list.length}
                  <ChevronUp size={14} {...ic} className={cn('transition duration-500', sheetOpen && 'rotate-180')} />
                </span>
              </button>
              <div className="flex flex-1 flex-col gap-2 overflow-y-auto px-3 pb-3">
                {loading && [0, 1, 2].map((i) => <IncidentListItem key={i} state="loading" kind="road" title="" address="" time="" level="low" />)}
                {!loading && failed && <IncidentListItem state="error" kind="road" title="" address="" time="" level="low" />}
                {!loading && !failed && list.length === 0 && (
                  <div className="rounded-card bg-card">
                    <EmptyState icon={Search} text="Không có sự cố" />
                    <div className="flex justify-center pb-4">
                      <Button variant="subtle" onClick={clearFilters}>Xóa lọc</Button>
                    </div>
                  </div>
                )}
                {!loading && !failed && list.map((i) => (
                  <div key={i.code} role="button" onClick={() => choose(i.code)} className="animate-rise min-w-0">
                    <IncidentListItem kind={i.kind} imageUrl={i.imageUrl} title={i.title} address={i.address} time={i.time} level={i.level} status={sel === i.code ? 'selected' : 'default'} />
                  </div>
                ))}
              </div>
            </div>
          )}
          <div className="fixed inset-x-0 bottom-0 z-40 flex justify-center px-3 pt-1 pb-[max(0.75rem,env(safe-area-inset-bottom))]"><CitizenTabBar /></div>
        </>
      )}
    </div>
  )
}
