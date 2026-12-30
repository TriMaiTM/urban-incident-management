'use client'

import { ArrowLeft, Headphones, ShieldCheck } from 'lucide-react'
import { IconChip, ic } from '../components/primitives'
import { AuthShell, Title } from './AuthShell'

export default function ForgotPasswordScreen() {
  return (
    <AuthShell headline={<>Hỗ trợ khôi phục<br />quyền truy cập an toàn.</>}>
      <div className="mb-4">
        <IconChip icon={ShieldCheck} tone="ink" size={48} />
      </div>
      <Title
        title="Quên mật khẩu"
        sub="Vì lý do bảo mật, hệ thống hiện chưa hỗ trợ gửi mã OTP tự động qua SMS/Email."
      />
      <div className="space-y-3 rounded-card bg-surface p-4 text-[14px] text-ink">
        <div className="flex items-start gap-3">
          <IconChip icon={Headphones} tone="neutral" size={32} />
          <div>
            <p className="font-semibold">Đối với Công dân</p>
            <p className="mt-0.5 text-[13px] text-muted">
              Vui lòng liên hệ <strong className="text-ink">Tổng đài 1022 Đà Nẵng</strong> (0236 1022) hoặc{' '}
              đăng nhập lại bằng tài khoản Google đã liên kết.
            </p>
          </div>
        </div>
        <div className="h-px bg-page" />
        <div className="flex items-start gap-3">
          <IconChip icon={ShieldCheck} tone="neutral" size={32} />
          <div>
            <p className="font-semibold">Đối với Cán bộ / Kỹ thuật viên</p>
            <p className="mt-0.5 text-[13px] text-muted">
              Liên hệ <strong className="text-ink">Quản trị viên Trung tâm IOC Đà Nẵng</strong> để được xác minh và cấp lại mật khẩu tài khoản công vụ.
            </p>
          </div>
        </div>
      </div>

      <div className="mt-6 text-center">
        <a
          href="/auth/login"
          className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-full bg-ink px-6 text-[14px] font-semibold text-white transition hover:bg-ink/85"
        >
          <ArrowLeft size={16} {...ic} />
          Quay lại đăng nhập
        </a>
      </div>
    </AuthShell>
  )
}
