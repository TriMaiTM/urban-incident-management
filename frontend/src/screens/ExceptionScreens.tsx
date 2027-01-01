'use client'

import { useEffect, useState } from 'react'
import { Check, Copy, MessageCircle, Phone, Search } from 'lucide-react'
import { Button, cn, ic } from '../components/primitives'
import { InputField } from '../components/data'
import ExceptionShell from '../components/ExceptionShell'
import { clearAuthSession, getStoredUser } from '../lib/backend-api'

const go = (href: string) => () => {
  window.location.href = href
}
const home: Record<string, string> = {
  citizen: '/',
  dispatcher: '/dispatcher/command-center',
  technician: '/technician/tasks',
  admin: '/admin/analytics',
}
const hotline =
  'inline-flex h-12 items-center justify-center gap-2 rounded-full px-6 text-[14px] font-semibold whitespace-nowrap transition active:scale-95'

/* 30. 404 */
export function NotFoundScreen() {
  const [code, setCode] = useState('')
  const [err, setErr] = useState('')
  const find = () => {
    const c = code.trim().toUpperCase()
    if (!/^DN-\d{6}-[A-Z0-9]{4}$/.test(c)) {
      return setErr('Mã phiếu có dạng DN-YYYYMM-XXXX (vd: DN-202611-DVCP)')
    }
    setErr('')
    window.location.href = `/tracking/${c}`
  }
  return (
    <ExceptionShell
      art="notfound"
      title="Không tìm thấy trang"
      sub="Đường dẫn hoặc mã phiếu sự cố không tồn tại"
      actions={
        <>
          <Button variant="subtle" size="lg" onClick={go('/report')}>
            Gửi phản ánh mới
          </Button>
          <Button size="lg" onClick={go('/')}>
            Về Trang chủ
          </Button>
        </>
      }
    >
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <InputField
            kind="search"
            placeholder="Tìm mã phiếu, vd DN-202611-DVCP"
            value={code}
            error={err}
            onChange={(v) => {
              setCode(v)
              setErr('')
            }}
          />
        </div>
        <Button icon={Search} onClick={find}>
          Tìm
        </Button>
      </div>
    </ExceptionShell>
  )
}

/* 31. 403 */
export function ForbiddenScreen() {
  const user = typeof window !== 'undefined' ? getStoredUser() : null
  const role = user?.role ? user.role.toLowerCase() : 'citizen'
  const out = () => {
    clearAuthSession()
    window.location.href = '/auth/login'
  }
  return (
    <ExceptionShell
      art="forbidden"
      title="Khu vực tác chiến nội bộ"
      sub="Bạn không có quyền truy cập"
      actions={
        <>
          <Button variant="subtle" size="lg" onClick={out}>
            Đăng xuất đổi tài khoản
          </Button>
          <Button size="lg" onClick={go(home[role] ?? '/')}>
            Về trang làm việc của bạn
          </Button>
        </>
      }
    />
  )
}

/* 32. 500 */
export function ServerErrorScreen() {
  const [trace] = useState(
    () => `TR-${Date.now().toString(36).toUpperCase().slice(-6)}-${Math.random().toString(36).slice(2, 6).toUpperCase()}`,
  )
  const [copied, setCopied] = useState(false)
  const copy = () => {
    navigator.clipboard?.writeText(trace).catch(() => {})
    setCopied(true)
    setTimeout(() => setCopied(false), 1600)
  }
  return (
    <ExceptionShell
      art="server"
      title="Máy chủ đang xử lý lỗi đột xuất"
      sub="Vui lòng thử lại sau"
      actions={
        <>
          <Button variant="subtle" size="lg" onClick={() => window.location.reload()}>
            Tải lại trang
          </Button>
          <a href="tel:1022" className={cn(hotline, 'bg-accent text-white shadow-card hover:bg-accent/90')}>
            <Phone size={16} {...ic} />
            Gọi hotline hỗ trợ 1022
          </a>
        </>
      }
    >
      <div className="flex items-center justify-between gap-3 rounded-tile bg-surface p-3">
        <div className="min-w-0">
          <p className="text-[12px] text-muted">Mã tham chiếu lỗi (Trace ID)</p>
          <p className="truncate text-[14px] font-semibold tabular-nums">{trace}</p>
        </div>
        <button
          onClick={copy}
          className="inline-flex h-8 shrink-0 items-center gap-1 rounded-full bg-card px-3 text-[12px] font-semibold shadow-card transition active:scale-95"
        >
          {copied ? <Check size={14} {...ic} /> : <Copy size={14} {...ic} />}
          {copied ? 'Đã chép' : 'Sao chép'}
        </button>
      </div>
    </ExceptionShell>
  )
}

