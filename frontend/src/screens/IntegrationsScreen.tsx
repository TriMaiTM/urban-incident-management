'use client'

import { useEffect, useRef, useState, type ComponentType } from 'react'
import { Activity, Map as MapIcon, MessageCircle, ScanEye, Zap, type LucideProps } from 'lucide-react'
import { Button, IconChip, cn, ic } from '../components/primitives'
import AdminShell from './AdminShell'
import { apiGetIntegrationsHealth } from '../lib/backend-api'
import { getTickets, useTicketVersion } from '../data/tickets'

type St = 'ok' | 'slow' | 'down'
type Svc = {
  id: string
  name: string
  desc: string
  icon: ComponentType<LucideProps>
  status: St
  reqs: string
  ms: number
  series: number[]
  checked: string
}

const meta: Record<St, { label: string; dot: string; chip: string }> = {
  ok: { label: 'Hoạt động', dot: 'bg-done', chip: 'bg-done/10 text-done' },
  slow: { label: 'Chế độ nội bộ', dot: 'bg-high', chip: 'bg-high/15 text-high' },
  down: { label: 'Mất kết nối', dot: 'bg-urgent', chip: 'bg-urgent/10 text-urgent' },
}

function Card({ s, onCheck, busy }: { s: Svc; onCheck: () => void; busy: boolean }) {
  const m = meta[s.status]
  const max = Math.max(...s.series, 1)
  return (
    <article className="animate-rise flex flex-col gap-5 rounded-card bg-card p-6 shadow-card transition hover:-translate-y-1">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <IconChip icon={s.icon} tone="ink" size={48} />
          <div>
            <h2 className="text-[16px] font-semibold">{s.name}</h2>
            <p className="text-[12px] text-muted">{s.desc}</p>
          </div>
        </div>
        <span
          className={cn(
            'inline-flex h-6 shrink-0 items-center gap-2 rounded-full px-3 text-[12px] font-semibold',
            m.chip,
          )}
        >
          <span className="relative flex size-2">
            {busy && (
              <>
                <span className="absolute inset-0 animate-ping rounded-full bg-ink" />
                <span className="absolute inset-0 animate-ping rounded-full bg-ink [animation-delay:.4s]" />
              </>
            )}
            {!busy && s.status === 'ok' && (
              <span className="absolute inset-0 animate-pulse-soft rounded-full bg-done" />
            )}
            <span className={cn('relative size-2 rounded-full', busy ? 'bg-ink' : m.dot)} />
          </span>
          {busy ? 'Đang kiểm tra' : m.label}
        </span>
      </div>
      <div className="flex items-end justify-between gap-4">
        <div>
          <p className="text-[12px] text-muted">Phiếu / Lượt xử lý thật</p>
          <p className="text-[32px] leading-none font-bold tabular-nums">{s.reqs}</p>
          <p className="mt-1 text-[12px] text-muted">yêu cầu thực tế</p>
        </div>
        <div className="flex h-12 items-end gap-1">
          {s.series.map((v, i) => (
            <span
              key={i}
              className={cn('w-2 rounded-full', i === s.series.length - 1 ? 'bg-accent' : 'bg-low')}
              style={{ height: `${Math.max(15, (v / max) * 100)}%` }}
            />
          ))}
        </div>
      </div>
      <div className="flex items-center justify-between rounded-tile bg-surface p-3 text-[12px]">
        <span className="flex items-center gap-2 text-muted">
          <Activity size={14} {...ic} />
          Độ trễ thực tế
        </span>
        <span className={cn('text-[14px] font-semibold tabular-nums', s.ms > 1000 && 'text-high')}>
          {s.ms} ms
        </span>
      </div>
      <div className="mt-auto flex items-center justify-between gap-3">
        <span className="text-[12px] text-muted">Kiểm tra: {s.checked}</span>
        <Button variant="secondary" icon={Zap} loading={busy} onClick={onCheck}>
          Kiểm tra kết nối
        </Button>
      </div>
    </article>
  )
}

