'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Award,
  Building2,
  CalendarClock,
  Check,
  CheckCircle2,
  Copy,
  Gift,
  History,
  LogIn,
  Medal,
  Package,
  Printer,
  QrCode,
  Sparkles,
  Ticket,
  Trophy,
  Wallet,
  X,
} from 'lucide-react'
import { Avatar, Button, EmptyState, IconChip, PillTab, Skeleton, cn, ic } from '../components/primitives'
import { ModalDialog } from '../components/nav'
import { VoucherQRCode } from '../components/VoucherQRCode'
import CitizenShell, { type CitizenToast } from './CitizenShell'
import {
  AUTH_CHANGE_EVENT,
  apiGetLeaderboard,
  apiGetMyRewards,
  apiGetRewardCatalog,
  apiGetRewardTiers,
  apiRedeemReward,
  apiUseMyVoucher,
  getAuthToken,
  resolveRewardImageUrl,
  type ApiLeaderboardEntryOut,
  type ApiLeaderboardOut,
  type ApiMyRewardsSummaryOut,
  type ApiRewardCatalogItemOut,
  type ApiRewardRedemptionOut,
  type ApiTierConfigOut,
} from '../lib/backend-api'

const TAB_BOARD = 'Bảng vinh danh'
const TAB_STORE = 'Đổi phần thưởng'
const TAB_WALLET = 'Ví quà của tôi'

const PERIODS: { id: 'month' | 'quarter' | 'all'; label: string }[] = [
  { id: 'month', label: 'Tháng này' },
  { id: 'quarter', label: 'Quý này' },
  { id: 'all', label: 'Tất cả' },
]

const DISTRICTS = [
  'Tất cả',
  'Hải Châu',
  'Thanh Khê',
  'Sơn Trà',
  'Ngũ Hành Sơn',
  'Liên Chiểu',
  'Cẩm Lệ',
  'Hòa Vang',
]

const CAT_FILTERS = [
  { id: 'ALL', label: 'Tất cả' },
  { id: 'VOUCHER', label: 'Voucher điện tử' },
  { id: 'GIFT', label: 'Quà hiện vật' },
  { id: 'CERTIFICATE', label: 'Chứng nhận' },
]

const categoryLabel: Record<string, string> = {
  VOUCHER: 'Voucher điện tử',
  GIFT: 'Quà hiện vật',
  CERTIFICATE: 'Chứng nhận điện tử',
}

const categoryGradient: Record<string, string> = {
  VOUCHER: 'from-neutral-900 via-neutral-800 to-red-700',
  GIFT: 'from-amber-600 via-orange-500 to-red-500',
  CERTIFICATE: 'from-slate-900 via-slate-800 to-emerald-700',
}

function formatDateVi(iso: string | null | undefined): string {
  if (!iso) return 'Không giới hạn'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()}`
}

function formatDateTimeVi(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')} · ${formatDateVi(iso)}`
}

function RewardCover({
  imageUrl,
  category,
  alt,
  className,
}: {
  imageUrl: string | null | undefined
  category: string
  alt: string
  className?: string
}) {
  const resolved = resolveRewardImageUrl(imageUrl)
  if (resolved) {
    return (
      <div className={cn('relative overflow-hidden bg-surface', className)}>
        <img src={resolved} alt={alt} className="size-full object-cover" />
      </div>
    )
  }
  return (
    <div
      className={cn(
        'relative flex items-center justify-center overflow-hidden bg-gradient-to-br text-white',
        categoryGradient[category] ?? categoryGradient.VOUCHER,
        className,
      )}
    >
      <div className="pointer-events-none absolute -top-6 -right-6 size-24 rounded-full bg-white/10" />
      <div className="pointer-events-none absolute -bottom-8 -left-6 size-28 rounded-full bg-white/10" />
      <div className="relative flex flex-col items-center gap-1">
        {category === 'GIFT' ? (
          <Gift size={28} {...ic} />
        ) : category === 'CERTIFICATE' ? (
          <Award size={28} {...ic} />
        ) : (
          <Ticket size={28} {...ic} />
        )}
        <span className="text-[10px] font-semibold tracking-wider text-white/80 uppercase">
          {categoryLabel[category] ?? 'Phần thưởng'}
        </span>
      </div>
    </div>
  )
}

