'use client'

import { useEffect, useState } from 'react'
import { Check, Construction, Star } from 'lucide-react'
import { Avatar, Button, EmptyState, ErrorState, IconChip, Skeleton, StatusPill, cn } from '../components/primitives'
import { CompareEvidence, InputField } from '../components/data'
import CitizenShell, { type CitizenToast } from './CitizenShell'
import { toReport } from './citizenData'
import { mapApiIncidentToTicket, upsertBackendIncident } from '../data/tickets'
import {
  apiGetIncidentDetail,
  apiSubmitIncidentFeedback,
  getStoredUser,
  type ApiIncidentDetailOut,
} from '../lib/backend-api'

export default function FeedbackScreen({ code }: { code: string }) {
  const [detail, setDetail] = useState<ApiIncidentDetailOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [stars, setStars] = useState(0)
  const [hover, setHover] = useState(0)
  const [reason, setReason] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [result, setResult] = useState<null | 'ok' | 'complaint'>(null)
  const [toast, setToast] = useState<CitizenToast>(null)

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
        setLoadError(err instanceof Error ? err.message : 'Không tìm thấy phiếu.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [code])

  const say = (kind: 'success' | 'error', text: string) => {
    setToast({ kind, text })
    setTimeout(() => setToast(null), 2600)
  }

  if (loading) {
    return (
      <CitizenShell title="Đánh giá" sub={code}>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
          <Skeleton className="h-[340px] rounded-card md:col-span-7" />
          <Skeleton className="h-[340px] rounded-card md:col-span-5" />
        </div>
      </CitizenShell>
    )
  }

  if (!detail || loadError) {
    return (
      <CitizenShell title="Đánh giá" sub={code}>
        <div className="mx-auto max-w-[480px] rounded-card bg-card p-8 text-center shadow-card">
          <ErrorState text={loadError || 'Không tìm thấy phiếu'} />
          <Button onClick={() => { window.location.href = '/citizen/my-reports' }}>Về danh sách</Button>
        </div>
      </CitizenShell>
    )
  }

  const r = toReport(mapApiIncidentToTicket(detail))
  const currentUser = getStoredUser()
  const isOwner = Boolean(currentUser?.id && detail.citizen_id && currentUser.id === detail.citizen_id)
  const canEvaluate = isOwner && r.raw === 'CONFIRMED'
  const complaint = (stars > 0 && stars <= 2) || reason.trim().length > 0

  const gpsInfo =
    r.gpsDev !== undefined
      ? { text: `GPS: ${r.gpsDev}m ${r.gpsDev < 150 ? 'Đạt' : 'Lệch'}`, ok: r.gpsDev < 150 }
      : { text: 'Chưa có GPS hoàn thành', ok: false }

  const handleConfirm = async () => {
    if (submitting) return
    setSubmitting(true)
    try {
      await apiSubmitIncidentFeedback(r.id, {
        action: 'CONFIRM',
        rating: stars || 5,
        comment: reason.trim() || 'Công dân xác nhận hài lòng đóng phiếu',
      })
      const refreshed = await apiGetIncidentDetail(r.id)
      setDetail(refreshed)
      upsertBackendIncident(refreshed)
      setResult('ok')
      say('success', 'Đã xác nhận hài lòng và đóng phiếu')
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể gửi đánh giá lúc này.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleDispute = async () => {
    if (submitting || !complaint) return
    setSubmitting(true)
    try {
      await apiSubmitIncidentFeedback(r.id, {
        action: 'DISPUTE',
        rating: stars || undefined,
        comment: reason.trim() || 'Khiếu nại chất lượng xử lý',
      })
      const refreshed = await apiGetIncidentDetail(r.id)
      setDetail(refreshed)
      upsertBackendIncident(refreshed)
      setResult('complaint')
      say('success', 'Đã gửi khiếu nại và mở lại phiếu')
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể gửi khiếu nại lúc này.')
    } finally {
      setSubmitting(false)
    }
  }

  const hero = (
    <section
      className="animate-rise relative flex flex-col justify-between gap-8 overflow-hidden rounded-card p-6 text-white shadow-card"
      style={{ background: 'radial-gradient(110% 130% at 100% 100%, rgba(229,37,27,0.6) 0%, rgba(229,37,27,0) 60%), #111111' }}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-[12px] text-white/60">{r.title}</p>
        <StatusPill level="done" />
      </div>
      <p className="text-[32px] leading-none font-bold tabular-nums">{r.id}</p>
    </section>
  )

  return (
    <CitizenShell title="Đánh giá" sub={`${r.address} · Hoàn tất ${r.times[4]}`} toast={toast}>
      {result ? (
        <div className="mx-auto grid max-w-[720px] gap-4">
          {hero}
          <div className="animate-rise rounded-card bg-card p-8 shadow-card">
            <EmptyState icon={Check} tone="done" text={result === 'ok' ? 'Cảm ơn bạn' : 'Đã gửi khiếu nại'} />
            <div className="flex justify-center">
              <Button onClick={() => { window.location.href = '/citizen/my-reports' }}>Về danh sách</Button>
            </div>
          </div>
        </div>
      ) : !canEvaluate ? (
        <div className="mx-auto max-w-[480px] rounded-card bg-card p-8 shadow-card">
          <EmptyState
            icon={Star}
            text={
              r.raw === 'CLOSED'
                ? 'Phiếu này đã được đánh giá và đóng'
                : !isOwner
                  ? 'Chỉ người gửi phản ánh mới có thể đánh giá phiếu này'
                  : 'Phiếu chưa ở trạng thái chờ đánh giá'
            }
          />
          <div className="flex justify-center">
            <Button onClick={() => { window.location.href = `/citizen/reports/${r.id}` }}>Xem phiếu</Button>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
          <section className="animate-rise rounded-card bg-card p-4 shadow-card md:col-span-7 md:p-6" style={{ animationDelay: '60ms' }}>
            <h2 className="mb-4 text-[16px] font-semibold">Trước và sau</h2>
            <CompareEvidence
              photos
              beforeUrl={r.imageUrl}
              afterUrl={r.afterImageUrl}
              height={300}
              chipMiddle
              gps={gpsInfo}
            />
            {r.note && (
              <div className="mt-4 flex items-center gap-3 rounded-tile bg-surface p-3">
                <Avatar name={r.ktv ?? 'KTV'} size={32} />
                <p className="text-[14px]">{r.note}</p>
              </div>
            )}
          </section>

          <div className="flex flex-col gap-4 md:col-span-5">
            {hero}
            <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '120ms' }}>
              <h2 className="mb-4 text-[16px] font-semibold">Đánh giá</h2>
              <div className="flex justify-center gap-2" onMouseLeave={() => setHover(0)}>
                {[1, 2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    aria-label={`${n} sao`}
                    disabled={submitting}
                    onMouseEnter={() => setHover(n)}
                    onClick={() => setStars(n)}
                    className="transition hover:-translate-y-1 active:scale-90"
                  >
                    <Star size={48} strokeWidth={1.75} className={cn('transition', n <= (hover || stars) ? 'fill-ink text-ink' : 'text-low')} />
                  </button>
                ))}
              </div>
              <div className={cn('grid transition-all duration-500 ease-out', complaint ? 'mt-4 grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0')}>
                <div className="overflow-hidden">
                  <div className="space-y-3 rounded-card bg-surface p-3">
                    <div className="flex items-center gap-2 text-[14px] font-semibold">
                      <IconChip icon={Construction} tone="urgent" size={32} />
                      Khiếu nại làm lại
                    </div>
                    <InputField
                      kind="textarea"
                      height={72}
                      placeholder="Nêu lý do chưa hài lòng (bắt buộc khi khiếu nại)"
                      value={reason}
                      disabled={submitting}
                      onChange={setReason}
                    />
                  </div>
                </div>
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3 [&>button]:w-full">
                <Button loading={submitting} disabled={submitting} onClick={() => void handleConfirm()}>
                  Xác nhận hài lòng
                </Button>
                <Button
                  variant="secondary"
                  loading={submitting}
                  disabled={!complaint || submitting}
                  onClick={() => void handleDispute()}
                >
                  Gửi khiếu nại
                </Button>
              </div>
            </section>
          </div>
        </div>
      )}
    </CitizenShell>
  )
}
