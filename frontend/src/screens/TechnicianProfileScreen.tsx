'use client'

import { useEffect, useRef, useState } from 'react'
import { BatteryMedium, Crosshair, Phone, RefreshCw, Signal, Smartphone, type LucideProps } from 'lucide-react'
import type { ComponentType } from 'react'
import { IconChip, cn, ic } from '../components/primitives'
import TechnicianShell, { type TechToast } from './TechnicianShell'
import { apiGetMe, apiUpdateShift, getStoredUser } from '../lib/backend-api'
import { isInitialBackendSyncDone } from '../data/tickets'
import { reverseGeocodeDaNang } from '../components/GoongBentoMap'

const pad = (n: number) => String(n).padStart(2, '0')
const SHIFT_STORAGE_KEY = 'urbana.tech_shift.v1'

interface BatteryManagerLike {
  level: number
  charging: boolean
  addEventListener: (type: string, listener: () => void) => void
  removeEventListener: (type: string, listener: () => void) => void
}

interface NavigatorExtended extends Navigator {
  getBattery?: () => Promise<BatteryManagerLike>
  connection?: { effectiveType?: string }
}

function getShiftWindowLabel(): string {
  const h = new Date().getHours()
  if (h >= 6 && h < 14) return 'Ca sáng 06:00 – 14:00'
  if (h >= 14 && h < 22) return 'Ca chiều 14:00 – 22:00'
  return 'Ca đêm 22:00 – 06:00'
}

function readShiftState(): { on: boolean; startedAt: number } {
  if (typeof window === 'undefined') return { on: true, startedAt: 0 }
  try {
    const raw = localStorage.getItem(SHIFT_STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as { on?: unknown; startedAt?: unknown }
      if (typeof parsed.on === 'boolean' && typeof parsed.startedAt === 'number') {
        return { on: parsed.on, startedAt: parsed.startedAt }
      }
    }
  } catch {
    // ignore storage errors
  }
  const initial = { on: true, startedAt: Date.now() }
  try {
    localStorage.setItem(SHIFT_STORAGE_KEY, JSON.stringify(initial))
  } catch {
    // ignore
  }
  return initial
}

function Stat({ icon, label, value, tone = 'neutral', off }: { icon: ComponentType<LucideProps>; label: string; value: string; tone?: 'neutral' | 'done' | 'high'; off?: boolean }) {
  return (
    <div className="flex items-center gap-3 rounded-tile bg-surface p-3">
      <IconChip icon={icon} tone={off ? 'neutral' : tone} size={40} />
      <div className="min-w-0">
        <p className="text-[12px] text-muted">{label}</p>
        <p className="truncate text-[14px] font-semibold">{value}</p>
      </div>
    </div>
  )
}