function PodiumCard({
  entry,
  place,
  compactMobile = false,
}: {
  entry: ApiLeaderboardEntryOut
  place: 1 | 2 | 3
  compactMobile?: boolean
}) {
  const isFirst = place === 1
  return (
    <article
      className={cn(
        'animate-rise relative flex flex-col justify-between rounded-card shadow-card transition hover:-translate-y-0.5',
        isFirst
          ? 'text-white md:min-h-[228px] md:p-6'
          : 'bg-card text-ink md:min-h-[200px] md:p-5',
        compactMobile ? 'p-3.5' : 'p-4 md:p-5',
      )}
      style={
        isFirst
          ? {
              background:
                'radial-gradient(120% 150% at 100% 100%, rgba(229,37,27,0.6) 0%, rgba(229,37,27,0) 62%), #111111',
            }
          : undefined
      }
    >
      <div className="flex items-center justify-between gap-1.5">
        <span
          className={cn(
            'inline-flex h-6 items-center gap-1 rounded-full px-2.5 text-[11px] font-bold md:h-7 md:px-3 md:text-[12px]',
            isFirst ? 'bg-white text-ink' : 'bg-surface text-ink',
          )}
        >
          {isFirst ? <Trophy size={12} {...ic} /> : <Medal size={12} {...ic} />}
          #{place}
        </span>
        <span
          className={cn(
            'inline-flex h-5 items-center rounded-full px-2 text-[10px] font-semibold tabular-nums md:h-6 md:px-2.5 md:text-[11px]',
            isFirst ? 'bg-white/15 text-white' : 'bg-done/10 text-done',
          )}
        >
          {entry.accuracy_rate}%
        </span>
      </div>

      <div className={cn('flex items-center gap-2.5 md:gap-3', compactMobile ? 'mt-3' : 'mt-4 md:mt-5')}>
        <Avatar name={entry.display_name} size={compactMobile ? 32 : 48} color={place - 1} />
        <div className="min-w-0">
          <p className={cn('truncate font-bold', compactMobile ? 'text-[13px]' : 'text-[15px] md:text-[16px]')}>
            {entry.display_name}
          </p>
          <p className={cn('truncate text-[11px] md:text-[12px]', isFirst ? 'text-white/70' : 'text-muted')}>
            {entry.tier_name}
            {!compactMobile && entry.top_district ? ` · ${entry.top_district}` : ''}
          </p>
        </div>
      </div>

      <div
        className={cn(
          'flex items-end justify-between border-t pt-2.5 md:pt-3',
          compactMobile ? 'mt-3' : 'mt-4 md:mt-5',
          isFirst ? 'border-white/15' : 'border-surface',
        )}
      >
        <div>
          <p className={cn('text-[10px] md:text-[11px]', isFirst ? 'text-white/60' : 'text-muted')}>
            Điểm vinh danh
          </p>
          <p className={cn('leading-none font-bold tabular-nums', compactMobile ? 'text-[20px]' : 'text-[26px] md:text-[30px]')}>
            {entry.lifetime_points}
          </p>
        </div>
        <p className={cn('text-[11px] font-semibold tabular-nums md:text-[12px]', isFirst ? 'text-white/80' : 'text-muted')}>
          {entry.verified_reports} phiếu
        </p>
      </div>
    </article>
  )
}

function VoucherStatusBadge({ status }: { status: string }) {
  if (status === 'USED') {
    return (
      <span className="inline-flex h-6 items-center gap-1 rounded-full bg-surface px-2.5 text-[11px] font-semibold text-muted">
        <CheckCircle2 size={12} {...ic} />
        Đã sử dụng
      </span>
    )
  }
  if (status === 'EXPIRED') {
    return (
      <span className="inline-flex h-6 items-center rounded-full bg-urgent/10 px-2.5 text-[11px] font-semibold text-urgent">
        Hết hạn
      </span>
    )
  }
  return (
    <span className="inline-flex h-6 items-center gap-1 rounded-full bg-done/10 px-2.5 text-[11px] font-semibold text-done">
      <Sparkles size={11} {...ic} />
      Sẵn sàng dùng
    </span>
  )
}