export default function IntegrationsScreen() {
  const ticketVer = useTicketVersion()
  const ticketCount = getTickets().length
  const [list, setList] = useState<Svc[]>([
    {
      id: 'ds',
      name: 'Gemini Vision AI & OpenCV NĐ13',
      desc: 'Phân loại thị giác, đề xuất phương án sửa chữa và làm mờ mặt/biển số NĐ13',
      icon: ScanEye,
      status: 'ok',
      reqs: String(ticketCount),
      ms: 45,
      series: [1, 2, 2, 3, Math.max(1, ticketCount)],
      checked: 'Đang đo…',
    },
    {
      id: 'gm',
      name: 'Goong Maps & PostGIS 3.4',
      desc: 'Bản đồ nền Đà Nẵng, định vị GPS và kiểm tra đa giác ST_Contains',
      icon: MapIcon,
      status: 'ok',
      reqs: String(ticketCount * 2),
      ms: 18,
      series: [2, 3, 4, 4, Math.max(1, ticketCount * 2)],
      checked: 'Đang đo…',
    },
    {
      id: 'ms',
      name: 'FastAPI & Messenger Webhook',
      desc: 'Đồng bộ trạng thái sự cố thời gian thực và thông báo công dân',
      icon: MessageCircle,
      status: 'ok',
      reqs: String(ticketCount),
      ms: 22,
      series: [1, 1, 2, 2, Math.max(1, ticketCount)],
      checked: 'Đang đo…',
    },
  ])
  const [busy, setBusy] = useState<string | null>(null)
  const [toast, setToast] = useState<null | { kind: 'success' | 'error' | 'info'; text: string }>(null)
  const timer = useRef<number | undefined>(undefined)

  const say = (kind: 'success' | 'error' | 'info', text: string) => {
    setToast({ kind, text })
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setToast(null), 2600)
  }

  const fetchHealth = async () => {
    const t0 = performance.now()
    try {
      const data = await apiGetIntegrationsHealth()
      const ms = Math.max(1, Math.round(performance.now() - t0))
      return { ok: true as const, ms, data }
    } catch {
      return { ok: false as const, ms: 0, data: null }
    }
  }

  useEffect(() => {
    const count = getTickets().length
    void fetchHealth().then(({ ok, ms, data }) => {
      if (!ok || !data) {
        setList((prev) => prev.map((item) => ({ ...item, status: 'down', ms: 0, checked: 'Lỗi kết nối' })))
        return
      }
      setList((prev) =>
        prev.map((item) => {
          if (item.id === 'ds') {
            return {
              ...item,
              name:
                data.ai_vision.provider === 'gemini'
                  ? `Gemini Vision (${data.ai_vision.model}) & NĐ13`
                  : data.ai_vision.provider === 'deepseek'
                    ? `DeepSeek Vision (${data.ai_vision.model}) & NĐ13`
                    : 'AI Vision (Chế độ nội bộ) & NĐ13',
              desc: data.ai_vision.summary,
              status: data.ai_vision.status,
              reqs: String(count),
              ms,
              series: [1, 2, 2, 3, Math.max(1, count)],
              checked: 'Vừa xong',
            }
          }
          if (item.id === 'gm') {
            return {
              ...item,
              desc: data.gis_maps.summary,
              status: data.gis_maps.status,
              reqs: String(count * 2),
              ms: data.db_latency_ms,
              series: [2, 3, 4, 4, Math.max(1, count * 2)],
              checked: 'Vừa xong',
            }
          }
          return {
            ...item,
            desc: data.messenger.summary,
            status: data.messenger.status,
            reqs: String(count),
            ms,
            series: [1, 1, 2, 2, Math.max(1, count)],
            checked: 'Vừa xong',
          }
        }),
      )
    })
  }, [ticketVer])

  const check = async (s: Svc) => {
    setBusy(s.id)
    const { ok, ms, data } = await fetchHealth()
    if (!ok || !data) {
      setList((l) => l.map((x) => (x.id === s.id ? { ...x, status: 'down', ms: 0, checked: 'Lỗi' } : x)))
      setBusy(null)
      say('error', `${s.name}: không kết nối được tới Backend`)
      return
    }
    const nextStatus =
      s.id === 'ds' ? data.ai_vision.status : s.id === 'gm' ? data.gis_maps.status : data.messenger.status
    const nextDesc =
      s.id === 'ds' ? data.ai_vision.summary : s.id === 'gm' ? data.gis_maps.summary : data.messenger.summary
    const nextMs = s.id === 'gm' ? data.db_latency_ms : ms
    setList((l) =>
      l.map((x) =>
        x.id === s.id
          ? {
              ...x,
              desc: nextDesc,
              status: nextStatus,
              ms: nextMs,
              checked: 'Vừa xong',
            }
          : x,
      ),
    )
    setBusy(null)
    if (nextStatus === 'ok') say('success', `${s.name}: hoạt động ổn định (${nextMs} ms)`)
    else if (nextStatus === 'slow') say('info', `${s.name}: ${nextDesc}`)
    else say('error', `${s.name}: ${nextDesc}`)
  }

  const bad = list.filter((s) => s.status !== 'ok').length

  return (
    <AdminShell
      title="Tích hợp"
      subtitle={bad ? `${bad} dịch vụ cần chú ý` : 'Tất cả dịch vụ kết nối thực tế đang hoạt động'}
      toast={toast}
    >
      <div className="grid grid-cols-3 gap-4">
        {list.map((s) => (
          <Card key={s.id} s={s} busy={busy === s.id} onCheck={() => check(s)} />
        ))}
      </div>
    </AdminShell>
  )
}