export default function TechnicianProfileScreen() {
  const [shift, setShift] = useState<{ on: boolean; startedAt: number }>(() => {
    const stored = getStoredUser()
    if (stored && typeof stored.is_on_shift === 'boolean') {
      return {
        on: stored.is_on_shift,
        startedAt: stored.shift_started_at ? new Date(stored.shift_started_at).getTime() : 0,
      }
    }
    return readShiftState()
  })
  const [shiftBusy, setShiftBusy] = useState(false)
  const [elapsedSec, setElapsedSec] = useState(0)
  const [online, setOnline] = useState(() => (typeof navigator !== 'undefined' ? navigator.onLine : true))
  const [netType, setNetType] = useState<string>(() => {
    const nav = typeof navigator !== 'undefined' ? (navigator as NavigatorExtended) : undefined
    return nav?.connection?.effectiveType?.toUpperCase() || ''
  })
  const [batteryText, setBatteryText] = useState<string>('Đang kiểm tra…')
  const [gpsText, setGpsText] = useState<string>('Đang xác định vị trí GPS…')
  const [toast, setToast] = useState<TechToast>(null)
  const timer = useRef<number | undefined>(undefined)

  const userName = getStoredUser()?.full_name || 'Kỹ thuật viên'
  const shiftWindow = getShiftWindowLabel()
  const synced = isInitialBackendSyncDone()
  const on = shift.on

  useEffect(() => {
    let active = true
    apiGetMe()
      .then((me) => {
        if (!active) return
        setShift({
          on: Boolean(me.is_on_shift),
          startedAt: me.shift_started_at ? new Date(me.shift_started_at).getTime() : 0,
        })
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!on) return
    const update = () => {
      if (shift.startedAt > 0) {
        setElapsedSec(Math.max(0, Math.floor((Date.now() - shift.startedAt) / 1000)))
      }
    }
    const t0 = window.setTimeout(update, 0)
    const i = window.setInterval(update, 1000)
    return () => {
      window.clearTimeout(t0)
      window.clearInterval(i)
    }
  }, [on, shift.startedAt])

  useEffect(() => {
    const syncOnline = () => {
      setOnline(navigator.onLine)
      const nav = navigator as NavigatorExtended
      setNetType(nav.connection?.effectiveType?.toUpperCase() || '')
    }
    window.addEventListener('online', syncOnline)
    window.addEventListener('offline', syncOnline)
    return () => {
      window.removeEventListener('online', syncOnline)
      window.removeEventListener('offline', syncOnline)
    }
  }, [])

  useEffect(() => {
    const nav = typeof navigator !== 'undefined' ? (navigator as NavigatorExtended) : undefined
    if (!nav?.getBattery) {
      const t = window.setTimeout(() => setBatteryText('Trình duyệt không hỗ trợ đọc pin'), 0)
      return () => window.clearTimeout(t)
    }
    let active = true
    let batRef: BatteryManagerLike | null = null
    const renderBat = () => {
      if (!active || !batRef) return
      const pct = Math.round(batRef.level * 100)
      setBatteryText(`${pct}% · ${batRef.charging ? 'Đang sạc' : 'Đang dùng pin'}`)
    }
    void nav.getBattery().then((bat) => {
      if (!active) return
      batRef = bat
      renderBat()
      bat.addEventListener('levelchange', renderBat)
      bat.addEventListener('chargingchange', renderBat)
    }).catch(() => {
      if (active) setBatteryText('Không đọc được trạng thái pin')
    })
    return () => {
      active = false
      if (batRef) {
        batRef.removeEventListener('levelchange', renderBat)
        batRef.removeEventListener('chargingchange', renderBat)
      }
    }
  }, [])

  useEffect(() => {
    if (!on) return
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      const t = window.setTimeout(() => setGpsText('Trình duyệt không hỗ trợ GPS'), 0)
      return () => window.clearTimeout(t)
    }
    let active = true
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        if (!active) return
        const { latitude, longitude, accuracy } = pos.coords
        const acc = Math.round(accuracy)
        void reverseGeocodeDaNang(longitude, latitude).then((geo) => {
          if (!active) return
          if (geo.inside && geo.address) {
            setGpsText(`Chính xác ${acc}m, ${geo.address}`)
          } else {
            setGpsText(`Chính xác ${acc}m (${latitude.toFixed(4)}, ${longitude.toFixed(4)})`)
          }
        })
      },
      () => {
        if (active) setGpsText('Chưa cấp quyền định vị GPS')
      },
      { enableHighAccuracy: true, timeout: 5000, maximumAge: 60000 },
    )
    return () => {
      active = false
    }
  }, [on])

  const flip = async () => {
    if (shiftBusy) return
    const nextOn = !on
    setShiftBusy(true)
    try {
      const updated = await apiUpdateShift(nextOn)
      const nextState = {
        on: Boolean(updated.is_on_shift),
        startedAt: updated.shift_started_at ? new Date(updated.shift_started_at).getTime() : Date.now(),
      }
      setShift(nextState)
      if (nextOn) setElapsedSec(0)
      setToast({
        kind: nextOn ? 'success' : 'info',
        text: nextOn ? 'Bạn đã sẵn sàng nhận nhiệm vụ' : 'Đã chuyển sang nghỉ ca',
      })
    } catch (err) {
      setToast({
        kind: 'error',
        text: err instanceof Error ? err.message : 'Không thể cập nhật trạng thái trực ban.',
      })
    } finally {
      setShiftBusy(false)
      window.clearTimeout(timer.current)
      timer.current = window.setTimeout(() => setToast(null), 2600)
    }
  }
  const h = Math.floor(elapsedSec / 3600), m = Math.floor((elapsedSec % 3600) / 60), s = elapsedSec % 60

  return (
    <TechnicianShell title="Trực ban" subtitle={`${userName} · Kỹ thuật viên hiện trường`} toast={toast}>
      <div className="grid gap-4 md:grid-cols-[1.4fr_1fr]">
        <button
          onClick={() => void flip()}
          disabled={shiftBusy}
          role="switch"
          aria-checked={on}
          className={cn('relative flex min-h-[320px] flex-col justify-between overflow-hidden rounded-card p-6 text-left shadow-card transition-colors duration-500 active:scale-[.99] disabled:opacity-70 md:min-h-[420px] md:p-8', on ? 'bg-ink text-white' : 'bg-low text-ink')}
        >
          <div className="flex items-center justify-between">
            <span className={cn('inline-flex h-8 items-center gap-2 rounded-full px-3 text-[12px] font-semibold', on ? 'bg-white/10' : 'bg-white/50')}>
              <span className="relative flex size-2.5">
                {on && <span className="absolute inset-0 animate-pulse-soft rounded-full bg-done" />}
                <span className={cn('relative size-2.5 rounded-full', on ? 'bg-done' : 'bg-muted')} />
              </span>
              {on ? 'Đang trực' : 'Ngoài ca'}
            </span>
            <span className="text-[12px] opacity-70">{shiftWindow}</span>
          </div>
          <div>
            <h2 className="text-[32px] leading-tight font-bold md:text-[40px]">{on ? 'Sẵn sàng nhận nhiệm vụ' : 'Nghỉ ca'}</h2>
            <p className="mt-2 text-[14px] opacity-70">{on ? 'IOC có thể giao phiếu mới cho bạn ngay.' : 'IOC không thể giao đích danh phiếu mới cho bạn khi đang nghỉ ca (phiếu chung của đơn vị vẫn hiển thị khi bạn vào ca).'}</p>
            <p className="mt-4 text-[24px] font-bold tabular-nums">{on ? `${pad(h)}:${pad(m)}:${pad(s)}` : '--:--:--'}<span className="ml-2 text-[12px] font-medium opacity-60">thời gian trực</span></p>
          </div>
          <span className={cn('flex h-16 w-32 items-center rounded-full p-2 transition-colors duration-500 md:h-20 md:w-40', on ? 'bg-white/15' : 'bg-white/50')}>
            <span className={cn('size-12 rounded-full shadow-card transition-all duration-500 md:size-16', on ? 'translate-x-16 bg-done md:translate-x-20' : 'translate-x-0 bg-white')} />
          </span>
        </button>

        <div className="flex flex-col gap-4">
          <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6">
            <h2 className="mb-3 text-[16px] font-semibold">Thiết bị công tác</h2>
            <div className="grid gap-2">
              <Stat icon={Smartphone} label="Thiết bị trình duyệt" value={online ? 'Đang kết nối hệ thống' : 'Ngoại tuyến'} tone={online ? 'done' : 'high'} off={!on} />
              <Stat icon={BatteryMedium} label="Pin" value={batteryText} tone="high" off={!on} />
              <Stat icon={Signal} label="Mạng" value={online ? (netType ? `Trực tuyến · ${netType}` : 'Trực tuyến') : 'Mất kết nối'} tone={online ? 'done' : 'high'} off={!on} />
              <Stat icon={RefreshCw} label="Đồng bộ dữ liệu" value={synced ? 'Đã đồng bộ PostgreSQL' : 'Đang tải dữ liệu…'} tone="done" off={!on} />
            </div>
          </section>
          <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6">
            <h2 className="mb-3 text-[16px] font-semibold">Định vị GPS</h2>
            <Stat icon={Crosshair} label={on ? 'Đang chia sẻ vị trí' : 'Đã tạm dừng chia sẻ'} value={on ? gpsText : 'IOC không thấy vị trí của bạn'} tone="done" off={!on} />
          </section>
          <a href="tel:1022" className="inline-flex h-14 items-center justify-center gap-2 rounded-full bg-accent text-[14px] font-semibold text-white shadow-card transition hover:bg-accent/90 active:scale-95">
            <Phone size={18} {...ic} />Gọi hotline IOC
          </a>
        </div>
      </div>
    </TechnicianShell>
  )
}
