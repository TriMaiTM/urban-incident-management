'use client'

import { useEffect, useState, type ReactNode } from 'react'
import { Gift, LogOut, Trophy } from 'lucide-react'
import { Button, IconChip } from '../components/primitives'
import { InputField } from '../components/data'
import { AdminRail, currentRole } from '../components/nav'
import { Alert, phoneOk } from './AuthShell'
import CitizenShell from './CitizenShell'
import DispatcherShell from './DispatcherShell'
import TechnicianShell from './TechnicianShell'
import {
  apiChangePassword,
  apiGetMe,
  apiGetMyRewards,
  apiUpdateProfile,
  clearAuthSession,
  getStoredUser,
  type ApiMyRewardsSummaryOut,
  type ApiUserOut,
} from '../lib/backend-api'

const ROLE_META = {
  citizen: { label: 'Công dân', sub: 'Tài khoản công dân Đà Nẵng' },
  dispatcher: { label: 'Điều phối viên IOC', sub: 'Trung tâm điều hành IOC Đà Nẵng' },
  technician: { label: 'Kỹ thuật viên', sub: 'Đội xử lý hiện trường Đà Nẵng' },
  admin: { label: 'Quản trị', sub: 'Quản trị hệ thống đô thị Đà Nẵng' },
} as const

type RoleKey = keyof typeof ROLE_META

function Frame({ role, sub, children }: { role: RoleKey; sub: string; children: ReactNode }) {
  if (role === 'citizen') return <CitizenShell title="Hồ sơ cá nhân" sub={sub}>{children}</CitizenShell>
  if (role === 'technician') return <TechnicianShell title="Hồ sơ cá nhân" subtitle={sub}>{children}</TechnicianShell>
  if (role === 'dispatcher') return <DispatcherShell title="Hồ sơ cá nhân" subtitle={sub}>{children}</DispatcherShell>
  return (
    <div className="fixed inset-0 overflow-auto bg-page">
      <div className="mx-auto flex min-h-screen w-full max-w-[1440px] gap-4 p-4">
        <div className="shrink-0"><AdminRail /></div>
        <div className="flex min-w-0 flex-1 flex-col gap-4">
          <header className="animate-rise">
            <h1 className="text-[24px] font-bold">Hồ sơ cá nhân</h1>
            <p className="mt-1 text-[12px] text-muted">{sub}</p>
          </header>
          {children}
        </div>
      </div>
    </div>
  )
}

