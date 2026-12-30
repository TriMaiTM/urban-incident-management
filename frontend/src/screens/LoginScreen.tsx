'use client'

import { useEffect, useRef, useState } from 'react'
import { PillTab } from '../components/primitives'
import { InputField } from '../components/data'
import { Alert, AuthShell, Primary, Title, emailOk, phoneOk } from './AuthShell'
import { ROLE_DEMO_EMAILS, apiGoogleLogin, apiLogin } from '../lib/backend-api'
import { ROLE_HOME_PATHS, getRoutePolicy } from '../components/ClientRouteShell'

interface GoogleCredentialResponse {
  credential?: string
}

interface GoogleIdentityAccountsId {
  initialize: (config: {
    client_id: string
    callback: (response: GoogleCredentialResponse) => void
  }) => void
  renderButton: (
    parent: HTMLElement,
    options: {
      theme?: 'outline' | 'filled_blue' | 'filled_black'
      size?: 'large' | 'medium' | 'small'
      width?: number
      text?: 'signin_with' | 'signup_with' | 'continue_with'
      shape?: 'pill' | 'rectangular'
      locale?: string
    },
  ) => void
}

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: GoogleIdentityAccountsId
      }
    }
  }
}

const GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID?.trim() || ''
const IS_GOOGLE_CONFIGURED =
  Boolean(GOOGLE_CLIENT_ID) &&
  !GOOGLE_CLIENT_ID.toLowerCase().includes('your-') &&
  !GOOGLE_CLIENT_ID.toLowerCase().includes('placeholder')
const DEV_MENU_ENABLED = process.env.NEXT_PUBLIC_ENABLE_DEV_MENU === 'true'

function redirectAfterLogin(
  role: 'CITIZEN' | 'DISPATCHER' | 'TECHNICIAN' | 'ADMIN',
  nextPath: string | null,
) {
  if (
    nextPath &&
    nextPath.startsWith('/') &&
    !nextPath.startsWith('//') &&
    !nextPath.startsWith('/auth') &&
    nextPath !== '/profile'
  ) {
    const policy = getRoutePolicy(nextPath)
    if (policy === 'PUBLIC' || policy === 'ANY_AUTH' || policy === role) {
      window.location.href = nextPath
      return
    }
  }
  window.location.href = ROLE_HOME_PATHS[role] ?? '/'
}

function GoogleSignInButton({
  disabled,
  onCredential,
  onError,
}: {
  disabled: boolean
  onCredential: (credential: string) => void
  onError: (msg: string) => void
}) {
  const containerRef = useRef<HTMLDivElement>(null)
  const onCredentialRef = useRef(onCredential)
  const onErrorRef = useRef(onError)

  useEffect(() => {
    onCredentialRef.current = onCredential
    onErrorRef.current = onError
  }, [onCredential, onError])

  useEffect(() => {
    if (!IS_GOOGLE_CONFIGURED || typeof window === 'undefined') return

    let cancelled = false
    const initButton = () => {
      if (cancelled || !containerRef.current || !window.google?.accounts?.id) return
      try {
        containerRef.current.innerHTML = ''
        window.google.accounts.id.initialize({
          client_id: GOOGLE_CLIENT_ID,
          callback: (response) => {
            if (!response.credential) {
              onErrorRef.current('Không nhận được mã xác thực từ Google. Vui lòng thử lại.')
              return
            }
            onCredentialRef.current(response.credential)
          },
        })
        const width = Math.min(360, containerRef.current.offsetWidth || 360)
        window.google.accounts.id.renderButton(containerRef.current, {
          theme: 'outline',
          size: 'large',
          shape: 'pill',
          text: 'continue_with',
          locale: 'vi',
          width,
        })
      } catch {
        onErrorRef.current('Không thể khởi tạo đăng nhập Google. Vui lòng dùng Email/SĐT.')
      }
    }

    if (window.google?.accounts?.id) {
      initButton()
      return () => {
        cancelled = true
      }
    }

    const existing = document.querySelector<HTMLScriptElement>(
      'script[src="https://accounts.google.com/gsi/client"]',
    )
    if (existing) {
      existing.addEventListener('load', initButton)
      return () => {
        cancelled = true
        existing.removeEventListener('load', initButton)
      }
    }

    const script = document.createElement('script')
    script.src = 'https://accounts.google.com/gsi/client'
    script.async = true
    script.defer = true
    script.addEventListener('load', initButton)
    script.addEventListener('error', () => {
      if (!cancelled) {
        onErrorRef.current('Không tải được Google Identity Services. Kiểm tra kết nối mạng.')
      }
    })
    document.head.appendChild(script)

    return () => {
      cancelled = true
      script.removeEventListener('load', initButton)
    }
  }, [])

  if (!IS_GOOGLE_CONFIGURED) {
    return (
      <div className="rounded-tile border border-dashed border-low bg-surface/60 px-3.5 py-2.5 text-center text-[12px] text-muted">
        Đăng nhập Google chưa được cấu hình (<code className="font-mono">NEXT_PUBLIC_GOOGLE_CLIENT_ID</code>). Vui lòng đăng nhập bằng Email/SĐT và mật khẩu.
      </div>
    )
  }

  return (
    <div className={disabled ? 'pointer-events-none flex justify-center opacity-50' : 'flex justify-center'}>
      <div ref={containerRef} className="flex min-h-[44px] w-full items-center justify-center" />
    </div>
  )
}

