'use client'

import { useEffect, useMemo, useState } from 'react'
import { CheckCircle2, Clock, Construction, Droplets, Lightbulb, Navigation, Trash2, TreeDeciduous, Users, Wrench } from 'lucide-react'
import { Avatar, Button, EmptyState, ErrorState, IconChip, PillTab, Skeleton, StatusPill, cn, ic } from '../components/primitives'
import { MapBentoViewport, MetricBentoCard } from '../components/data'
import { TechnicianNav } from '../components/nav'
import { fmtClock, getTasks, type Task } from './technicianData'
import { toXY, useTicketVersion } from '../data/tickets'
import { getStoredUser } from '../lib/backend-api'

const kindIcon = { flood: Droplets, road: Construction, tree: TreeDeciduous, trash: Trash2, light: Lightbulb }

function getShiftLabel(): string {
  const h = new Date().getHours()
  if (h >= 6 && h < 14) return 'Ca sáng 06:00 – 14:00'
  if (h >= 14 && h < 22) return 'Ca chiều 14:00 – 22:00'
  return 'Ca đêm 22:00 – 06:00'
}

function TaskSlaPill({ initialRemaining, featured }: { initialRemaining: number; featured: boolean }) {
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setElapsed((n) => n + 1), 1000)
    return () => clearInterval(t)
  }, [])
  const sec = Math.max(0, initialRemaining - elapsed)
  const pill = cn('inline-flex h-6 items-center gap-1 rounded-full px-3 text-[12px] font-semibold tabular-nums', featured ? 'bg-white/15 text-white' : 'bg-surface text-ink')
  return <span className={cn(pill, sec < 1800 && 'animate-pulse')}><Clock size={12} {...ic} />{fmtClock(sec)}</span>
}

function TaskCard({ task, featured, onHover, delay }: { task: Task; featured: boolean; onHover: (id: string | null) => void; delay: number }) {
  const I = kindIcon[task.kind]
  const done = task.finished
  const pill = cn('inline-flex h-6 items-center gap-1 rounded-full px-3 text-[12px] font-semibold tabular-nums', featured ? 'bg-white/15 text-white' : 'bg-surface text-ink')
  return (
    <div
      role="button"
      onClick={() => { window.location.href = `/technician/tasks/${task.id}` }}
      onMouseEnter={() => onHover(task.id)}
      onMouseLeave={() => onHover(null)}
      style={{
        animationDelay: `${delay}ms`,
        background: featured ? 'radial-gradient(90% 160% at 100% 100%, rgba(229,37,27,0.45) 0%, rgba(229,37,27,0) 60%), #111111' : undefined,
      }}
      className={cn('animate-rise cursor-pointer rounded-card p-4 shadow-card transition hover:-translate-y-1 md:p-6', featured ? 'text-white' : 'bg-card')}
    >
      <div className="flex items-center gap-3">
        <IconChip icon={I} tone={featured ? 'neutral' : 'ink'} size={48} />
        <div className="min-w-0 flex-1">
          <p className={cn('truncate font-semibold', featured ? 'text-[16px]' : 'text-[14px]')}>{task.title}</p>
          <p className={cn('mt-1 truncate text-[12px]', featured ? 'text-white/60' : 'text-muted')}>{task.address}</p>
        </div>
        <StatusPill level={task.level} />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {done ? (
          <span className={pill}><Clock size={12} {...ic} />{task.done}</span>
        ) : (
          <TaskSlaPill key={`${task.id}-${task.remaining}`} initialRemaining={task.remaining} featured={featured} />
        )}
        <span className={pill}><Navigation size={12} {...ic} />{task.distance}</span>
        <span className={cn('inline-flex h-6 items-center gap-1 rounded-full px-3 text-[12px] font-semibold', task.status === 'IN_PROGRESS' ? (featured ? 'bg-accent text-white' : 'bg-ink text-white') : featured ? 'bg-white text-ink' : 'bg-surface text-ink')}>{task.statusText}</span>
        <span className="ml-auto">
          <Button size="sm" variant={featured ? 'subtle' : done ? 'subtle' : 'primary'} icon={Navigation}>{done ? 'Xem lại' : 'Dẫn đường'}</Button>
        </span>
      </div>
    </div>
  )
}

