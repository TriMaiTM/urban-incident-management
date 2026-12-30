'use client'

import { useEffect, useRef, useState } from 'react'
import { Send, Star, Trash2 } from 'lucide-react'
import { Avatar, Button, ErrorState, Skeleton, StatusPill, cn, ic } from '../components/primitives'
import { EvidenceUploadCard, InputField, MapBentoViewport, Timeline } from '../components/data'
import { ModalDialog } from '../components/nav'
import CitizenShell, { type CitizenToast } from './CitizenShell'
import { steps, toReport } from './citizenData'
import { mapApiIncidentToTicket, upsertBackendIncident } from '../data/tickets'
import {
  apiAddIncidentNote,
  apiCancelIncident,
  apiGetIncidentDetail,
  getStoredUser,
  type ApiIncidentDetailOut,
} from '../lib/backend-api'

type Msg = { from: 'me' | 'ioc'; text: string; time: string }

const nowStr = () => {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

const formatTime = (iso: string) => {
  const d = new Date(iso)
  return Number.isNaN(d.getTime())
    ? nowStr()
    : `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

const historyToMsgs = (detail: ApiIncidentDetailOut, fallbackTime: string): Msg[] => {
  const hist = detail.history ?? []
  if (hist.length === 0) return [{ from: 'ioc', text: 'Đã tiếp nhận phiếu của bạn.', time: fallbackTime }]
  return hist.map((h) => ({
    from: detail.citizen_id && h.actor_id === detail.citizen_id ? 'me' : 'ioc',
    text: h.note || `${h.from_status ?? ''} → ${h.to_status}`,
    time: formatTime(h.created_at),
  }))
}

export default function ReportDetailScreen({ id }: { id: string }) {
  const [detail, setDetail] = useState<ApiIncidentDetailOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [confirm, setConfirm] = useState(false)
  const [toast, setToast] = useState<CitizenToast>(null)
  const [text, setText] = useState('')
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [busyAction, setBusyAction] = useState(false)
  const scroller = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let active = true
    apiGetIncidentDetail(id)
      .then((d) => {
        if (!active) return
        setDetail(d)
        setLoadError(null)
        const mapped = upsertBackendIncident(d)
        setMsgs(historyToMsgs(d, mapped.at.SUBMITTED ? formatTime(new Date(mapped.at.SUBMITTED).toISOString()) : ''))
      })
      .catch((err) => {
        if (!active) return
        setLoadError(err instanceof Error ? err.message : 'Không tìm thấy phiếu phản ánh.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [id])

  useEffect(() => {
    scroller.current?.scrollTo({ top: 9999, behavior: 'smooth' })
  }, [msgs])

  const say = (kind: 'success' | 'error' | 'info', msg: string) => {
    setToast({ kind, text: msg })
    setTimeout(() => setToast(null), 2600)
  }

  if (loading) {
    return (
      <CitizenShell title="Chi tiết phản ánh" sub={id}>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
          <div className="flex flex-col gap-4 md:col-span-7">
            <Skeleton className="h-[240px] rounded-card" />
            <Skeleton className="h-[140px] rounded-card" />
            <Skeleton className="h-[260px] rounded-card" />
          </div>
          <div className="flex flex-col gap-4 md:col-span-5">
            <Skeleton className="h-[200px] rounded-card" />
            <Skeleton className="h-[320px] rounded-card" />
          </div>
        </div>
      </CitizenShell>
    )
  }

  if (!detail || loadError) {
    return (
      <CitizenShell title="Chi tiết phản ánh" sub={id}>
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
  const rejected = r.raw === 'REJECTED'
  const canCancel = isOwner && (r.raw === 'SUBMITTED' || r.raw === 'TRIAGED')
  const canRate = isOwner && r.raw === 'CONFIRMED'

  const submitText = async () => {
    const trimmed = text.trim()
    if (!trimmed || busyAction) return
    setBusyAction(true)
    try {
      const updated = await apiAddIncidentNote(r.id, trimmed)
      setDetail(updated)
      upsertBackendIncident(updated)
      setMsgs(historyToMsgs(updated, r.times[0] ?? ''))
      setText('')
      say('success', 'Đã gửi ghi chú bổ sung')
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể gửi ghi chú lúc này')
    } finally {
      setBusyAction(false)
    }
  }

  const tlSteps = rejected
    ? [
        { label: 'Tiếp nhận', time: r.times[0] },
        { label: 'Phân loại', time: r.times[1] },
        { label: 'Từ chối', time: r.times[2] },
      ]
    : steps.map((label, i) => ({ label, time: r.times[i] }))

  const hero = (
    <section
      className="animate-rise relative flex flex-col justify-between gap-8 overflow-hidden rounded-card p-6 text-white shadow-card md:min-h-[240px]"
      style={{ background: 'radial-gradient(110% 130% at 100% 100%, rgba(229,37,27,0.6) 0%, rgba(229,37,27,0) 60%), #111111' }}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-[12px] text-white/60">{r.title}</p>
        {rejected ? (
          <span className="inline-flex h-6 items-center rounded-full bg-white/15 px-3 text-[12px] font-semibold">
            Từ chối
          </span>
        ) : (
          <StatusPill level={r.status === 'done' ? 'done' : r.level} />
        )}
      </div>
      <div>
        <p className="text-[32px] leading-none font-bold tabular-nums md:text-[40px]">{r.id}</p>
        {canCancel && (
          <div className="mt-6">
            <Button variant="subtle" icon={Trash2} loading={busyAction} onClick={() => setConfirm(true)}>
              Hủy phản ánh
            </Button>
          </div>
        )}
        {r.status === 'done' && (
          <div className="mt-6">
            {r.rated ? (
              <span className="inline-flex h-10 items-center gap-2 rounded-full bg-white/15 px-4 text-[14px] font-semibold">
                <Star size={16} {...ic} className="fill-white" />
                {r.rated}/5
              </span>
            ) : canRate ? (
              <Button variant="subtle" icon={Star} onClick={() => { window.location.href = `/citizen/feedback/${r.id}` }}>
                Đánh giá
              </Button>
            ) : null}
          </div>
        )}
      </div>
    </section>
  )

  return (
    <CitizenShell title="Chi tiết phản ánh" sub={`${r.address} · ${r.date}`} toast={toast}>
      {confirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4">
          <div className="w-full max-w-[420px]">
            <ModalDialog
              variant="modal"
              title="Hủy phản ánh?"
              confirm="Xác nhận"
              cancelLabel="Giữ lại"
              onCancel={() => setConfirm(false)}
              onConfirm={async () => {
                setConfirm(false)
                setBusyAction(true)
                try {
                  const updated = await apiCancelIncident(r.id)
                  setDetail(updated)
                  upsertBackendIncident(updated)
                  setMsgs(historyToMsgs(updated, r.times[0] ?? ''))
                  say('success', 'Đã hủy phản ánh')
                } catch (err) {
                  say('error', err instanceof Error ? err.message : 'Không thể hủy phản ánh')
                } finally {
                  setBusyAction(false)
                }
              }}
            >
              <p className="text-[14px] text-muted">{r.id}</p>
            </ModalDialog>
          </div>
        </div>
      )}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
        <div className="flex flex-col gap-4 md:col-span-7">
          {hero}
          <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '80ms' }}>
            <h2 className="mb-6 text-[16px] font-semibold">Tiến độ</h2>
            <Timeline rejected={rejected} current={rejected ? 2 : r.step} steps={tlSteps} />
          </section>
          <section className="animate-rise rounded-card bg-card p-2 shadow-card" style={{ animationDelay: '140ms' }}>
            <EvidenceUploadCard state="done" imageUrl={r.imageUrl} height={260} />
          </section>
        </div>

        <div className="flex flex-col gap-4 md:col-span-5">
          <section className="animate-rise relative h-[200px] overflow-hidden rounded-card shadow-card" style={{ animationDelay: '100ms' }}>
            <MapBentoViewport
              fill
              detailed
              pins={[]}
              controls="bottom"
              userPin={{ x: r.x, y: r.y, lat: r.lat, lng: r.lng, level: r.level, radius: 30 }}
            />
          </section>
          <section className="animate-rise flex flex-col rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '160ms' }}>
            <h2 className="mb-4 text-[16px] font-semibold">Nhắn IOC</h2>
            <div ref={scroller} className="mb-4 flex max-h-[260px] min-h-[140px] flex-col gap-3 overflow-y-auto">
              {msgs.map((m, i) => (
                <div key={i} className={cn('flex animate-rise items-end gap-2', m.from === 'me' && 'flex-row-reverse')}>
                  {m.from === 'ioc' && <Avatar name="IOC Đà Nẵng" size={32} color={1} />}
                  <div className={cn('max-w-[75%] rounded-card p-3 text-[14px]', m.from === 'me' ? 'rounded-br-md bg-ink text-white' : 'rounded-bl-md bg-surface')}>
                    {m.text}
                    <p className={cn('mt-1 text-[12px]', m.from === 'me' ? 'text-white/60' : 'text-muted')}>{m.time}</p>
                  </div>
                </div>
              ))}
            </div>
            {!rejected && isOwner && (
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <InputField
                    placeholder="Gửi thêm mô tả"
                    value={text}
                    disabled={busyAction}
                    onChange={setText}
                  />
                </div>
                <Button icon={Send} loading={busyAction} disabled={!text.trim() || busyAction} onClick={() => void submitText()} />
              </div>
            )}
          </section>
        </div>
      </div>
    </CitizenShell>
  )
}