export default function LoginScreen() {
  const [nextPath, setNextPath] = useState<string | null>(null)
  const [tab, setTab] = useState('Công dân')
  const [identifier, setIdentifier] = useState('')
  const [pw, setPw] = useState('')
  const [errs, setErrs] = useState<Record<string, string>>({})
  const [banner, setBanner] = useState<string | null>(null)
  const [busy, setBusy] = useState<'' | 'login' | 'google'>('')

  useEffect(() => {
    if (typeof window === 'undefined') return
    const sp = new URLSearchParams(window.location.search)
    const nxt = sp.get('next')
    if (nxt) {
      const pol = getRoutePolicy(nxt)
      queueMicrotask(() => {
        setNextPath(nxt)
        if (pol === 'DISPATCHER' || pol === 'TECHNICIAN' || pol === 'ADMIN') {
          setTab('Cán bộ')
        } else if (pol === 'CITIZEN') {
          setTab('Công dân')
        }
      })
    }
  }, [])

  const resetTab = (t: string) => {
    setTab(t)
    setErrs({})
    setBanner(null)
  }

  const handleSubmit = async () => {
    const trimmed = identifier.trim()
    const e: Record<string, string> = {}
    if (!trimmed) {
      e.identifier =
        tab === 'Công dân'
          ? 'Nhập email hoặc số điện thoại đã đăng ký'
          : 'Nhập email công vụ hoặc tên đăng nhập'
    } else if (tab === 'Công dân' && !emailOk(trimmed) && !phoneOk(trimmed) && !DEV_MENU_ENABLED) {
      e.identifier = 'Email hoặc số điện thoại không hợp lệ'
    }
    if (!pw) e.pw = 'Nhập mật khẩu'
    setErrs(e)
    setBanner(null)
    if (Object.keys(e).length) return

    setBusy('login')
    try {
      const auth = await apiLogin(trimmed, pw)
      redirectAfterLogin(auth.user.role, nextPath)
    } catch (err) {
      setBanner(
        err instanceof Error
          ? err.message
          : 'Tên đăng nhập hoặc mật khẩu không đúng.',
      )
      setBusy('')
    }
  }

  const handleGoogleCredential = async (credential: string) => {
    setBanner(null)
    setBusy('google')
    try {
      const auth = await apiGoogleLogin(credential)
      redirectAfterLogin(auth.user.role, nextPath)
    } catch (err) {
      setBanner(
        err instanceof Error
          ? err.message
          : 'Đăng nhập Google thất bại. Vui lòng thử lại.',
      )
      setBusy('')
    }
  }

  const quickFillDev = (role: 'CITIZEN' | 'DISPATCHER' | 'TECHNICIAN' | 'ADMIN') => {
    setTab(role === 'CITIZEN' ? 'Công dân' : 'Cán bộ')
    setIdentifier(ROLE_DEMO_EMAILS[role])
    setPw('Password123@')
    setErrs({})
    setBanner(null)
  }

  const loading = busy !== ''
  const requiredPolicy = nextPath ? getRoutePolicy(nextPath) : 'PUBLIC'

  return (
    <AuthShell headline={<>Mỗi phản ánh,<br />một thành phố tốt hơn.</>}>
      <Title title="Đăng nhập" sub="Chọn không gian làm việc của bạn" />
      {nextPath && (
        <div className="mb-4 rounded-tile bg-surface p-3 text-[12px] text-ink">
          Vui lòng đăng nhập{' '}
          {requiredPolicy !== 'PUBLIC' && requiredPolicy !== 'ANY_AUTH' ? (
            <strong>
              vai trò{' '}
              {requiredPolicy === 'CITIZEN'
                ? 'Công dân'
                : requiredPolicy === 'DISPATCHER'
                  ? 'Điều phối viên IOC'
                  : requiredPolicy === 'TECHNICIAN'
                    ? 'Kỹ thuật viên'
                    : 'Quản trị'}
            </strong>
          ) : (
            'tài khoản của bạn'
          )}{' '}
          để tiếp tục vào <code className="font-mono font-semibold">{nextPath}</code>.
        </div>
      )}
      <div className="mb-5">
        <PillTab tone="ink" items={['Công dân', 'Cán bộ']} value={tab} onChange={resetTab} />
      </div>
      <Alert text={banner} />

      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          void handleSubmit()
        }}
      >
        {tab === 'Công dân' && (
          <>
            <GoogleSignInButton
              disabled={loading}
              onCredential={(cred) => {
                void handleGoogleCredential(cred)
              }}
              onError={(msg) => setBanner(msg)}
            />
            <div className="flex items-center gap-3 text-[12px] text-muted">
              <span className="h-px flex-1 bg-surface" />
              hoặc đăng nhập bằng mật khẩu
              <span className="h-px flex-1 bg-surface" />
            </div>
          </>
        )}

        {DEV_MENU_ENABLED && (
          <div className="rounded-tile bg-surface p-2.5">
            <p className="mb-1.5 text-[11px] font-semibold text-muted">Điền nhanh (Dev Mode):</p>
            <div className="flex flex-wrap gap-1.5">
              {tab === 'Công dân' ? (
                <button
                  type="button"
                  onClick={() => quickFillDev('CITIZEN')}
                  className="rounded-full bg-card px-2.5 py-1 text-[11px] font-semibold text-ink shadow-card transition hover:bg-ink hover:text-white"
                >
                  Công dân
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => quickFillDev('DISPATCHER')}
                    className="rounded-full bg-card px-2.5 py-1 text-[11px] font-semibold text-ink shadow-card transition hover:bg-ink hover:text-white"
                  >
                    Điều phối IOC
                  </button>
                  <button
                    type="button"
                    onClick={() => quickFillDev('TECHNICIAN')}
                    className="rounded-full bg-card px-2.5 py-1 text-[11px] font-semibold text-ink shadow-card transition hover:bg-ink hover:text-white"
                  >
                    Kỹ thuật viên
                  </button>
                  <button
                    type="button"
                    onClick={() => quickFillDev('ADMIN')}
                    className="rounded-full bg-card px-2.5 py-1 text-[11px] font-semibold text-ink shadow-card transition hover:bg-ink hover:text-white"
                  >
                    Quản trị Admin
                  </button>
                </>
              )}
            </div>
          </div>
        )}

        <InputField
          label={tab === 'Công dân' ? 'Email hoặc số điện thoại' : 'Email công vụ / Tên đăng nhập'}
          placeholder={tab === 'Công dân' ? 'ten@email.com hoặc 09xx xxx xxx' : 'vd: dispatcher@danang.gov.vn'}
          value={identifier}
          disabled={loading}
          error={errs.identifier}
          onChange={setIdentifier}
        />
        <InputField
          kind="password"
          label="Mật khẩu"
          placeholder="Nhập mật khẩu"
          value={pw}
          disabled={loading}
          error={errs.pw}
          onChange={setPw}
        />
        <div className="text-right">
          <a href="/auth/forgot-password" className="text-[12px] font-semibold underline">
            Quên mật khẩu?
          </a>
        </div>
        <Primary type="submit" loading={busy === 'login'} disabled={loading && busy !== 'login'}>
          Đăng nhập
        </Primary>
      </form>

      <p className="mt-5 text-center text-[14px] text-muted">
        Chưa có tài khoản?{' '}
        <a href="/auth/register" className="font-semibold text-ink underline">
          Đăng ký
        </a>
      </p>
    </AuthShell>
  )
}