/* 33. Bảo trì */
export function MaintenanceScreen() {
  const [target, setTarget] = useState(0)
  const [now, setNow] = useState(0)
  useEffect(() => {
    const saved = Number(sessionStorage.getItem('urbana.maint'))
    const endAt = saved || Date.now() + (2 * 3600 + 15 * 60) * 1000
    sessionStorage.setItem('urbana.maint', String(endAt))
    queueMicrotask(() => {
      setTarget(endAt)
      setNow(Date.now())
    })
    const i = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(i)
  }, [])
  const left = target && now ? Math.max(0, Math.round((target - now) / 1000)) : 0
  const parts: [number, string][] = [
    [Math.floor(left / 3600), 'giờ'],
    [Math.floor((left % 3600) / 60), 'phút'],
    [left % 60, 'giây'],
  ]
  return (
    <ExceptionShell
      art="maintenance"
      title="Hệ thống đang bảo trì định kỳ"
      sub={left ? 'Dự kiến mở lại dịch vụ sau' : 'Dịch vụ đã sẵn sàng trở lại'}
      actions={
        <>
          <a href="tel:1022" className={cn(hotline, 'bg-ink text-white hover:bg-ink/85')}>
            <Phone size={16} {...ic} />
            Tổng đài 1022 Đà Nẵng
          </a>
          <a
            href="https://facebook.com"
            target="_blank"
            rel="noreferrer"
            className={cn(hotline, 'bg-surface hover:bg-page')}
          >
            <MessageCircle size={16} {...ic} />
            Fanpage Facebook IOC
          </a>
        </>
      }
    >
      {left > 0 ? (
        <div className="grid grid-cols-3 gap-3" aria-live="off">
          {parts.map(([n, l], i) => (
            <div key={l} className={cn('rounded-tile py-3 text-center', i === 0 ? 'bg-ink text-white' : 'bg-surface')}>
              <p className="text-[32px] leading-none font-bold tabular-nums">{String(n).padStart(2, '0')}</p>
              <p className={cn('mt-1 text-[12px]', i === 0 ? 'text-white/70' : 'text-muted')}>{l}</p>
            </div>
          ))}
        </div>
      ) : (
        <div className="[&>button]:w-full">
          <Button
            size="lg"
            onClick={() => {
              sessionStorage.removeItem('urbana.maint')
              window.location.href = '/'
            }}
          >
            Vào lại hệ thống
          </Button>
        </div>
      )}
      <p className="mt-4 text-center text-[12px] text-muted">
        Trong thời gian bảo trì, bạn vẫn gửi được phản ánh qua một trong hai kênh bên dưới.
      </p>
    </ExceptionShell>
  )
}

/* 34. Ngoại tuyến */
export function OfflineScreen() {
  const [online, setOnline] = useState(true)
  const [msg, setMsg] = useState<null | { ok: boolean; text: string }>(null)

  useEffect(() => {
    queueMicrotask(() => setOnline(navigator.onLine))
    const onUp = () => setOnline(true)
    const onDown = () => setOnline(false)
    window.addEventListener('online', onUp)
    window.addEventListener('offline', onDown)
    return () => {
      window.removeEventListener('online', onUp)
      window.removeEventListener('offline', onDown)
    }
  }, [])

  const retry = () => {
    if (navigator.onLine) {
      setOnline(true)
      setMsg({ ok: true, text: 'Đã khôi phục kết nối mạng.' })
      window.location.href = '/'
    } else {
      setOnline(false)
      setMsg({ ok: false, text: 'Vẫn chưa có kết nối mạng. Vui lòng kiểm tra Wi-Fi hoặc dữ liệu di động.' })
    }
  }

  return (
    <ExceptionShell
      art="offline"
      title={online ? 'Đã kết nối lại' : 'Bạn đang ngoại tuyến'}
      sub={online ? 'Bạn có thể quay lại sử dụng hệ thống' : 'Không thể kết nối tới máy chủ. Vui lòng kiểm tra mạng của bạn.'}
      actions={
        <>
          <Button variant="subtle" size="lg" onClick={go('/')}>
            Về Trang chủ
          </Button>
          <Button size="lg" onClick={retry}>
            Thử kết nối lại
          </Button>
        </>
      }
    >
      {msg && (
        <div
          role="alert"
          className={cn(
            'animate-rise rounded-tile p-3 text-[14px]',
            msg.ok ? 'bg-done/10 text-done' : 'bg-urgent/10 text-urgent',
          )}
        >
          {msg.text}
        </div>
      )}
    </ExceptionShell>
  )
}