export default function LeaderboardScreen() {
  const [tab, setTab] = useState<string>(TAB_BOARD)
  const [walletSubTab, setWalletSubTab] = useState<'active' | 'used' | 'ledger'>('active')
  const [storeCategory, setStoreCategory] = useState<string>('ALL')
  const [period, setPeriod] = useState<'month' | 'quarter' | 'all'>('all')
  const [district, setDistrict] = useState('Tất cả')
  const [board, setBoard] = useState<ApiLeaderboardOut | null>(null)
  const [catalog, setCatalog] = useState<ApiRewardCatalogItemOut[]>([])
  const [tiers, setTiers] = useState<ApiTierConfigOut[]>([])
  const [myRewards, setMyRewards] = useState<ApiMyRewardsSummaryOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [confirmItem, setConfirmItem] = useState<ApiRewardCatalogItemOut | null>(null)
  const [redeeming, setRedeeming] = useState(false)
  const [activePass, setActivePass] = useState<ApiRewardRedemptionOut | null>(null)
  const [usingVoucher, setUsingVoucher] = useState(false)
  const [confirmSelfUse, setConfirmSelfUse] = useState(false)
  const [copiedCode, setCopiedCode] = useState<string | null>(null)
  const [printCert, setPrintCert] = useState<ApiRewardRedemptionOut | null>(null)
  const [toast, setToast] = useState<CitizenToast>(null)
  const [isLoggedIn, setIsLoggedIn] = useState(false)

  const say = useCallback((kind: 'success' | 'error' | 'info', msg: string) => {
    setToast({ kind, text: msg })
    setTimeout(() => setToast(null), 3000)
  }, [])

  const loadAll = useCallback(async () => {
    setLoading(true)
    const logged = !!getAuthToken()
    setIsLoggedIn(logged)
    try {
      const [lb, cat, tierRows, mine] = await Promise.all([
        apiGetLeaderboard({ period, district, limit: 20 }),
        apiGetRewardCatalog(),
        apiGetRewardTiers(),
        logged ? apiGetMyRewards().catch(() => null) : Promise.resolve(null),
      ])
      setBoard(lb)
      setCatalog(cat)
      setTiers(tierRows)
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
      say('success', `Đổi thành công! Đã lưu mã ${created.voucher_code} vào Ví quà.`)
      await loadAll()
      setTab(TAB_WALLET)
      setWalletSubTab('active')
      setActivePass(created)
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể đổi phần thưởng lúc này.')
    } finally {
      setRedeeming(false)
    }
  }

  const handleSelfUse = async () => {
    if (!activePass) return
    setUsingVoucher(true)
    try {
      const updated = await apiUseMyVoucher(activePass.id)
      setActivePass(updated)
      setConfirmSelfUse(false)
      say('success', 'Đã xác nhận sử dụng mã phần thưởng!')
      await loadAll()
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể cập nhật trạng thái mã.')
    } finally {
      setUsingVoucher(false)
    }
  }

  const copyVoucher = (code: string) => {
    navigator.clipboard?.writeText(code).catch(() => {})
    setCopiedCode(code)
    setTimeout(() => setCopiedCode(null), 1800)
  }

  const items = board?.items ?? []
  const top1 = items[0]
  const top2 = items[1]
  const top3 = items[2]

  const filteredCatalog = useMemo(
    () =>
      storeCategory === 'ALL'
        ? catalog
        : catalog.filter((c) => c.category === storeCategory),
    [catalog, storeCategory],
  )

  const redemptions = myRewards?.redemptions ?? []
  const activeVouchers = redemptions.filter((r) => r.status === 'ISSUED')
  const usedOrExpiredVouchers = redemptions.filter((r) => r.status !== 'ISSUED')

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

  const mainTabs = [
    TAB_BOARD,
    TAB_STORE,
    activeVouchers.length > 0 ? `${TAB_WALLET} (${activeVouchers.length})` : TAB_WALLET,
  ]
  const currentTabLabel =
    tab === TAB_WALLET && activeVouchers.length > 0
      ? `${TAB_WALLET} (${activeVouchers.length})`
      : tab

  const handleMainTabChange = (val: string) => {
    if (val.startsWith(TAB_WALLET)) setTab(TAB_WALLET)
    else setTab(val)
  }

  const catalogByCode = useMemo(() => {
    const map = new Map<string, ApiRewardCatalogItemOut>()
    for (const c of catalog) map.set(c.code, c)
    return map
  }, [catalog])

  return (
    <CitizenShell
      title="Vinh danh Công dân số"
      sub="Ghi nhận phản ánh trung thực, đổi quà thiết thực và quản lý voucher của bạn"
      toast={toast}
    >
      {/* Confirm redeem modal */}
      {confirmItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/45 p-4 backdrop-blur-[2px] print:hidden">
          <div className="w-full max-w-[440px]">
            <ModalDialog
              variant="modal"
              title="Xác nhận đổi phần thưởng"
              confirm={redeeming ? 'Đang xử lý…' : `Đổi ${confirmItem.points_cost} điểm`}
              cancelLabel="Hủy"
              onCancel={() => !redeeming && setConfirmItem(null)}
              onConfirm={handleRedeem}
            >
              <div className="space-y-3 text-[13px]">
                <RewardCover
                  imageUrl={confirmItem.image_url}
                  category={confirmItem.category}
                  alt={confirmItem.name}
                  className="h-32 w-full rounded-tile"
                />
                <div>
                  <p className="text-[15px] font-bold text-ink">{confirmItem.name}</p>
                  {confirmItem.partner_name && (
                    <p className="mt-0.5 flex items-center gap-1 text-[12px] text-muted">
                      <Building2 size={12} {...ic} />
                      {confirmItem.partner_name}
                    </p>
                  )}
                </div>
                <p className="rounded-tile bg-surface p-3 text-[12px] text-muted">
                  Điểm khả dụng sẽ giảm <strong className="text-ink">{confirmItem.points_cost} điểm</strong>.
                  Điểm vinh danh & thứ hạng trên bảng xếp hạng <strong className="text-ink">không bị thay đổi</strong>.
                  {confirmItem.valid_days > 0 ? ` Hạn dùng: ${confirmItem.valid_days} ngày kể từ khi đổi.` : ''}
                </p>
              </div>
            </ModalDialog>
          </div>
        </div>
      )}

      {/* Digital Voucher Pass Modal */}
      {activePass && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-ink/55 p-0 backdrop-blur-[2px] sm:items-center sm:p-4 print:hidden"
          onClick={() => {
            if (!usingVoucher) {
              setActivePass(null)
              setConfirmSelfUse(false)
            }
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="animate-rise max-h-[92dvh] w-full max-w-[420px] overflow-y-auto rounded-t-[24px] bg-card shadow-card sm:rounded-[24px]"
          >
            <div className="relative">
              <RewardCover
                imageUrl={activePass.image_url}
                category={catalogByCode.get(activePass.reward_code)?.category ?? 'VOUCHER'}
                alt={activePass.reward_name}
                className="h-36 w-full"
              />
              <button
                type="button"
                aria-label="Đóng"
                onClick={() => {
                  setActivePass(null)
                  setConfirmSelfUse(false)
                }}
                className="absolute top-3 right-3 flex size-8 items-center justify-center rounded-full bg-card/90 text-ink shadow-card"
              >
                <X size={16} {...ic} />
              </button>
              <div className="absolute bottom-3 left-3">
                <VoucherStatusBadge status={activePass.status} />
              </div>
            </div>

            <div className="p-5">
              <h3 className="text-[17px] leading-snug font-bold text-ink">{activePass.reward_name}</h3>
              {activePass.partner_name && (
                <p className="mt-1 flex items-center gap-1.5 text-[12px] text-muted">
                  <Building2 size={13} {...ic} className="shrink-0" />
                  <span>{activePass.partner_name}</span>
                </p>
              )}

              <div className="mt-4 flex flex-col items-center rounded-card border border-dashed border-black/15 bg-surface/70 p-4">
                <VoucherQRCode
                  code={activePass.voucher_code}
                  size={156}
                  className={cn(
                    'rounded-2xl bg-white p-2 shadow-sm',
                    activePass.status !== 'ISSUED' && 'opacity-40 grayscale',
                  )}
                />
                <div className="mt-3 flex items-center gap-2">
                  <span className="text-[18px] font-bold tracking-wider text-ink tabular-nums">
                    {activePass.voucher_code}
                  </span>
                  <button
                    type="button"
                    onClick={() => copyVoucher(activePass.voucher_code)}
                    className="inline-flex h-7 items-center gap-1 rounded-full bg-card px-2.5 text-[11px] font-semibold text-ink shadow-sm transition hover:bg-page"
                  >
                    {copiedCode === activePass.voucher_code ? <Check size={12} {...ic} /> : <Copy size={12} {...ic} />}
                    {copiedCode === activePass.voucher_code ? 'Đã chép' : 'Chép'}
                  </button>
                </div>
                <p className="mt-1.5 text-[11px] text-muted">
                  Hạn sử dụng: <strong className="text-ink">{formatDateVi(activePass.expires_at)}</strong>
                </p>
                {activePass.used_at && (
                  <p className="mt-1 text-[11px] text-muted">
                    Đã dùng lúc: <strong className="text-ink">{formatDateTimeVi(activePass.used_at)}</strong>
                  </p>
                )}
              </div>

              {activePass.usage_instructions && (
                <div className="mt-4 rounded-tile bg-surface p-3">
                  <p className="text-[12px] font-semibold text-ink">Hướng dẫn sử dụng</p>
                  <p className="mt-1 text-[12px] leading-relaxed whitespace-pre-line text-muted">
                    {activePass.usage_instructions}
                  </p>
                </div>
              )}

              <div className="mt-4 flex flex-col gap-2">
                {catalogByCode.get(activePass.reward_code)?.is_printable_certificate && (
                  <Button
                    icon={Printer}
                    onClick={() => {
                      const cert = activePass
                      setActivePass(null)
                      setPrintCert(cert)
                    }}
                  >
                    In / Lưu PDF Chứng nhận (A4)
                  </Button>
                )}

                {activePass.status === 'ISSUED' && !catalogByCode.get(activePass.reward_code)?.is_printable_certificate && (
                  !confirmSelfUse ? (
                    <Button
                      variant="primary"
                      icon={CheckCircle2}
                      onClick={() => setConfirmSelfUse(true)}
                    >
                      Xác nhận đã dùng tại quầy
                    </Button>
                  ) : (
                    <div className="rounded-tile bg-accent/10 p-3">
                      <p className="text-[12px] font-medium text-ink">
                        Chỉ bấm xác nhận sau khi nhân viên đối tác đã quét mã hoặc trao quà. Thao tác này không thể hoàn tác.
                      </p>
                      <div className="mt-2.5 flex gap-2">
                        <Button size="sm" variant="subtle" onClick={() => setConfirmSelfUse(false)}>
                          Chưa dùng
                        </Button>
                        <Button size="sm" variant="danger" loading={usingVoucher} onClick={handleSelfUse}>
                          Chắc chắn đã dùng
                        </Button>
                      </div>
                    </div>
                  )
                )}

                <Button
                  variant="subtle"
                  onClick={() => {
                    setActivePass(null)
                    setConfirmSelfUse(false)
                  }}
                >
                  Đóng
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Printable Certificate Modal */}
      {printCert && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/50 p-4">
          <div className="w-full max-w-[680px] rounded-card bg-white p-6 text-center shadow-card md:p-8">
            <p className="text-[11px] font-bold tracking-[0.16em] text-muted uppercase md:text-[12px]">
              UBND Thành phố Đà Nẵng · Nền tảng Quản lý Sự cố Đô thị Thông minh
            </p>
            <h2 className="mt-4 text-[22px] font-bold text-ink md:text-[28px]">
              GIẤY CHỨNG NHẬN CÔNG DÂN SỐ TIÊU BIỂU
            </h2>
            <p className="mt-3 text-[13px] text-muted md:text-[14px]">
              Trân trọng tuyên dương và ghi nhận đóng góp của công dân
            </p>
            <p className="mt-3 text-[26px] font-bold text-urgent md:text-[32px]">
              {myRewards?.full_name || 'Công dân Đà Nẵng'}
            </p>
            <p className="mx-auto mt-3 max-w-[500px] text-[13px] text-ink md:text-[14px]">
              Đã tích cực tham gia phản ánh sự cố hạ tầng đô thị trung thực, góp phần xây dựng thành phố Đà Nẵng an toàn, văn minh và thông minh.
            </p>
            <div className="mt-5 flex justify-center">
              <VoucherQRCode code={printCert.voucher_code} size={96} />
            </div>
            <div className="mt-4 flex flex-wrap items-center justify-center gap-4 text-[12px] text-muted">
              <span>Mã xác thực: <strong className="text-ink tabular-nums">{printCert.voucher_code}</strong></span>
              <span>Ngày cấp: <strong className="text-ink">{formatDateVi(printCert.created_at)}</strong></span>
              <span>Điểm vinh danh: <strong className="text-ink">{myRewards?.lifetime_points ?? 0}</strong></span>
            </div>
            <div className="mt-7 flex justify-center gap-3 print:hidden">
              <Button variant="subtle" onClick={() => setPrintCert(null)}>Đóng</Button>
              <Button icon={Printer} onClick={() => window.print()}>In / Lưu PDF (A4)</Button>
            </div>
          </div>
        </div>
      )}

      {/* Top Navigation Tabs & Filters */}
      <div className="mb-4 flex flex-col gap-3 md:mb-5 md:flex-row md:items-center md:justify-between print:hidden">
        <div className="no-scrollbar overflow-x-auto pb-0.5 md:pb-0">
          <div className="min-w-max">
            <PillTab tone="ink" items={mainTabs} value={currentTabLabel} onChange={handleMainTabChange} />
          </div>
        </div>
        {tab === TAB_BOARD && (
          <div className="no-scrollbar flex items-center gap-2 overflow-x-auto pb-0.5 md:pb-0">
            <div className="flex shrink-0 items-center gap-1 rounded-full bg-card p-1 shadow-card">
              {PERIODS.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => setPeriod(p.id)}
                  className={cn(
                    'h-8 rounded-full px-3 text-[12px] font-semibold whitespace-nowrap transition',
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
              className="h-10 shrink-0 rounded-full bg-card px-4 text-[13px] font-semibold text-ink shadow-card outline-none"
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

      {/* TAB 1: LEADERBOARD */}
      {tab === TAB_BOARD && (
        <div className="space-y-4 print:hidden">
          {board?.current_user_entry && (
            <section className="animate-rise flex flex-col gap-3 rounded-card bg-card p-4 shadow-card sm:flex-row sm:items-center sm:justify-between md:px-6">
              <div className="flex items-center gap-3">
                <IconChip icon={Award} tone="ink" size={40} />
                <div className="min-w-0">
                  <p className="text-[12px] text-muted">Thứ hạng hiện tại của bạn</p>
                  <p className="truncate text-[15px] font-bold md:text-[16px]">
                    Hạng #{board.current_user_entry.rank} · {board.current_user_entry.tier_name}
                  </p>
                </div>
              </div>
              <div className="flex items-center justify-between gap-4 border-t border-surface pt-3 sm:border-t-0 sm:pt-0">
                <div className="flex items-center gap-5">
                  <div>
                    <p className="text-[11px] text-muted">Điểm vinh danh</p>
                    <p className="text-[18px] leading-tight font-bold tabular-nums">
                      {board.current_user_entry.lifetime_points}
                    </p>
                  </div>
                  <div>
                    <p className="text-[11px] text-muted">Phiếu hợp lệ</p>
                    <p className="text-[18px] leading-tight font-bold text-done tabular-nums">
                      {board.current_user_entry.verified_reports}
                    </p>
                  </div>
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant="subtle" icon={Wallet} onClick={() => setTab(TAB_WALLET)}>
                    Ví quà
                  </Button>
                  <Button size="sm" icon={Gift} onClick={() => setTab(TAB_STORE)}>
                    Đổi quà
                  </Button>
                </div>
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
              {/* Podium: mobile stacks #1 full width on top, #2 & #3 side-by-side; desktop shows #2 - #1 - #3 */}
              <div className="grid grid-cols-2 gap-3 md:hidden">
                {top1 && <div className="col-span-2"><PodiumCard entry={top1} place={1} /></div>}
                {top2 && <PodiumCard entry={top2} place={2} compactMobile />}
                {top3 && <PodiumCard entry={top3} place={3} compactMobile />}
              </div>
              <div className="hidden md:grid md:grid-cols-3 md:items-end md:gap-4">
                <div>{top2 && <PodiumCard entry={top2} place={2} />}</div>
                <div>{top1 && <PodiumCard entry={top1} place={1} />}</div>
                <div>{top3 && <PodiumCard entry={top3} place={3} />}</div>
              </div>

              {/* Dynamic Honor Tiers Strip */}
              {tiers.length > 0 && (
                <section className="rounded-card bg-card p-4 shadow-card md:p-5">
                  <div className="mb-3 flex items-center justify-between gap-2">
                    <h2 className="text-[14px] font-semibold md:text-[15px]">Mốc danh hiệu Công dân số</h2>
                    <span className="text-[11px] text-muted">Cập nhật theo chính sách thành phố</span>
                  </div>
                  <div className="no-scrollbar flex gap-2.5 overflow-x-auto pb-0.5 md:grid md:grid-cols-4 md:overflow-visible md:pb-0">
                    {tiers.map((t) => (
                      <div
                        key={t.code}
                        className="min-w-[180px] shrink-0 rounded-tile bg-surface p-3 md:min-w-0"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span
                            className="inline-block size-2.5 rounded-full"
                            style={{ backgroundColor: t.badge_color || '#111111' }}
                          />
                          <span className="text-[12px] font-bold text-ink tabular-nums">
                            ≥ {t.min_points} đ
                          </span>
                        </div>
                        <p className="mt-1.5 text-[13px] font-semibold text-ink">{t.name}</p>
                        {t.perks && (
                          <p className="mt-0.5 line-clamp-2 text-[11px] text-muted">{t.perks}</p>
                        )}
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {/* Full Ranking Table */}
              <section className="animate-rise overflow-hidden rounded-card bg-card shadow-card">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-surface px-4 py-3.5 md:px-6 md:py-4">
                  <div className="min-w-0">
                    <h2 className="text-[15px] font-semibold md:text-[16px]">Danh sách tuyên dương</h2>
                    <p className="text-[11px] text-muted md:text-[12px]">
                      Chỉ tính phản ánh được IOC xác thực thật, loại trừ ảnh trùng & báo cáo ảo
                    </p>
                  </div>
                  <span className="inline-flex h-7 shrink-0 items-center rounded-full bg-surface px-3 text-[12px] font-semibold tabular-nums">
                    {board?.total_contributors ?? items.length} công dân
                  </span>
                </div>
                <div className="divide-y divide-surface">
                  {items.map((entry) => (
                    <div
                      key={entry.user_id}
                      className={cn(
                        'flex items-center justify-between gap-2.5 px-4 py-3 transition md:px-6 md:py-3.5',
                        entry.is_current_user ? 'bg-surface/80' : 'hover:bg-surface/40',
                      )}
                    >
                      <div className="flex min-w-0 flex-1 items-center gap-2.5 md:gap-4">
                        <span
                          className={cn(
                            'flex size-7 shrink-0 items-center justify-center rounded-full text-[12px] font-bold tabular-nums md:size-8 md:text-[13px]',
                            entry.rank <= 3 ? 'bg-ink text-white' : 'bg-surface text-ink',
                          )}
                        >
                          {entry.rank}
                        </span>
                        <Avatar name={entry.display_name} size={32} color={entry.rank % 4} />
                        <div className="min-w-0 flex-1">
                          <p className="flex items-center gap-1.5 truncate text-[13px] font-semibold md:text-[14px]">
                            <span className="truncate">{entry.display_name}</span>
                            {entry.is_current_user && (
                              <span className="inline-flex h-4 shrink-0 items-center rounded-full bg-ink px-1.5 text-[10px] font-semibold text-white md:h-5 md:px-2 md:text-[11px]">
                                Bạn
                              </span>
                            )}
                          </p>
                          <p className="flex items-center gap-1.5 truncate text-[11px] text-muted md:text-[12px]">
                            <span
                              className="inline-block size-2 shrink-0 rounded-full"
                              style={{ backgroundColor: entry.badge_color || '#64748b' }}
                            />
                            <span className="truncate">
                              {entry.tier_name}
                              {entry.top_district ? ` · ${entry.top_district}` : ''}
                            </span>
                          </p>
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-3 text-right tabular-nums md:gap-6">
                        <div className="hidden sm:block">
                          <p className="text-[13px] font-semibold text-ink">{entry.verified_reports} phiếu</p>
                          <p className="text-[11px] text-done">{entry.accuracy_rate}% chính xác</p>
                        </div>
                        <div className="min-w-[56px] md:min-w-[72px]">
                          <p className="text-[15px] leading-tight font-bold text-ink md:text-[16px]">
                            {entry.lifetime_points}
                          </p>
                          <p className="text-[10px] text-muted md:text-[11px]">điểm</p>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            </>
          )}
        </div>
      )}

      {/* TAB 2: REWARDS STORE */}
      {tab === TAB_STORE && (
        <div className="space-y-4 print:hidden">
          {!isLoggedIn ? (
            <section className="flex flex-col items-center rounded-card bg-card p-8 text-center shadow-card md:p-10">
              <IconChip icon={Gift} tone="ink" size={48} />
              <h2 className="mt-4 text-[18px] font-bold">Đăng nhập để xem điểm & đổi phần thưởng</h2>
              <p className="mt-1 mb-5 max-w-[420px] text-[13px] text-muted">
                Điểm thưởng được tích lũy tự động khi phản ánh của bạn được IOC xác thực thật và không giảm thứ hạng khi đổi quà.
              </p>
              <Button icon={LogIn} onClick={() => { window.location.href = '/auth/login?next=/leaderboard' }}>
                Đăng nhập tài khoản Công dân
              </Button>
            </section>
          ) : (
            <section
              className="animate-rise grid grid-cols-1 gap-5 rounded-card p-5 text-white shadow-card md:grid-cols-12 md:p-6"
              style={{
                background:
                  'radial-gradient(110% 150% at 100% 100%, rgba(229,37,27,0.55) 0%, rgba(229,37,27,0) 60%), #111111',
              }}
            >
              <div className="md:col-span-7">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className="inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-[12px] font-semibold text-white"
                    style={{ backgroundColor: myRewards?.tier.badge_color || 'rgba(255,255,255,0.2)' }}
                  >
                    <Sparkles size={13} {...ic} />
                    {myRewards?.tier.name || 'Công dân Tích cực'}
                  </span>
                  <button
                    type="button"
                    onClick={() => setTab(TAB_WALLET)}
                    className="inline-flex h-7 items-center gap-1.5 rounded-full bg-white/15 px-3 text-[12px] font-semibold text-white transition hover:bg-white/25"
                  >
                    <Wallet size={12} {...ic} />
                    Ví quà ({activeVouchers.length})
                  </button>
                </div>
                <h2 className="mt-3 text-[22px] font-bold md:text-[24px]">{myRewards?.full_name}</h2>
                <p className="mt-1 text-[12px] text-white/75 md:text-[13px]">
                  {myRewards?.verified_reports ?? 0} phản ánh xác thực · Độ chính xác {myRewards?.accuracy_rate ?? 100}%
                  {myRewards?.rank ? ` · Hạng #${myRewards.rank}` : ''}
                </p>
                <div className="mt-4">
                  <div className="flex justify-between gap-2 text-[11px] text-white/80 md:text-[12px]">
                    <span>Tiến độ danh hiệu</span>
                    <span className="text-right">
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
                <div className="rounded-tile bg-white/10 p-3.5 md:p-4">
                  <p className="text-[11px] text-white/70 md:text-[12px]">Điểm khả dụng</p>
                  <p className="mt-1.5 text-[28px] leading-none font-bold tabular-nums md:text-[32px]">
                    {myRewards?.available_points ?? 0}
                  </p>
                  <p className="mt-1 text-[11px] text-white/60">Dùng để đổi quà</p>
                </div>
                <div className="rounded-tile bg-white/10 p-3.5 md:p-4">
                  <p className="text-[11px] text-white/70 md:text-[12px]">Điểm vinh danh</p>
                  <p className="mt-1.5 text-[28px] leading-none font-bold tabular-nums md:text-[32px]">
                    {myRewards?.lifetime_points ?? 0}
                  </p>
                  <p className="mt-1 text-[11px] text-white/60">Không giảm khi đổi</p>
                </div>
              </div>
            </section>
          )}

          {/* Category filter */}
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div className="no-scrollbar flex gap-1.5 overflow-x-auto pb-0.5">
              {CAT_FILTERS.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setStoreCategory(f.id)}
                  className={cn(
                    'h-8 shrink-0 rounded-full px-3.5 text-[12px] font-semibold transition',
                    storeCategory === f.id
                      ? 'bg-ink text-white shadow-sm'
                      : 'bg-card text-muted shadow-card hover:text-ink',
                  )}
                >
                  {f.label}
                </button>
              ))}
            </div>
            <span className="text-[12px] text-muted">Mỗi phản ánh hợp lệ: +10 đến +35 điểm</span>
          </div>

          {filteredCatalog.length === 0 ? (
            <section className="rounded-card bg-card p-10 shadow-card">
              <EmptyState icon={Gift} text="Chưa có phần thưởng nào trong danh mục này" />
            </section>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {filteredCatalog.map((item) => {
                const avail = myRewards?.available_points ?? 0
                const canAfford = isLoggedIn && avail >= item.points_cost
                const outOfStock = item.stock_quantity !== null && item.stock_quantity <= 0
                return (
                  <article
                    key={item.code}
                    className="animate-rise flex flex-col overflow-hidden rounded-card bg-card shadow-card transition hover:-translate-y-0.5"
                  >
                    <div className="relative">
                      <RewardCover
                        imageUrl={item.image_url}
                        category={item.category}
                        alt={item.name}
                        className="aspect-[16/9] w-full"
                      />
                      <span className="absolute top-2.5 left-2.5 inline-flex h-6 items-center rounded-full bg-card/95 px-2.5 text-[11px] font-semibold text-ink shadow-sm">
                        {categoryLabel[item.category] ?? item.category}
                      </span>
                      <span className="absolute right-2.5 bottom-2.5 inline-flex h-7 items-center rounded-full bg-ink px-3 text-[13px] font-bold text-white tabular-nums shadow-card">
                        {item.points_cost} đ
                      </span>
                    </div>

                    <div className="flex flex-1 flex-col p-4">
                      <h3 className="line-clamp-2 text-[15px] leading-snug font-bold text-ink">
                        {item.name}
                      </h3>
                      {item.partner_name && (
                        <p className="mt-1 flex items-center gap-1.5 truncate text-[12px] text-muted">
                          <Building2 size={12} {...ic} className="shrink-0" />
                          <span className="truncate">{item.partner_name}</span>
                        </p>
                      )}
                      <p className="mt-2 line-clamp-2 text-[12px] leading-relaxed text-muted">
                        {item.description}
                      </p>

                      <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                        <span className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-medium', outOfStock ? 'bg-urgent/10 text-urgent' : 'bg-surface')}>
                          <Package size={11} {...ic} />
                          {item.stock_quantity === null
                            ? 'Không giới hạn'
                            : outOfStock
                              ? 'Đã hết suất'
                              : `Còn ${item.stock_quantity} suất`}
                        </span>
                        <span className="inline-flex items-center gap-1 rounded-full bg-surface px-2 py-0.5 font-medium">
                          <CalendarClock size={11} {...ic} />
                          {item.valid_days > 0 ? `HSD ${item.valid_days} ngày` : 'Vô thời hạn'}
                        </span>
                      </div>

                      <div className="mt-auto pt-4 [&>button]:w-full">
                        {!isLoggedIn ? (
                          <Button
                            size="sm"
                            variant="subtle"
                            icon={LogIn}
                            onClick={() => { window.location.href = '/auth/login?next=/leaderboard' }}
                          >
                            Đăng nhập để đổi
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            variant={canAfford && !outOfStock ? 'primary' : 'subtle'}
                            icon={Gift}
                            disabled={!canAfford || outOfStock}
                            onClick={() => setConfirmItem(item)}
                          >
                            {outOfStock
                              ? 'Đã hết suất'
                              : canAfford
                                ? 'Đổi phần thưởng'
                                : `Còn thiếu ${item.points_cost - avail} điểm`}
                          </Button>
                        )}
                      </div>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: VOUCHER WALLET */}
      {tab === TAB_WALLET && (
        <div className="space-y-4 print:hidden">
          {!isLoggedIn ? (
            <section className="flex flex-col items-center rounded-card bg-card p-8 text-center shadow-card md:p-10">
              <IconChip icon={Wallet} tone="ink" size={48} />
              <h2 className="mt-4 text-[18px] font-bold">Đăng nhập để mở Ví quà của bạn</h2>
              <p className="mt-1 mb-5 max-w-[420px] text-[13px] text-muted">
                Xuất trình mã QR voucher, nhận quà hiện vật tại Một cửa/IOC và theo dõi toàn bộ lịch sử cộng điểm.
              </p>
              <Button icon={LogIn} onClick={() => { window.location.href = '/auth/login?next=/leaderboard' }}>
                Đăng nhập tài khoản Công dân
              </Button>
            </section>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="inline-flex gap-1 rounded-full bg-card p-1 shadow-card">
                  {[
                    { id: 'active' as const, label: `Sẵn sàng dùng (${activeVouchers.length})` },
                    { id: 'used' as const, label: `Đã dùng / Hết hạn (${usedOrExpiredVouchers.length})` },
                    { id: 'ledger' as const, label: 'Lịch sử điểm' },
                  ].map((st) => (
                    <button
                      key={st.id}
                      type="button"
                      onClick={() => setWalletSubTab(st.id)}
                      className={cn(
                        'h-8 rounded-full px-3 text-[12px] font-semibold whitespace-nowrap transition',
                        walletSubTab === st.id ? 'bg-ink text-white' : 'text-muted hover:text-ink',
                      )}
                    >
                      {st.label}
                    </button>
                  ))}
                </div>
                <Button size="sm" variant="subtle" icon={Gift} onClick={() => setTab(TAB_STORE)}>
                  Đổi thêm quà
                </Button>
              </div>

              {walletSubTab === 'ledger' ? (
                <section className="rounded-card bg-card p-4 shadow-card md:p-5">
                  <h2 className="mb-3 flex items-center gap-2 text-[15px] font-semibold">
                    <History size={16} {...ic} />
                    Lịch sử cộng / trừ điểm theo phản ánh
                  </h2>
                  {!myRewards?.ledger.length ? (
                    <p className="py-8 text-center text-[13px] text-muted">Chưa có lịch sử điểm thưởng.</p>
                  ) : (
                    <div className="space-y-2">
                      {myRewards.ledger.map((row) => (
                        <div
                          key={row.ticket_code}
                          className="flex items-start justify-between gap-3 rounded-tile bg-surface p-3"
                        >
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
              ) : (
                (() => {
                  const list = walletSubTab === 'active' ? activeVouchers : usedOrExpiredVouchers
                  if (!list.length) {
                    return (
                      <section className="rounded-card bg-card p-8 text-center shadow-card">
                        <EmptyState
                          icon={Ticket}
                          text={
                            walletSubTab === 'active'
                              ? 'Bạn chưa có voucher nào sẵn sàng dùng'
                              : 'Chưa có voucher đã sử dụng hoặc hết hạn'
                          }
                        />
                        {walletSubTab === 'active' && (
                          <Button icon={Gift} onClick={() => setTab(TAB_STORE)}>
                            Khám phá phần thưởng
                          </Button>
                        )}
                      </section>
                    )
                  }
                  return (
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2 md:gap-4">
                      {list.map((r) => {
                        const isCert = catalogByCode.get(r.reward_code)?.is_printable_certificate
                        return (
                          <article
                            key={r.id}
                            className="animate-rise flex overflow-hidden rounded-card bg-card shadow-card"
                          >
                            <RewardCover
                              imageUrl={r.image_url}
                              category={catalogByCode.get(r.reward_code)?.category ?? 'VOUCHER'}
                              alt={r.reward_name}
                              className="w-24 shrink-0 sm:w-28"
                            />
                            <div className="flex min-w-0 flex-1 flex-col justify-between p-3.5">
                              <div>
                                <div className="flex items-start justify-between gap-2">
                                  <VoucherStatusBadge status={r.status} />
                                  <span className="shrink-0 text-[11px] font-semibold text-muted tabular-nums">
                                    -{r.points_cost} đ
                                  </span>
                                </div>
                                <h3 className="mt-1.5 line-clamp-2 text-[14px] leading-snug font-bold text-ink">
                                  {r.reward_name}
                                </h3>
                                {r.partner_name && (
                                  <p className="mt-0.5 truncate text-[11px] text-muted">{r.partner_name}</p>
                                )}
                                <p className="mt-1 text-[11px] text-muted">
                                  Mã: <strong className="text-ink tabular-nums">{r.voucher_code}</strong> · HSD {formatDateVi(r.expires_at)}
                                </p>
                              </div>
                              <div className="mt-3 flex flex-wrap gap-1.5">
                                <Button
                                  size="sm"
                                  variant={r.status === 'ISSUED' ? 'primary' : 'subtle'}
                                  icon={QrCode}
                                  onClick={() => {
                                    setConfirmSelfUse(false)
                                    setActivePass(r)
                                  }}
                                >
                                  {r.status === 'ISSUED' ? 'Dùng ngay / QR' : 'Xem chi tiết'}
                                </Button>
                                {isCert && (
                                  <Button
                                    size="sm"
                                    variant="subtle"
                                    icon={Printer}
                                    onClick={() => setPrintCert(r)}
                                  >
                                    In A4
                                  </Button>
                                )}
                              </div>
                            </div>
                          </article>
                        )
                      })}
                    </div>
                  )
                })()
              )}
            </>
          )}
        </div>
      )}
    </CitizenShell>
  )
}
