'use client'

import { useMemo, useState } from 'react'
import { Clock, FilterX, Image as ImageIcon, LayoutGrid, Map as MapIcon, MapPin, Users, X } from 'lucide-react'
import { Button, Dropdown, EmptyState, Skeleton, StatusPill, cn, ic } from '../components/primitives'
import { InputField, MapBentoViewport } from '../components/data'
import CitizenShell from './CitizenShell'
import { districts, getIncidents, kindLabel, kinds, statuses, type Incident } from './HomeScreen'
import { isInitialBackendSyncDone, useTicketVersion } from '../data/tickets'

function Card({ i, top }: { i: Incident; top: boolean }) {
  return (
    <a
      href={`/tracking/${i.code}`}
      className={cn(
        'group animate-rise block overflow-hidden rounded-card p-2 shadow-card transition hover:-translate-y-1',
        top ? 'bg-ink text-white' : 'bg-card',
      )}
    >
      <div className="relative h-36 overflow-hidden rounded-tile bg-surface md:h-40">
        {i.imageUrl ? (
          <img
            src={i.imageUrl}
            alt={i.title}
            className="size-full object-cover transition duration-500 group-hover:scale-105"
          />
        ) : (
          <div className="flex size-full items-center justify-center text-muted">
            <ImageIcon size={28} {...ic} />
          </div>
        )}
        <div className="absolute top-2 left-2 flex gap-1.5">
          <StatusPill level={i.level} />
        </div>
        <span className="absolute right-2 bottom-2 rounded-full bg-card px-2.5 py-1 text-[12px] font-semibold text-ink">
          {kindLabel[i.kind]}
        </span>
      </div>
      <div className="p-2.5 md:p-3">
        <p className={cn('text-[12px] font-semibold tabular-nums', top ? 'text-white/60' : 'text-muted')}>
          {i.code}
        </p>
        <h3 className="mt-0.5 line-clamp-2 text-[15px] leading-snug font-semibold md:text-[16px]">{i.title}</h3>
        <p className={cn('mt-2 flex items-center gap-1 truncate text-[12px]', top ? 'text-white/70' : 'text-muted')}>
          <MapPin size={12} {...ic} className="shrink-0" />
          <span className="truncate">{i.address}</span>
        </p>
        <div className="mt-3 flex items-center justify-between">
          <span className={cn('flex items-center gap-1 text-[12px]', top ? 'text-white/70' : 'text-muted')}>
            <Clock size={12} {...ic} />
            {i.time} trước
          </span>
          <span
            className={cn(
              'inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-[12px] font-semibold tabular-nums',
              top ? 'bg-accent text-white' : 'bg-surface',
            )}
          >
            <Users size={14} {...ic} />
            Cùng gặp {i.supporters}
          </span>
        </div>
        {top && <p className="mt-3 text-[12px] font-semibold text-white/70">Nhiều người xác nhận nhất</p>}
      </div>
    </a>
  )
}

