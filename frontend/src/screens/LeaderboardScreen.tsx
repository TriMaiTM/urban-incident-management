'use client'

import { useCallback, useEffect, useState } from 'react'
import {
  Award,
  Check,
  Copy,
  Gift,
  LogIn,
  Medal,
  Printer,
  ShieldCheck,
  Sparkles,
  Ticket,
  Trophy,
} from 'lucide-react'
import { Avatar, Button, EmptyState, IconChip, PillTab, Skeleton, cn, ic } from '../components/primitives'
import { ModalDialog } from '../components/nav'
import CitizenShell, { type CitizenToast } from './CitizenShell'
import {
  AUTH_CHANGE_EVENT,
  apiGetLeaderboard,
  apiGetMyRewards,
  apiGetRewardCatalog,
  apiRedeemReward,
  getAuthToken,
  type ApiLeaderboardEntryOut,
  type ApiLeaderboardOut,
  type ApiMyRewardsSummaryOut,
  type ApiRewardCatalogItemOut,
  type ApiRewardRedemptionOut,
} from '../lib/backend-api'

const TABS = ['Bảng vinh danh', 'Đổi phần thưởng']
const PERIODS: { id: 'month' | 'quarter' | 'all'; label: string }[] = [
  { id: 'month', label: 'Tháng này' },
  { id: 'quarter', label: 'Quý này' },
  { id: 'all', label: 'Tất cả' },
]
const DISTRICTS = ['Tất cả', 'Hải Châu', 'Thanh Khê', 'Sơn Trà', 'Ngũ Hành Sơn', 'Liên Chiểu', 'Cẩm Lệ', 'Hòa Vang']

const categoryLabel: Record<string, string> = {
  VOUCHER: 'Voucher điện tử',
  GIFT: 'Quà hiện vật',
  CERTIFICATE: 'Chứng nhận điện tử',
}