export default function TaskListScreen() {
  const forced = new URLSearchParams((typeof window !== 'undefined' ? window.location.search : '')).get('state')
  const [tab, setTab] = useState('Đang thực hiện')
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(forced === 'error')
  const [hover, setHover] = useState<string | null>(null)
  const [techGps, setTechGps] = useState<{ x: number; y: number; lat: number; lng: number } | null>(null)
  const version = useTicketVersion()
  const tasks = useMemo(() => {
    void version
    return getTasks()
  }, [version])
  const userName = getStoredUser()?.full_name || 'Kỹ thuật viên'
  const shiftLabel = useMemo(() => getShiftLabel(), [])

  useEffect(() => { const t = setTimeout(() => setLoading(false), 700); return () => clearTimeout(t) }, [])

  useEffect(() => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) return
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const { latitude, longitude } = pos.coords
        if (latitude >= 15.9 && latitude <= 16.3 && longitude >= 107.8 && longitude <= 108.4) {
          const xy = toXY(latitude, longitude)
          setTechGps({ x: xy.x, y: xy.y, lat: +latitude.toFixed(6), lng: +longitude.toFixed(6) })
        }
      },
      () => {},
      { enableHighAccuracy: true, timeout: 4500, maximumAge: 60000 },
    )
  }, [])

  const active = useMemo(
    () => (forced === 'empty' ? [] : tasks.filter((t) => !t.finished)),
    [forced, tasks],
  )
  const history = tasks.filter((t) => t.finished)
  const list = tab === 'Lịch sử' ? history : active
  const hoverIdx = active.findIndex((t) => t.id === hover)
  const onTimeCount = history.filter((t) => t.remaining >= 0).length
  const onTimePct = history.length > 0 ? Math.round((onTimeCount / history.length) * 100) : 100

  const mapPins = useMemo(
    () => active.map((t) => ({ x: t.x, y: t.y, lat: t.gps.lat, lng: t.gps.lng, level: t.level })),
    [active],
  )
  const techPin = useMemo(
    () => (techGps ? { x: techGps.x, y: techGps.y, lat: techGps.lat, lng: techGps.lng, level: 'done' as const } : undefined),
    [techGps],
  )

  const body = (() => {
    if (loading) return [0, 1, 2].map((i) => <Skeleton key={i} className="h-[132px] rounded-card" />)
    if (failed)
      return (
        <div className="rounded-card bg-card p-6 text-center shadow-card">
          <ErrorState text="Không tải được nhiệm vụ" />
          <Button variant="subtle" onClick={() => setFailed(false)}>Thử lại</Button>
        </div>
      )
    if (list.length === 0)
      return (
        <div className="rounded-card bg-card p-6 shadow-card"><EmptyState icon={CheckCircle2} tone="done" text="Đã làm xong hết" /></div>
      )
    return list.map((t, i) => (
      <TaskCard key={t.id + tab} task={t} featured={tab !== 'Lịch sử' && i === 0 && t.level === 'urgent'} onHover={setHover} delay={i * 70} />
    ))
  })()

  const side = (
    <div className="flex flex-col gap-4 md:order-2 md:w-[440px] md:shrink-0">
      <div className="grid grid-cols-3 gap-2 md:gap-4">
        <MetricBentoCard compact dark title="Được giao" value={active.length} icon={Wrench} />
        <MetricBentoCard compact title="Đã xong" value={history.length} icon={CheckCircle2} tone="done" caption="Tổng phiếu" />
        <MetricBentoCard compact title="Đúng hạn" value={onTimePct} suffix="%" icon={Users} caption={history.length > 0 ? `${onTimeCount}/${history.length} phiếu` : 'Chưa có lịch sử'} />
      </div>
      <section className="relative h-[200px] overflow-hidden rounded-card shadow-card md:h-auto md:min-h-[420px] md:flex-1">
        <MapBentoViewport
          fill
          detailed
          controls="bottom"
          state={loading ? 'loading' : 'normal'}
          pins={mapPins}
          selectedPin={hoverIdx >= 0 ? hoverIdx : undefined}
          onPinClick={(i) => { window.location.href = `/technician/tasks/${active[i].id}` }}
          userPin={techPin}
        />
      </section>
    </div>
  )

  return (
    <div className="min-h-screen bg-page pb-28 md:pb-4">
      <div className="mx-auto flex w-full max-w-[1440px] gap-4 p-4">
        <div className="hidden shrink-0 md:block"><TechnicianNav mode="rail" /></div>
        <div className="min-w-0 flex-1">
          <header className="animate-rise mb-4 flex items-end justify-between">
            <div>
              <h1 className="text-[24px] font-bold">Nhiệm vụ</h1>
              <p className="mt-1 text-[12px] text-muted">{shiftLabel} · {userName}</p>
            </div>
            <a href="/profile" aria-label="Hồ sơ"><Avatar name={userName} size={48} online /></a>
          </header>
          <div className="flex flex-col gap-4 md:flex-row md:items-stretch">
            {side}
            <div className="flex min-w-0 flex-1 flex-col gap-4 md:order-1">
              <div><PillTab tone="ink" items={['Đang thực hiện', 'Lịch sử']} value={tab} onChange={setTab} /></div>
              {body}
            </div>
          </div>
        </div>
      </div>
      <div className="fixed inset-x-0 bottom-0 z-40 flex justify-center p-4 md:hidden"><TechnicianNav mode="tabbar" /></div>
    </div>
  )
}