export default function IncidentListScreen() {
  const [view, setView] = useState<'grid' | 'map'>('grid')
  const [district, setDistrict] = useState(districts[0])
  const [kind, setKind] = useState(kinds[0])
  const [status, setStatus] = useState(statuses[0])
  const [search, setSearch] = useState('')
  const [sel, setSel] = useState<number | undefined>()
  const version = useTicketVersion()
  const loading = version === 0 && !isInitialBackendSyncDone()

  const list = useMemo(() => {
    void version
    const q = search.trim().toLowerCase()
    return getIncidents().filter((i) => {
      if (district !== districts[0] && i.district !== district) return false
      if (kind !== kinds[0] && kindLabel[i.kind] !== kind) return false
      if (status !== statuses[0] && (status === 'Hoàn tất' ? i.level !== 'done' : i.level === 'done')) return false
      if (
        q &&
        !i.code.toLowerCase().includes(q) &&
        !i.title.toLowerCase().includes(q) &&
        !i.address.toLowerCase().includes(q)
      ) {
        return false
      }
      return true
    })
  }, [district, kind, status, search, version])

  const topCode = list.length ? list.reduce((a, b) => (b.supporters > a.supporters ? b : a)).code : ''
  const clear = () => {
    setDistrict(districts[0])
    setKind(kinds[0])
    setStatus(statuses[0])
    setSearch('')
    setSel(undefined)
  }
  const picked = sel !== undefined ? list[sel] : undefined

  const seg = (v: 'grid' | 'map', I: typeof MapIcon, label: string) => (
    <button
      onClick={() => {
        setView(v)
        setSel(undefined)
      }}
      className={cn(
        'inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[12px] font-semibold transition',
        view === v ? 'bg-ink text-white' : 'text-muted hover:text-ink',
      )}
    >
      <I size={14} {...ic} />
      {label}
    </button>
  )

  const viewToggle = (
    <div className="inline-flex shrink-0 gap-1 rounded-full bg-card p-1 shadow-card">
      {seg('grid', LayoutGrid, 'Lưới')}
      {seg('map', MapIcon, 'Bản đồ')}
    </div>
  )

  let body
  if (loading) {
    body = (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {[0, 1, 2, 3].map((n) => (
          <Skeleton key={n} className="h-[340px]" />
        ))}
      </div>
    )
  } else if (list.length === 0) {
    body = (
      <div className="rounded-card bg-card p-8 text-center shadow-card">
        <EmptyState text="Không có sự cố phù hợp" />
        <Button variant="subtle" icon={FilterX} onClick={clear}>
          Xóa bộ lọc
        </Button>
      </div>
    )
  } else if (view === 'grid') {
    body = (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {list.map((i) => (
          <Card key={i.code} i={i} top={i.code === topCode && i.supporters > 0 && list.length > 1} />
        ))}
      </div>
    )
  } else {
    body = (
      <div className="relative h-[calc(100vh-300px)] min-h-[460px] overflow-hidden rounded-card shadow-card md:h-[640px]">
        <MapBentoViewport
          fill
          detailed
          controls="bottom"
          pins={list.map((i) => ({ x: i.x, y: i.y, lat: i.lat, lng: i.lng, level: i.level }))}
          selectedPin={sel}
          onPinClick={setSel}
        />
        {picked && (
          <div
            key={picked.code}
            className={cn(
              'absolute inset-x-3 bottom-3 animate-rise rounded-card p-2 shadow-card md:inset-x-auto md:bottom-4 md:left-4 md:w-[360px]',
              picked.code === topCode && picked.supporters > 0 && list.length > 1 ? 'bg-ink text-white' : 'bg-card',
            )}
          >
            <div className="flex gap-3">
              <div className="h-24 w-28 shrink-0 overflow-hidden rounded-tile bg-surface">
                {picked.imageUrl ? (
                  <img src={picked.imageUrl} alt={picked.title} className="size-full object-cover" />
                ) : (
                  <div className="flex size-full items-center justify-center text-muted">
                    <ImageIcon size={22} {...ic} />
                  </div>
                )}
              </div>
              <div className="min-w-0 flex-1 py-1 pr-1">
                <div className="flex items-start justify-between gap-2">
                  <StatusPill level={picked.level} />
                  <button
                    onClick={() => setSel(undefined)}
                    aria-label="Đóng"
                    className={cn(
                      'flex size-6 items-center justify-center rounded-full',
                      picked.code === topCode && picked.supporters > 0 && list.length > 1 ? 'bg-white/15' : 'bg-surface',
                    )}
                  >
                    <X size={14} {...ic} />
                  </button>
                </div>
                <h3 className="mt-1 truncate text-[14px] font-semibold">{picked.title}</h3>
                <p className="flex items-center gap-1 truncate text-[12px] opacity-70">
                  <MapPin size={12} {...ic} />
                  {picked.address}
                </p>
                <p className="mt-1 flex items-center gap-3 text-[12px] opacity-70">
                  <span className="flex items-center gap-1">
                    <Clock size={12} {...ic} />
                    {picked.time}
                  </span>
                  <span className="flex items-center gap-1">
                    <Users size={12} {...ic} />
                    Cùng gặp {picked.supporters}
                  </span>
                </p>
              </div>
            </div>
            <div className="mt-2 px-1 pb-1 [&>button]:w-full">
              <Button
                size="sm"
                variant={picked.code === topCode && picked.supporters > 0 && list.length > 1 ? 'hero' : 'primary'}
                onClick={() => { window.location.href = `/tracking/${picked.code}` }}
              >
                Xem tiến độ
              </Button>
            </div>
          </div>
        )}
      </div>
    )
  }

  return (
    <CitizenShell
      title="Danh sách sự cố"
      sub={`${list.length} sự cố quanh bạn`}
      right={<div className="md:hidden">{viewToggle}</div>}
    >
      <div className="mb-4 flex flex-col gap-2 md:flex-row md:flex-wrap md:items-center md:gap-3">
        <div className="w-full rounded-full shadow-card md:w-[240px]">
          <InputField
            kind="search"
            placeholder="Tìm mã phiếu, tiêu đề, địa chỉ"
            value={search}
            onChange={(v) => {
              setSearch(v)
              setSel(undefined)
            }}
          />
        </div>
        <div className="no-scrollbar flex w-full min-w-0 gap-2 overflow-x-auto pb-0.5 md:w-auto md:flex-none md:overflow-visible md:pb-0">
          <div className="min-w-max shrink-0 rounded-full shadow-card md:w-[150px]">
            <Dropdown pill placeholder="Quận" value={district} options={districts} onChange={(v) => { setDistrict(v); setSel(undefined) }} />
          </div>
          <div className="min-w-max shrink-0 rounded-full shadow-card md:w-[140px]">
            <Dropdown pill placeholder="Loại" value={kind} options={kinds} onChange={(v) => { setKind(v); setSel(undefined) }} />
          </div>
          <div className="min-w-max shrink-0 rounded-full shadow-card md:w-[170px]">
            <Dropdown pill placeholder="Trạng thái" value={status} options={statuses} onChange={(v) => { setStatus(v); setSel(undefined) }} />
          </div>
        </div>
        <div className="ml-auto hidden md:block">{viewToggle}</div>
      </div>
      {body}
    </CitizenShell>
  )
}
