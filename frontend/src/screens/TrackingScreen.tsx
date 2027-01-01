'use client'

import { useEffect, useState } from 'react'
import { Check, Clock, Construction, Droplets, Image as ImageIcon, Lightbulb, Send, Star, Trash2, TreeDeciduous, Users } from 'lucide-react'
import { Avatar, Button, EmptyState, ErrorState, IconChip, Skeleton, StatusPill, Toast, cn, ic, type Level } from '../components/primitives'
import { CompareEvidence, InputField, Timeline } from '../components/data'
import { CitizenTabBar, TopPillNav } from '../components/nav'
import { fmtClock, useTick } from './technicianData'
import {
  citizenStep,
  clock,
  deadlineOf,
  gpsDeviation,
  levelOf,
  mapApiIncidentToTicket,
  remainingSec,
  timesOf,
  upsertBackendIncident,
  type Status,
  type Ticket,
} from '../data/tickets'
import {
  apiGetIncidentDetail,
  apiSubmitIncidentFeedback,
  getStoredUser,
  type ApiIncidentDetailOut,
} from '../lib/backend-api'

type Kind = 'flood' | 'road' | 'tree' | 'trash' | 'light'
type Track = {
  code: string
  title: string
  address: string
  kind: Kind
  level: Level
  status: Status
  step: number
  remaining: number
  unit: string
  ktv: string
  promise: string
  note: string
  times: string[]
  gpsDev?: number
  rated?: number
  imageUrl?: string
  afterImageUrl?: string
  citizenId?: string | null
}
const kindIcon = { flood: Droplets, road: Construction, tree: TreeDeciduous, trash: Trash2, light: Lightbulb }
const steps = ['Tiếp nhận', 'Phân loại', 'Giao việc', 'Đang xử lý', 'Đã khắc phục']
const noteOf = (t: Ticket) =>
  t.status === 'IN_PROGRESS'
    ? 'Đang xử lý tại hiện trường.'
    : t.status === 'REOPENED'
      ? 'Phiếu được mở lại để xử lý bổ sung.'
      : t.status === 'REJECTED'
        ? (t.reason ?? '')
        : (t.note ?? '')

const trackOf = (t: Ticket): Track => ({
  code: t.id,
  title: t.title,
  address: t.address,
  kind: t.kind,
  level: levelOf(t),
  status: t.status,
  step: citizenStep(t.status),
  remaining: remainingSec(t),
  unit: t.unit,
  ktv: t.ktv ?? 'Chờ phân công',
  promise: `Trước ${clock(deadlineOf(t))}`,
  note: noteOf(t),
  times: timesOf(t),
  gpsDev: t.gpsAfter ? gpsDeviation(t) : undefined,
  rated: t.rated,
  imageUrl: t.imageUrl,
  afterImageUrl: t.afterImageUrl,
  citizenId: t.citizenId ?? null,
})