function formatDateVi(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()}`
}

function PodiumCard({ entry, place }: { entry: ApiLeaderboardEntryOut; place: 1 | 2 | 3 }) {
  const isFirst = place === 1
  return (
    <article
      className={cn(
        'animate-rise relative flex flex-col justify-between rounded-card p-5 transition hover:-translate-y-0.5',
        isFirst
          ? 'text-white shadow-card md:-mt-3'
          : 'bg-card text-ink shadow-card',
      )}
      style={
        isFirst
          ? {
              background:
                'radial-gradient(120% 150% at 100% 100%, rgba(229,37,27,0.55) 0%, rgba(229,37,27,0) 60%), #111111',
            }
          : undefined
      }
    >
      <div className="flex items-center justify-between gap-2">
        <span
          className={cn(
            'inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-[12px] font-bold',
            isFirst ? 'bg-white text-ink' : 'bg-surface text-ink',
          )}
        >
          {isFirst ? <Trophy size={13} {...ic} /> : <Medal size={13} {...ic} />}
          Hạng {place}
        </span>
        <span
          className={cn(
            'inline-flex h-6 items-center rounded-full px-2.5 text-[11px] font-semibold',
            isFirst ? 'bg-white/15 text-white' : 'bg-done/10 text-done',
          )}
        >
          {entry.accuracy_rate}% chính xác
        </span>
      </div>

      <div className="mt-5 flex items-center gap-3">
        <Avatar name={entry.display_name} size={48} color={place - 1} />
        <div className="min-w-0">
          <p className="truncate text-[16px] font-bold">{entry.display_name}</p>
          <p className={cn('truncate text-[12px]', isFirst ? 'text-white/70' : 'text-muted')}>
            {entry.tier_name}
            {entry.top_district ? ` · ${entry.top_district}` : ''}
          </p>
        </div>
      </div>

      <div className="mt-5 flex items-end justify-between border-t pt-3 border-current/10">
        <div>
          <p className={cn('text-[11px]', isFirst ? 'text-white/60' : 'text-muted')}>Điểm vinh danh</p>
          <p className="text-[28px] leading-none font-bold tabular-nums">{entry.lifetime_points}</p>
        </div>
        <p className={cn('text-[12px] font-semibold tabular-nums', isFirst ? 'text-white/80' : 'text-muted')}>
          {entry.verified_reports} phiếu hợp lệ
        </p>
      </div>
    </article>
  )
}

export default function LeaderboardScreen() {
  const [tab, setTab] = useState(TABS[0])
  const [period, setPeriod] = useState<'month' | 'quarter' | 'all'>('all')
  const [district, setDistrict] = useState('Tất cả')
  const [board, setBoard] = useState<ApiLeaderboardOut | null>(null)
  const [catalog, setCatalog] = useState<ApiRewardCatalogItemOut[]>([])
  const [myRewards, setMyRewards] = useState<ApiMyRewardsSummaryOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [confirmItem, setConfirmItem] = useState<ApiRewardCatalogItemOut | null>(null)
  const [redeeming, setRedeeming] = useState(false)
  const [copiedCode, setCopiedCode] = useState<string | null>(null)
  const [printCert, setPrintCert] = useState<ApiRewardRedemptionOut | null>(null)
  const [toast, setToast] = useState<CitizenToast>(null)
  const [isLoggedIn, setIsLoggedIn] = useState(false)

  const say = useCallback((kind: 'success' | 'error' | 'info', msg: string) => {
    setToast({ kind, text: msg })
    setTimeout(() => setToast(null), 2800)
  }, [])

  const loadAll = useCallback(async () => {
    setLoading(true)
    const logged = !!getAuthToken()
    setIsLoggedIn(logged)
    try {
      const [lb, cat, mine] = await Promise.all([
        apiGetLeaderboard({ period, district, limit: 20 }),
        apiGetRewardCatalog(),
        logged ? apiGetMyRewards().catch(() => null) : Promise.resolve(null),
      ])
      setBoard(lb)
      setCatalog(cat)
      setMyRewards(mine)
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể tải dữ liệu vinh danh.')
    } finally {
      setLoading(false)
    }
  }, [period, district, say])

  useEffect(() => {
    queueMicrotask(() => {
      void loadAll()
    })
    const onAuth = () => {
      void loadAll()
    }
    window.addEventListener(AUTH_CHANGE_EVENT, onAuth)
    return () => window.removeEventListener(AUTH_CHANGE_EVENT, onAuth)
  }, [loadAll])

  const handleRedeem = async () => {
    if (!confirmItem) return
    setRedeeming(true)
    try {
      const created = await apiRedeemReward(confirmItem.code)
      setConfirmItem(null)
      say('success', `Đổi thành công! Mã phần thưởng: ${created.voucher_code}`)
      await loadAll()
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể đổi phần thưởng lúc này.')
    } finally {
      setRedeeming(false)
    }
  }

  const copyVoucher = (code: string) => {
    navigator.clipboard?.writeText(code).catch(() => {})
    setCopiedCode(code)
    setTimeout(() => setCopiedCode(null), 1800)
  }

  const items = board?.items ?? []
  const top3 = items.slice(0, 3)

  const progressPct = myRewards?.tier.next_tier_points
    ? Math.min(
        100,
        Math.round(
          ((myRewards.lifetime_points - myRewards.tier.min_points) /
            Math.max(1, myRewards.tier.next_tier_points - myRewards.tier.min_points)) *
            100,
        ),
      )
    : 100

  return (
    <CitizenShell
      title="Vinh danh Công dân số"
      sub="Ghi nhận phản ánh trung thực và đổi phần thưởng đóng góp hạ tầng Đà Nẵng"
      toast={toast}
    >
      {confirmItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4 print:hidden">
          <div className="w-full max-w-[440px]">
            <ModalDialog
              variant="modal"
              title="Xác nhận đổi phần thưởng"
              confirm={redeeming ? 'Đang xử lý…' : `Đổi ${confirmItem.points_cost} điểm`}
              cancelLabel="Hủy"
              onCancel={() => !redeeming && setConfirmItem(null)}
              onConfirm={handleRedeem}
            >
              <div className="space-y-2 text-[14px]">
                <p className="font-semibold text-ink">{confirmItem.name}</p>
                <p className="text-muted">{confirmItem.description}</p>
                <p className="rounded-tile bg-surface p-3 text-[12px] text-muted">
                  Điểm khả dụng sẽ giảm <strong className="text-ink">{confirmItem.points_cost} điểm</strong>. Điểm Vinh danh và thứ hạng của bạn trên bảng xếp hạng không bị thay đổi.
                </p>
              </div>
            </ModalDialog>
          </div>
        </div>
      )}

      {printCert && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/50 p-4">
          <div className="w-full max-w-[680px] rounded-card bg-white p-8 text-center shadow-card">
            <p className="text-[12px] font-bold tracking-[0.16em] text-muted uppercase">
              UBND Thành phố Đà Nẵng · Nền tảng Quản lý Sự cố Đô thị Thông minh
            </p>
            <h2 className="mt-4 text-[28px] font-bold text-ink">GIẤY CHỨNG NHẬN CÔNG DÂN SỐ TIÊU BIỂU</h2>
            <p className="mt-3 text-[14px] text-muted">Trân trọng tuyên dương và ghi nhận đóng góp của công dân</p>
            <p className="mt-3 text-[32px] font-bold text-urgent">{myRewards?.full_name || 'Công dân Đà Nẵng'}</p>
            <p className="mx-auto mt-3 max-w-[500px] text-[14px] text-ink">
              Đã tích cực tham gia phản ánh sự cố hạ tầng đô thị trung thực, góp phần xây dựng thành phố Đà Nẵng an toàn, văn minh và thông minh.
            </p>
            <div className="mt-6 flex items-center justify-center gap-6 text-[12px] text-muted">
              <span>Mã xác thực: <strong className="text-ink tabular-nums">{printCert.voucher_code}</strong></span>
              <span>Ngày cấp: <strong className="text-ink">{formatDateVi(printCert.created_at)}</strong></span>
              <span>Điểm vinh danh: <strong className="text-ink">{myRewards?.lifetime_points ?? 0}</strong></span>
            </div>
            <div className="mt-8 flex justify-center gap-3 print:hidden">
              <Button variant="subtle" onClick={() => setPrintCert(null)}>Đóng</Button>
              <Button icon={Printer} onClick={() => window.print()}>In / Lưu PDF (A4)</Button>
            </div>
          </div>
        </div>
      )}

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 print:hidden">
        <PillTab tone="ink" items={TABS} value={tab} onChange={setTab} />
        {tab === TABS[0] && (
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1 rounded-full bg-card p-1 shadow-card">
              {PERIODS.map((p) => (
                <button
                  key={p.id}
                  onClick={() => setPeriod(p.id)}
                  className={cn(
                    'h-8 rounded-full px-3 text-[12px] font-semibold transition',
                    period === p.id ? 'bg-ink text-white' : 'text-muted hover:bg-surface hover:text-ink',
                  )}
                >
                  {p.label}
                </button>
              ))}
            </div>
            <select
              value={district}
              onChange={(e) => setDistrict(e.target.value)}
              className="h-10 rounded-full bg-card px-4 text-[13px] font-semibold text-ink shadow-card outline-none"
            >
              {DISTRICTS.map((d) => (
                <option key={d} value={d}>
                  {d === 'Tất cả' ? 'Toàn TP. Đà Nẵng' : `Quận ${d}`}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {tab === TABS[0] ? (
        <div className="space-y-4 print:hidden">
          {board?.current_user_entry && (
            <section className="animate-rise flex flex-wrap items-center justify-between gap-4 rounded-card bg-card p-4 shadow-card md:px-6">
              <div className="flex items-center gap-3">
                <IconChip icon={Award} tone="ink" size={48} />
                <div>
                  <p className="text-[12px] text-muted">Thứ hạng hiện tại của bạn</p>
                  <p className="text-[16px] font-bold">
                    Hạng #{board.current_user_entry.rank} · {board.current_user_entry.tier_name}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-6 text-right">
                <div>
                  <p className="text-[12px] text-muted">Điểm vinh danh</p>
                  <p className="text-[20px] font-bold tabular-nums">{board.current_user_entry.lifetime_points}</p>
                </div>
                <div>
                  <p className="text-[12px] text-muted">Phiếu hợp lệ</p>
                  <p className="text-[20px] font-bold tabular-nums text-done">{board.current_user_entry.verified_reports}</p>
                </div>
                <Button size="sm" icon={Gift} onClick={() => setTab(TABS[1])}>
                  Đổi quà
                </Button>
              </div>
            </section>
          )}

          {loading ? (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-[190px] rounded-card" />
              ))}
            </div>
          ) : items.length === 0 ? (
            <section className="rounded-card bg-card p-10 shadow-card">
              <EmptyState icon={Trophy} text="Chưa có phản ánh xác thực trong khoảng thời gian này" />
            </section>
          ) : (
            <>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                {top3.map((entry, idx) => (
                  <PodiumCard key={entry.user_id} entry={entry} place={(idx + 1) as 1 | 2 | 3} />
                ))}
              </div>

              <section className="animate-rise overflow-hidden rounded-card bg-card shadow-card">
                <div className="flex items-center justify-between border-b border-surface px-6 py-4">
                  <div>
                    <h2 className="text-[16px] font-semibold">Danh sách tuyên dương</h2>
                    <p className="text-[12px] text-muted">
                      Chỉ tính các phản ánh đã được IOC xác thực thật, tự động loại trừ ảnh trùng & báo cáo ảo
                    </p>
                  </div>
                  <span className="inline-flex h-7 items-center rounded-full bg-surface px-3 text-[12px] font-semibold tabular-nums">
                    {board?.total_contributors ?? items.length} công dân
                  </span>
                </div>
                <div className="divide-y divide-surface">
                  {items.map((entry) => (
                    <div
                      key={entry.user_id}
                      className={cn(
                        'flex flex-wrap items-center justify-between gap-3 px-6 py-3.5 transition',
                        entry.is_current_user ? 'bg-surface/80' : 'hover:bg-surface/40',
                      )}
                    >
                      <div className="flex min-w-0 items-center gap-4">
                        <span
                          className={cn(
                            'flex size-8 shrink-0 items-center justify-center rounded-full text-[13px] font-bold tabular-nums',
                            entry.rank <= 3 ? 'bg-ink text-white' : 'bg-surface text-ink',
                          )}
                        >
                          {entry.rank}
                        </span>
                        <Avatar name={entry.display_name} size={40} color={entry.rank % 4} />
                        <div className="min-w-0">
                          <p className="truncate text-[14px] font-semibold">
                            {entry.display_name}
                            {entry.is_current_user && (
                              <span className="ml-2 inline-flex h-5 items-center rounded-full bg-ink px-2 text-[11px] font-semibold text-white">
                                Bạn
                              </span>
                            )}
                          </p>
                          <p className="truncate text-[12px] text-muted">
                            {entry.tier_name}
                            {entry.top_district ? ` · ${entry.top_district}` : ''}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-6 text-[13px] tabular-nums">
                        <div className="text-right">
                          <p className="font-semibold text-ink">{entry.verified_reports} phiếu</p>
                          <p className="text-[11px] text-done">{entry.accuracy_rate}% chính xác</p>
                        </div>
                        <div className="min-w-[76px] text-right">
                          <p className="text-[16px] font-bold text-ink">{entry.lifetime_points}</p>
                          <p className="text-[11px] text-muted">điểm</p>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            </>
          )}
        </div>
      ) : (
        <div className="space-y-4 print:hidden">
          {!isLoggedIn ? (
            <section className="flex flex-col items-center rounded-card bg-card p-10 text-center shadow-card">
              <IconChip icon={Gift} tone="ink" size={48} />
              <h2 className="mt-4 text-[18px] font-bold">Đăng nhập để xem điểm & đổi phần thưởng</h2>
              <p className="mt-1 mb-5 max-w-[420px] text-[13px] text-muted">
                Điểm thưởng được tích lũy tự động mỗi khi phản ánh của bạn được IOC xác thực thật và không bị giảm thứ hạng khi đổi quà.
              </p>
              <Button icon={LogIn} onClick={() => { window.location.href = '/auth/login?next=/leaderboard' }}>
                Đăng nhập tài khoản Công dân
              </Button>
            </section>
          ) : (
            <>
              <section
                className="animate-rise grid grid-cols-1 gap-6 rounded-card p-6 text-white shadow-card md:grid-cols-12"
                style={{
                  background:
                    'radial-gradient(110% 150% at 100% 100%, rgba(229,37,27,0.55) 0%, rgba(229,37,27,0) 60%), #111111',
                }}
              >
                <div className="md:col-span-7">
                  <span className="inline-flex h-7 items-center gap-1.5 rounded-full bg-white/15 px-3 text-[12px] font-semibold">
                    <Sparkles size={13} {...ic} />
                    {myRewards?.tier.name || 'Công dân Tích cực'}
                  </span>
                  <h2 className="mt-3 text-[24px] font-bold">{myRewards?.full_name}</h2>
                  <p className="mt-1 text-[13px] text-white/70">
                    {myRewards?.verified_reports ?? 0} phản ánh xác thực · Độ chính xác {myRewards?.accuracy_rate ?? 100}%
                    {myRewards?.rank ? ` · Hạng #${myRewards.rank} toàn thành phố` : ''}
                  </p>
                  <div className="mt-5">
                    <div className="flex justify-between text-[12px] text-white/75">
                      <span>Tiến độ danh hiệu</span>
                      <span>
                        {myRewards?.tier.next_tier_name
                          ? `Còn ${Math.max(0, (myRewards.tier.next_tier_points ?? 0) - (myRewards.lifetime_points ?? 0))} điểm lên ${myRewards.tier.next_tier_name}`
                          : 'Đã đạt danh hiệu cao nhất'}
                      </span>
                    </div>
                    <div className="mt-2 h-2 overflow-hidden rounded-full bg-white/20">
                      <div className="h-full rounded-full bg-white transition-all duration-700" style={{ width: `${progressPct}%` }} />
                    </div>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3 md:col-span-5">
                  <div className="rounded-tile bg-white/10 p-4">
                    <p className="text-[12px] text-white/70">Điểm khả dụng</p>
                    <p className="mt-2 text-[32px] leading-none font-bold tabular-nums">
                      {myRewards?.available_points ?? 0}
                    </p>
                    <p className="mt-1 text-[11px] text-white/60">Dùng để đổi quà</p>
                  </div>
                  <div className="rounded-tile bg-white/10 p-4">
                    <p className="text-[12px] text-white/70">Điểm vinh danh</p>
                    <p className="mt-2 text-[32px] leading-none font-bold tabular-nums">
                      {myRewards?.lifetime_points ?? 0}
                    </p>
                    <p className="mt-1 text-[11px] text-white/60">Không giảm khi đổi quà</p>
                  </div>
                </div>
              </section>

              <section className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-[16px] font-semibold">Danh mục phần thưởng quy đổi</h2>
                  <span className="text-[12px] text-muted">Mỗi phản ánh hợp lệ: +10 đến +35 điểm</span>
                </div>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                  {catalog.map((item) => {
                    const canAfford = (myRewards?.available_points ?? 0) >= item.points_cost
                    return (
                      <article
                        key={item.code}
                        className="animate-rise flex flex-col justify-between rounded-card bg-card p-5 shadow-card transition hover:-translate-y-0.5"
                      >
                        <div>
                          <div className="flex items-center justify-between gap-2">
                            <span className="inline-flex h-6 items-center rounded-full bg-surface px-2.5 text-[11px] font-semibold text-muted">
                              {categoryLabel[item.category] ?? item.category}
                            </span>
                            <span className="text-[15px] font-bold tabular-nums text-ink">
                              {item.points_cost} điểm
                            </span>
                          </div>
                          <h3 className="mt-3 text-[15px] font-semibold">{item.name}</h3>
                          <p className="mt-1.5 text-[12px] leading-relaxed text-muted">{item.description}</p>
                        </div>
                        <div className="mt-5">
                          <Button
                            size="sm"
                            variant={canAfford ? 'primary' : 'subtle'}
                            icon={Gift}
                            disabled={!canAfford}
                            onClick={() => setConfirmItem(item)}
                          >
                            {canAfford
                              ? 'Đổi phần thưởng'
                              : `Còn thiếu ${item.points_cost - (myRewards?.available_points ?? 0)} điểm`}
                          </Button>
                        </div>
                      </article>
                    )
                  })}
                </div>
              </section>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <section className="rounded-card bg-card p-5 shadow-card">
                  <h2 className="mb-3 flex items-center gap-2 text-[15px] font-semibold">
                    <Ticket size={16} {...ic} />
                    Kho voucher & phần thưởng đã đổi ({myRewards?.redemptions.length ?? 0})
                  </h2>
                  {!myRewards?.redemptions.length ? (
                    <p className="py-6 text-center text-[13px] text-muted">Bạn chưa đổi phần thưởng nào.</p>
                  ) : (
                    <div className="space-y-2.5">
                      {myRewards.redemptions.map((r) => (
                        <div
                          key={r.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-tile bg-surface p-3"
                        >
                          <div className="min-w-0">
                            <p className="truncate text-[13px] font-semibold">{r.reward_name}</p>
                            <p className="text-[12px] text-muted">
                              Mã: <strong className="text-ink tabular-nums">{r.voucher_code}</strong> · {formatDateVi(r.created_at)}
                            </p>
                          </div>
                          <div className="flex items-center gap-1.5">
                            {catalog.find((c) => c.code === r.reward_code)?.is_printable_certificate && (
                              <Button size="sm" variant="subtle" icon={Printer} onClick={() => setPrintCert(r)}>
                                In A4
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="subtle"
                              icon={copiedCode === r.voucher_code ? Check : Copy}
                              onClick={() => copyVoucher(r.voucher_code)}
                            >
                              {copiedCode === r.voucher_code ? 'Đã chép' : 'Sao chép'}
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                <section className="rounded-card bg-card p-5 shadow-card">
                  <h2 className="mb-3 flex items-center gap-2 text-[15px] font-semibold">
                    <ShieldCheck size={16} {...ic} />
                    Lịch sử cộng / trừ điểm theo phản ánh
                  </h2>
                  {!myRewards?.ledger.length ? (
                    <p className="py-6 text-center text-[13px] text-muted">Chưa có lịch sử điểm thưởng.</p>
                  ) : (
                    <div className="max-h-[280px] space-y-2 overflow-y-auto pr-1">
                      {myRewards.ledger.map((row) => (
                        <div key={row.ticket_code} className="flex items-start justify-between gap-3 rounded-tile bg-surface p-3">
                          <div className="min-w-0">
                            <p className="truncate text-[13px] font-semibold">
                              {row.ticket_code} · {row.title}
                            </p>
                            <p className="mt-0.5 text-[11px] text-muted">{row.reasons.join(' · ')}</p>
                          </div>
                          <span
                            className={cn(
                              'shrink-0 text-[13px] font-bold tabular-nums',
                              row.points > 0 ? 'text-done' : row.points < 0 ? 'text-urgent' : 'text-muted',
                            )}
                          >
                            {row.points > 0 ? `+${row.points}` : row.points} đ
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              </div>
            </>
          )}
        </div>
      )}
    </CitizenShell>
  )
}
