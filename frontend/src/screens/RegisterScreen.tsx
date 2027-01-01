'use client'

import { useState } from 'react'
import { InputField } from '../components/data'
import { Alert, AuthShell, Primary, Title, emailOk, phoneOk } from './AuthShell'
import { apiRegister } from '../lib/backend-api'

export default function RegisterScreen() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [errs, setErrs] = useState<Record<string, string>>({})
  const [banner, setBanner] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)

  const submit = async () => {
    const e: Record<string, string> = {}
    const cleanName = name.trim()
    const cleanEmail = email.trim()
    const cleanPhone = phone.replace(/\s/g, '')

    if (cleanName.split(/\s+/).length < 2) e.name = 'Nhập đầy đủ họ và tên'
    if (!cleanEmail && !cleanPhone) {
      e.email = 'Nhập ít nhất Email hoặc Số điện thoại'
    } else {
      if (cleanEmail && !emailOk(cleanEmail)) e.email = 'Email không hợp lệ'
      if (cleanPhone && !phoneOk(cleanPhone)) e.phone = 'Số điện thoại gồm 10 số, bắt đầu bằng 0'
    }
    if (pw.length < 8) e.pw = 'Mật khẩu tối thiểu 8 ký tự'
    if (pw2 !== pw) e.pw2 = 'Mật khẩu nhập lại chưa khớp'

    setErrs(e)
    setBanner(null)
    if (Object.keys(e).length) return

    setBusy(true)
    try {
      await apiRegister({
        full_name: cleanName,
        email: cleanEmail || undefined,
        phone: cleanPhone || undefined,
        password: pw,
      })
      setDone(true)
      window.location.href = '/'
    } catch (err) {
      setBanner(
        err instanceof Error
          ? err.message
          : 'Không thể đăng ký tài khoản. Vui lòng kiểm tra lại thông tin.',
      )
      setBusy(false)
    }
  }

  const strength = Math.min(
    4,
    [pw.length >= 8, /[A-Z]/.test(pw), /\d/.test(pw), /[^A-Za-z0-9]/.test(pw)].filter(Boolean).length,
  )

  return (
    <AuthShell headline={<>Lưu giữ mọi phản ánh<br />của bạn ở một nơi.</>}>
      <Title title="Đăng ký tài khoản" sub="Dành cho công dân Đà Nẵng" />
      <Alert text={banner} />
      <Alert tone="success" text={done ? 'Đăng ký thành công, đang chuyển bạn về trang chủ…' : null} />
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <InputField
          label="Họ và tên"
          placeholder="Nguyễn Văn A"
          value={name}
          disabled={busy || done}
          error={errs.name}
          onChange={setName}
        />
        <InputField
          kind="email"
          label="Email"
          placeholder="ten@email.com"
          value={email}
          disabled={busy || done}
          error={errs.email}
          onChange={setEmail}
        />
        <InputField
          kind="tel"
          label="Số điện thoại (tùy chọn nếu đã có Email)"
          placeholder="09xx xxx xxx"
          value={phone}
          disabled={busy || done}
          error={errs.phone}
          onChange={setPhone}
        />
        <div>
          <InputField
            kind="password"
            label="Mật khẩu"
            placeholder="Tối thiểu 8 ký tự"
            value={pw}
            disabled={busy || done}
            error={errs.pw}
            onChange={setPw}
          />
          <div className="mt-2 flex gap-1">
            {[0, 1, 2, 3].map((i) => (
              <span
                key={i}
                className={`h-1 flex-1 rounded-full transition ${i < strength ? (strength < 3 ? 'bg-high' : 'bg-done') : 'bg-surface'}`}
              />
            ))}
          </div>
        </div>
        <InputField
          kind="password"
          label="Nhập lại mật khẩu"
          placeholder="Nhập lại mật khẩu"
          value={pw2}
          disabled={busy || done}
          error={errs.pw2}
          onChange={setPw2}
        />
        <Primary type="submit" loading={busy} disabled={done}>
          Đăng ký tài khoản
        </Primary>
      </form>
      <p className="mt-6 text-center text-[14px] text-muted">
        Đã có tài khoản?{' '}
        <a href="/auth/login" className="font-semibold text-ink underline">
          Đăng nhập
        </a>
      </p>
    </AuthShell>
  )
}
