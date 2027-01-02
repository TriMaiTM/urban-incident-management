'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import { CheckCircle2, Clock, Construction, Droplets, FileText, Lightbulb, LogIn, Plus, Star, Trash2, TreeDeciduous, X } from 'lucide-react'
import { Button, EmptyState, ErrorState, IconChip, PillTab, Skeleton, ic } from '../components/primitives'
import { IncidentListItem, MetricBentoCard } from '../components/data'
import CitizenShell from './CitizenShell'
import { build7DaySeries, statusTab, toReport, type Report } from './citizenData'
import { mapApiIncidentToTicket } from '../data/tickets'
import { AUTH_CHANGE_EVENT, apiListIncidents, getAuthToken } from '../lib/backend-api'

const kindIcon = { flood: Droplets, road: Construction, tree: TreeDeciduous, trash: Trash2, light: Lightbulb }
const TABS = ['Đang xử lý', 'Đã hoàn tất', 'Bị từ chối']

function ReportCard({ r, delay }: { r: Report; delay: number }) {
  const I = kindIcon[r.kind]
  const awaitingRating = r.raw === 'CONFIRMED'
  const subtitleAddress = r.address || r.district || 'Đà Nẵng'
  return (
    <div
      role="button"
      onClick={() => { window.location.href = `/citizen/reports/${r.id}` }}
      style={{ animationDelay: `${delay}ms` }}
      className="animate-rise min-w-0 max-w-full cursor-pointer overflow-hidden rounded-card bg-card p-2 shadow-card transition hover:-translate-y-1"
    >
      <div className="flex items-center justify-between gap-2 px-3 py-2 text-[12px] text-muted">
        <div className="flex items-center gap-2">
          <span className="font-semibold text-ink tabular-nums">{r.id}</span>
          {awaitingRating && (
            <span className="inline-flex h-5 items-center gap-1 rounded-full bg-high/15 px-2 text-[11px] font-semibold text-high">
              <Star size={10} {...ic} />
              Chờ đánh giá
            </span>
          )}
        </div>
        <span className="flex items-center gap-1"><Clock size={12} {...ic} />{r.date}</span>
      </div>
      {r.status === 'rejected' ? (
        <div className="flex items-center gap-3 rounded-card bg-surface p-3">
          <IconChip icon={I} size={48} />
          <div className="min-w-0 flex-1">
            <p className="truncate text-[14px] font-semibold">{r.title}</p>
            <p className="mt-1 truncate text-[12px] text-muted">{r.reason || 'Không đủ điều kiện tiếp nhận'}</p>
          </div>
          <span className="inline-flex h-6 items-center gap-1 rounded-full bg-ink px-3 text-[12px] font-semibold text-white"><X size={12} {...ic} />Từ chối</span>
        </div>
      ) : (
        <IncidentListItem
          kind={r.kind}
          imageUrl={r.imageUrl}
          title={r.title}
          address={subtitleAddress}
          time={r.ago}
          level={r.status === 'done' ? 'done' : r.level}
        />
      )}
    </div>
  )
}

export default function MyReportsScreen() {
  const [tab, setTab] = useState(TABS[0])
  const [allReports, setAllReports] = useState<Report[]>([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState<string | null>(null)
  const [loggedIn, setLoggedIn] = useState(true)

  const loadMine = useCallback(async () => {
    const token = getAuthToken()
    if (!token) {
      setLoggedIn(false)
      setAllReports([])
      setLoading(false)
      return
    }
    setLoggedIn(true)
    setLoading(true)
    setFailed(null)
    try {
      const res = await apiListIncidents({ mine: true, page: 1, page_size: 100 })
      const mapped = res.items
        .map((item) => toReport(mapApiIncidentToTicket(item)))
        .sort((a, b) => b.submittedAt - a.submittedAt)
      setAllReports(mapped)
    } catch (err) {
      setFailed(err instanceof Error ? err.message : 'Không tải được danh sách phản ánh.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    queueMicrotask(() => {
      void loadMine()
    })
    const onAuth = () => {
      void loadMine()
    }
    window.addEventListener(AUTH_CHANGE_EVENT, onAuth)
    return () => window.removeEventListener(AUTH_CHANGE_EVENT, onAuth)
  }, [loadMine])

  const series = useMemo(
    () => build7DaySeries(allReports.map((r) => r.submittedAt)),
    [allReports],
  )

  const list = useMemo(
    () => allReports.filter((r) => statusTab(r) === tab),
    [allReports, tab],
  )
  const count = (t: string) => allReports.filter((r) => statusTab(r) === t).length

  if (!loggedIn) {
    return (
      <CitizenShell title="Phản ánh của tôi" sub="Theo dõi mọi phiếu bạn đã gửi">
        <div className="mx-auto flex max-w-[460px] flex-col items-center rounded-card bg-card p-8 text-center shadow-card">
          <IconChip icon={LogIn} tone="ink" size={48} />
          <h2 className="mt-4 text-[18px] font-bold">Vui lòng đăng nhập</h2>
          <p className="mt-1 mb-5 text-[13px] text-muted">
            Đăng nhập tài khoản công dân để xem lại toàn bộ phản ánh bạn đã gửi.
          </p>
          <Button icon={LogIn} onClick={() => { window.location.href = '/auth/login?next=/citizen/my-reports' }}>
            Đăng nhập
          </Button>
        </div>
      </CitizenShell>
    )
  }

  const body = failed ? (
    <div className="rounded-card bg-card p-8 text-center shadow-card">
      <ErrorState text={failed} />
      <Button variant="subtle" onClick={() => void loadMine()}>Thử lại</Button>
    </div>
  ) : loading ? (
    <div className="grid gap-4 md:grid-cols-2">
      {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[132px] rounded-card" />)}
    </div>
  ) : list.length === 0 ? (
    <div className="rounded-card bg-card p-8 shadow-card">
      <EmptyState icon={FileText} text="Chưa có phiếu" />
      <div className="flex justify-center">
        <Button icon={Plus} onClick={() => { window.location.href = '/report' }}>Báo sự cố</Button>
      </div>
    </div>
  ) : (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2 md:gap-4">
      {list.map((r, i) => <ReportCard key={r.id + tab} r={r} delay={i * 50} />)}
    </div>
  )

  return (
    <CitizenShell title="Phản ánh của tôi" sub="Theo dõi mọi phiếu bạn đã gửi">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-[360px_1fr] md:items-start">
        <div className="flex flex-col gap-4 md:sticky md:top-6 md:self-start">
          <MetricBentoCard
            dark
            title="Tổng phiếu của tôi"
            value={allReports.length}
            icon={FileText}
            chart="bars"
            series={series}
            caption="7 ngày qua"
          />
          <div className="grid grid-cols-2 gap-4">
            <MetricBentoCard compact title="Đang xử lý" value={count('Đang xử lý')} icon={Clock} tone="high" />
            <MetricBentoCard compact title="Hoàn tất" value={count('Đã hoàn tất')} icon={CheckCircle2} tone="done" />
          </div>
          <div className="hidden md:block">
            <Button size="lg" icon={Plus} onClick={() => { window.location.href = '/report' }}>
              Báo sự cố mới
            </Button>
          </div>
        </div>
        <div className="flex min-w-0 flex-col gap-4">
          <div className="no-scrollbar overflow-x-auto">
            <PillTab tone="ink" items={TABS} value={tab} onChange={setTab} />
          </div>
          {body}
        </div>
      </div>
    </CitizenShell>
  )
}