export default function ProfileScreen() {
  const [user, setUser] = useState<ApiUserOut | null>(null)
  const [role, setRole] = useState<RoleKey>('citizen')
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [cur, setCur] = useState('')
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [pe, setPe] = useState<Record<string, string>>({})
  const [pwe, setPwe] = useState<Record<string, string>>({})
  const [pBanner, setPBanner] = useState<{ tone: 'error' | 'success'; text: string } | null>(null)
  const [wBanner, setWBanner] = useState<{ tone: 'error' | 'success'; text: string } | null>(null)
  const [busy, setBusy] = useState<'' | 'profile' | 'pw' | 'out'>('')
  const [rewards, setRewards] = useState<ApiMyRewardsSummaryOut | null>(null)

  useEffect(() => {
    const r = currentRole()
    const stored = getStoredUser()
    queueMicrotask(() => {
      setRole(r in ROLE_META ? (r as RoleKey) : 'citizen')
      if (stored) {
        setUser(stored)
        setName(stored.full_name || '')
        setPhone(stored.phone || '')
        const storedRole = stored.role.toLowerCase()
        if (storedRole in ROLE_META) setRole(storedRole as RoleKey)
      }
    })

    apiGetMe()
      .then((me) => {
        setUser(me)
        setName(me.full_name || '')
        setPhone(me.phone || '')
        const meRole = me.role.toLowerCase()
        if (meRole in ROLE_META) {
          setRole(meRole as RoleKey)
          if (meRole === 'citizen') {
            apiGetMyRewards().then(setRewards).catch(() => {})
          }
        }
      })
      .catch(() => {
        // 401 is handled by requestJson + ClientRouteShell
      })
  }, [])

  const saveProfile = async () => {
    const e: Record<string, string> = {}
    if (name.trim().split(/\s+/).length < 2) e.name = 'Nhập đầy đủ họ và tên'
    if (phone.trim() && !phoneOk(phone)) e.phone = 'Số điện thoại gồm 10 số, bắt đầu bằng 0'
    setPe(e)
    setPBanner(null)
    if (Object.keys(e).length) return

    setBusy('profile')
    try {
      const updated = await apiUpdateProfile({
        full_name: name.trim(),
        phone: phone.trim() || undefined,
      })
      setUser(updated)
      setName(updated.full_name || '')
      setPhone(updated.phone || '')
      setPBanner({ tone: 'success', text: 'Đã lưu thông tin cá nhân.' })
    } catch (err) {
      setPBanner({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Không lưu được thông tin, vui lòng thử lại.',
      })
    } finally {
      setBusy('')
    }
  }

  const savePw = async () => {
    const e: Record<string, string> = {}
    if (!cur) e.cur = 'Nhập mật khẩu hiện tại'
    if (pw.length < 8) e.pw = 'Mật khẩu mới tối thiểu 8 ký tự'
    else if (pw === cur) e.pw = 'Mật khẩu mới phải khác mật khẩu cũ'
    if (pw2 !== pw) e.pw2 = 'Mật khẩu nhập lại chưa khớp'
    setPwe(e)
    setWBanner(null)
    if (Object.keys(e).length) return

    setBusy('pw')
    try {
      await apiChangePassword(cur, pw)
      setWBanner({ tone: 'success', text: 'Đã đổi mật khẩu thành công.' })
      setCur('')
      setPw('')
      setPw2('')
    } catch (err) {
      setWBanner({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Không thể đổi mật khẩu. Kiểm tra lại mật khẩu hiện tại.',
      })
    } finally {
      setBusy('')
    }
  }

  const logout = () => {
    setBusy('out')
    clearAuthSession()
    window.location.replace('/auth/login')
  }

  const info = ROLE_META[role]
  const off = busy !== ''
  const initials = (name || user?.full_name || '?')
    .trim()
    .split(/\s+/)
    .slice(-2)
    .map((w) => w[0])
    .join('')
    .toUpperCase()
  const isGoogleOnly = user?.auth_provider === 'GOOGLE'

  const card = 'animate-rise rounded-card bg-card p-4 shadow-card md:p-6'
  return (
    <Frame role={role} sub={info.sub}>
      {role === 'citizen' && rewards && (
        <section className="mb-4 flex flex-wrap items-center justify-between gap-4 rounded-card bg-ink p-5 text-white shadow-card">
          <div className="flex items-center gap-3">
            <IconChip icon={Trophy} tone="urgent" size={48} />
            <div>
              <p className="text-[12px] text-white/70">Danh hiệu Công dân số</p>
              <p className="text-[18px] font-bold">
                {rewards.tier.name}
                {rewards.rank ? ` · Hạng #${rewards.rank}` : ''}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-6">
            <div className="text-right">
              <p className="text-[11px] text-white/60">Điểm khả dụng</p>
              <p className="text-[22px] font-bold tabular-nums">{rewards.available_points}</p>
            </div>
            <div className="text-right">
              <p className="text-[11px] text-white/60">Điểm vinh danh</p>
              <p className="text-[22px] font-bold tabular-nums">{rewards.lifetime_points}</p>
            </div>
            <Button
              variant="subtle"
              icon={Gift}
              onClick={() => {
                window.location.href = '/leaderboard'
              }}
            >
              Vinh danh & Đổi quà
            </Button>
          </div>
        </section>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <section className={`${card} space-y-4`}>
          <h2 className="text-[16px] font-semibold">Thông tin cá nhân</h2>
          <div className="flex items-center gap-4">
            <div className="relative flex size-20 shrink-0 items-center justify-center overflow-hidden rounded-full bg-ink text-[24px] font-bold text-white">
              {user?.avatar_url ? (
                <img src={user.avatar_url} alt={name} className="size-full object-cover" />
              ) : (
                initials
              )}
            </div>
            <div className="min-w-0">
              <p className="truncate text-[16px] font-semibold">{name || 'Đang tải…'}</p>
              {user?.email && <p className="truncate text-[12px] text-muted">{user.email}</p>}
              <span className="mt-1 inline-flex h-6 items-center rounded-full bg-surface px-3 text-[12px] font-semibold">
                {info.label}
              </span>
            </div>
          </div>
          <Alert tone={pBanner?.tone} text={pBanner?.text} />
          <InputField
            label="Họ và tên"
            placeholder="Họ và tên"
            value={name}
            disabled={off}
            error={pe.name}
            onChange={setName}
          />
          <InputField
            kind="tel"
            label="Số điện thoại"
            placeholder="09xx xxx xxx"
            value={phone}
            disabled={off}
            error={pe.phone}
            onChange={setPhone}
          />
          <div className="[&>button]:w-full">
            <Button
              loading={busy === 'profile'}
              disabled={off && busy !== 'profile'}
              onClick={saveProfile}
            >
              Lưu thay đổi
            </Button>
          </div>
        </section>

        <div className="flex flex-col gap-4">
          {!isGoogleOnly ? (
            <section className={`${card} space-y-4`}>
              <h2 className="text-[16px] font-semibold">Đổi mật khẩu</h2>
              <Alert tone={wBanner?.tone} text={wBanner?.text} />
              <InputField
                kind="password"
                label="Mật khẩu hiện tại"
                placeholder="Nhập mật khẩu hiện tại"
                value={cur}
                disabled={off}
                error={pwe.cur}
                onChange={setCur}
              />
              <InputField
                kind="password"
                label="Mật khẩu mới"
                placeholder="Tối thiểu 8 ký tự"
                value={pw}
                disabled={off}
                error={pwe.pw}
                onChange={setPw}
              />
              <InputField
                kind="password"
                label="Nhập lại mật khẩu mới"
                placeholder="Nhập lại mật khẩu mới"
                value={pw2}
                disabled={off}
                error={pwe.pw2}
                onChange={setPw2}
              />
              <div className="[&>button]:w-full">
                <Button
                  variant="secondary"
                  loading={busy === 'pw'}
                  disabled={off && busy !== 'pw'}
                  onClick={savePw}
                >
                  Đổi mật khẩu
                </Button>
              </div>
            </section>
          ) : (
            <section className={`${card} space-y-2`}>
              <h2 className="text-[16px] font-semibold">Bảo mật tài khoản Google</h2>
              <p className="text-[13px] text-muted">
                Tài khoản này đăng nhập bằng Google OAuth. Vui lòng quản lý mật khẩu và bảo mật 2 lớp trực tiếp trong cài đặt tài khoản Google của bạn.
              </p>
            </section>
          )}
          <section className={`${card} flex items-center justify-between gap-4`}>
            <div>
              <h2 className="text-[16px] font-semibold">Đăng xuất</h2>
              <p className="text-[12px] text-muted">Kết thúc phiên trên thiết bị này</p>
            </div>
            <Button
              variant="subtle"
              icon={LogOut}
              loading={busy === 'out'}
              disabled={off && busy !== 'out'}
              onClick={logout}
            >
              Đăng xuất
            </Button>
          </section>
        </div>
      </div>
    </Frame>
  )
}