export default function TrackingScreen({ code }: { code: string }) {
  useTick()
  const [detail, setDetail] = useState<ApiIncidentDetailOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [stars, setStars] = useState(0)
  const [hoverStar, setHoverStar] = useState(0)
  const [comment, setComment] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [sent, setSent] = useState<'confirm' | 'dispute' | null>(null)
  const [toast, setToast] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)
  const [query, setQuery] = useState('')
  const [searchError, setSearchError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    apiGetIncidentDetail(code)
      .then((d) => {
        if (!active) return
        setDetail(d)
        setLoadError(null)
        upsertBackendIncident(d)
      })
      .catch((err) => {
        if (!active) return
        setLoadError(err instanceof Error ? err.message : 'Không tìm thấy mã phiếu.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [code])

  const q = query.trim().toUpperCase()
  useEffect(() => {
    if (!q || q === code) return
    if (/^DN-\d{6}-[A-Z0-9]{4}$/.test(q)) {
      let active = true
      apiGetIncidentDetail(q)
        .then(() => {
          if (active) window.location.href = `/tracking/${q}`
        })
        .catch(() => {
          if (active) setSearchError('Mã không tồn tại')
        })
      return () => {
        active = false
      }
    }
    if (q.length >= 14) {
      queueMicrotask(() => setSearchError('Mã không tồn tại'))
    }
  }, [q, code])

  const say = (kindTone: 'success' | 'error', text: string) => {
    setToast({ kind: kindTone, text })
    setTimeout(() => setToast(null), 2600)
  }

  const track = detail ? trackOf(mapApiIncidentToTicket(detail)) : undefined
  const complaint = stars > 0 && stars <= 2
  const currentUser = getStoredUser()
  const isOwner = Boolean(currentUser?.id && track?.citizenId && currentUser.id === track.citizenId)

  const shell = (content: React.ReactNode) => (
    <div className="min-h-screen bg-page pb-28 md:pb-8">
      {toast && (
        <div className="fixed top-6 left-1/2 z-50 -translate-x-1/2 animate-rise">
          <Toast kind={toast.kind} text={toast.text} />
        </div>
      )}
      <div className="mx-auto w-full max-w-[1440px] p-4 md:p-8">
        <div className="hidden md:block"><TopPillNav active={2} /></div>
        <header className="animate-rise mt-2 mb-4 flex flex-col gap-3 md:mt-6 md:mb-6 md:flex-row md:items-end md:justify-between">
          <div>
            <h1 className="text-[24px] font-bold">Tra cứu tiến độ</h1>
            <p className="mt-1 text-[12px] text-muted">{track ? track.code : code}</p>
          </div>
          <div className="md:w-[320px]">
            <InputField
              kind="search"
              placeholder="Tìm mã phiếu"
              value={query}
              onChange={(v) => {
                setQuery(v)
                setSearchError(null)
              }}
              error={searchError ?? undefined}
            />
          </div>
        </header>
        {content}
      </div>
      <div className="fixed inset-x-0 bottom-0 z-40 flex justify-center p-4 md:hidden"><CitizenTabBar /></div>
    </div>
  )

  if (loading) {
    return shell(
      <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
        <div className="flex flex-col gap-4 md:col-span-7">
          <Skeleton className="h-[260px] rounded-card" />
          <Skeleton className="h-[140px] rounded-card" />
        </div>
        <div className="flex flex-col gap-4 md:col-span-5">
          <Skeleton className="h-[240px] rounded-card" />
          <Skeleton className="h-[200px] rounded-card" />
        </div>
      </div>,
    )
  }

  if (!track || loadError) {
    return shell(
      <div className="mx-auto max-w-[480px] rounded-card bg-card p-8 text-center shadow-card">
        <ErrorState text={loadError || 'Không tìm thấy mã phiếu'} />
        <Button onClick={() => { window.location.href = '/' }}>Về trang chủ</Button>
      </div>,
    )
  }

  const resolved = track.step >= 4
  const rejected = track.status === 'REJECTED'
  const I = kindIcon[track.kind]
  const remaining = track.remaining

  const tlSteps = rejected
    ? [
        { label: 'Tiếp nhận', time: track.times[0] },
        { label: 'Phân loại', time: track.times[1] },
        { label: 'Từ chối', time: track.times[2] },
      ]
    : steps.map((label, i) => ({ label, time: track.times[i] }))

  const hero = (
    <section
      className="animate-rise relative flex flex-col justify-between gap-10 overflow-hidden rounded-card p-6 text-white shadow-card md:min-h-[300px] md:p-8"
      style={{ background: 'radial-gradient(110% 130% at 100% 100%, rgba(229,37,27,0.6) 0%, rgba(229,37,27,0) 60%), #111111' }}
    >
      <div className="flex items-center justify-between">
        <IconChip icon={I} size={48} />
        <StatusPill level={resolved ? 'done' : track.level} />
      </div>
      <div>
        <p className="text-[12px] text-white/60">{track.title}</p>
        <p className="mt-2 text-[32px] leading-none font-bold tabular-nums md:text-[40px]">{track.code}</p>
        <div className="mt-6 flex flex-wrap items-center gap-2">
          <span className={cn('inline-flex h-8 items-center gap-2 rounded-full bg-white/15 px-4 text-[14px] font-semibold tabular-nums', !resolved && !rejected && remaining < 1800 && 'animate-pulse')}>
            <Clock size={14} {...ic} />
            {rejected
              ? 'Đã từ chối'
              : track.status === 'CLOSED'
                ? 'Đã đóng phiếu'
                : resolved
                  ? 'Đã nghiệm thu'
                  : fmtClock(remaining)}
          </span>
        </div>
      </div>
    </section>
  )

  const timeline = (
    <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '80ms' }}>
      <h2 className="mb-6 text-[16px] font-semibold">Tiến độ</h2>
      <Timeline rejected={rejected} current={rejected ? 2 : track.step} steps={tlSteps} />
    </section>
  )

  const unit = (
    <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '120ms' }}>
      <h2 className="mb-4 text-[16px] font-semibold">Đơn vị</h2>
      <div className="flex items-center gap-3">
        <IconChip icon={Users} tone="ink" size={48} />
        <div className="min-w-0">
          <p className="truncate text-[14px] font-semibold">{track.unit}</p>
          <p className="mt-1 flex items-center gap-1 text-[12px] text-muted"><Clock size={12} {...ic} />Cam kết {track.promise}</p>
        </div>
      </div>
      <div className="mt-4 flex items-center gap-3 rounded-tile bg-surface p-3">
        <Avatar name={track.ktv === 'Chờ phân công' ? 'Chờ' : track.ktv} size={32} color={track.ktv === 'Chờ phân công' ? 4 : 0} online={track.step >= 3} />
        <span className="text-[14px] font-semibold">{track.ktv}</span>
      </div>
    </section>
  )

  const gpsInfo =
    track.gpsDev !== undefined
      ? { text: `GPS: ${track.gpsDev}m ${track.gpsDev < 150 ? 'Đạt' : 'Lệch'}`, ok: track.gpsDev < 150 }
      : { text: 'Chưa có GPS hoàn thành', ok: false }

  const compare = (
    <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '160ms' }}>
      <h2 className="mb-4 text-[16px] font-semibold">Trước và sau</h2>
      {resolved ? (
        <CompareEvidence
          photos
          beforeUrl={track.imageUrl}
          afterUrl={track.afterImageUrl}
          height={160}
          gps={gpsInfo}
        />
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <div className="relative flex h-40 items-end overflow-hidden rounded-tile bg-surface p-3">
            {track.imageUrl ? (
              <img src={track.imageUrl} alt="Ảnh trước xử lý" className="absolute inset-0 size-full object-cover" />
            ) : (
              <div className="absolute inset-0 flex items-center justify-center text-muted"><ImageIcon size={24} {...ic} /></div>
            )}
            <span className="relative inline-flex h-6 items-center rounded-full bg-card px-3 text-[12px] font-semibold shadow-card">Trước</span>
          </div>
          <div className="flex h-40 items-center justify-center rounded-tile bg-surface"><EmptyState icon={Clock} text="Chờ ảnh sau" /></div>
        </div>
      )}
      {track.note && (
        <div className="mt-4 flex items-center gap-3 rounded-tile bg-surface p-3">
          <Avatar name={track.ktv} size={32} />
          <p className="text-[14px]">{track.note}</p>
        </div>
      )}
    </section>
  )

  const submitFeedback = async () => {
    if (stars === 0 || submitting) return
    setSubmitting(true)
    try {
      await apiSubmitIncidentFeedback(track.code, {
        action: complaint ? 'DISPUTE' : 'CONFIRM',
        rating: stars,
        comment:
          comment.trim() ||
          (complaint
            ? 'Công dân khiếu nại yêu cầu xử lý lại'
            : 'Công dân xác nhận hài lòng đóng phiếu'),
      })
      const refreshed = await apiGetIncidentDetail(track.code)
      setDetail(refreshed)
      upsertBackendIncident(refreshed)
      setSent(complaint ? 'dispute' : 'confirm')
      say('success', complaint ? 'Đã gửi khiếu nại và mở lại phiếu' : 'Đã gửi đánh giá và đóng phiếu')
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể gửi phản hồi lúc này.')
    } finally {
      setSubmitting(false)
    }
  }

  const canShowRatingForm = track.status === 'CONFIRMED' && isOwner && !sent
  const alreadyRated = track.rated !== undefined || track.status === 'CLOSED'

  const rating = (
    <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '200ms' }}>
      <h2 className="mb-4 text-[16px] font-semibold">Đánh giá</h2>
      {sent || alreadyRated ? (
        <div className="animate-rise space-y-2 rounded-tile bg-surface p-4 text-center">
          <EmptyState
            icon={Check}
            tone="done"
            text={
              sent === 'dispute'
                ? 'Đã gửi khiếu nại · Đã mở lại phiếu'
                : `Cảm ơn bạn · Đã đóng phiếu${track.rated || stars ? ` (${track.rated || stars}★)` : ''}`
            }
          />
        </div>
      ) : canShowRatingForm ? (
        <>
          <div className="flex justify-center gap-2" onMouseLeave={() => setHoverStar(0)}>
            {[1, 2, 3, 4, 5].map((n) => {
              const on = n <= (hoverStar || stars)
              return (
                <button
                  key={n}
                  aria-label={`${n} sao`}
                  onMouseEnter={() => setHoverStar(n)}
                  onClick={() => setStars(n)}
                  className="transition hover:-translate-y-1 active:scale-90"
                >
                  <Star size={36} strokeWidth={1.75} className={cn('transition', on ? 'fill-ink text-ink' : 'text-low')} />
                </button>
              )
            })}
          </div>
          {complaint && (
            <div className="mt-4 rounded-tile bg-surface p-3 text-[12px] text-urgent">
              Chọn từ 1–2 sao sẽ gửi yêu cầu mở lại phiếu để đội hiện trường xử lý bổ sung.
            </div>
          )}
          <div className="mt-4 space-y-3">
            <InputField
              kind="textarea"
              height={72}
              placeholder="Phản hồi của bạn"
              onChange={setComment}
              value={comment}
              disabled={submitting}
            />
            <Button
              disabled={stars === 0 || submitting}
              loading={submitting}
              icon={Send}
              onClick={() => void submitFeedback()}
            >
              {complaint ? 'Gửi khiếu nại' : 'Gửi đánh giá'}
            </Button>
          </div>
        </>
      ) : track.status === 'CONFIRMED' ? (
        <div className="rounded-tile bg-surface">
          <EmptyState icon={Star} text="Chỉ người gửi phản ánh mới có thể đánh giá phiếu này" />
        </div>
      ) : (
        <div className="rounded-tile bg-surface">
          <EmptyState icon={Star} text={rejected ? 'Phiếu đã bị từ chối' : 'Mở sau khi IOC nghiệm thu'} />
        </div>
      )}
    </section>
  )

  return shell(
    <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
      <div className="flex flex-col gap-4 md:col-span-7">{hero}{timeline}{unit}</div>
      <div className="flex flex-col gap-4 md:col-span-5">{compare}{rating}</div>
    </div>,
  )
}
