'use client'

import { useCallback, useEffect, useState, type ChangeEvent } from 'react'
import {
  Award,
  CheckCircle2,
  Gift,
  ImagePlus,
  Pencil,
  Plus,
  Save,
  Search,
  ShieldCheck,
  Ticket,
  Trash2,
  X,
} from 'lucide-react'
import { Button, EmptyState, PillTab, Skeleton, cn, ic } from '../components/primitives'
import { VoucherQRCode } from '../components/VoucherQRCode'
import AdminShell from './AdminShell'
import {
  apiAdminCreateReward,
  apiAdminDeleteReward,
  apiAdminListRedemptions,
  apiAdminListRewardCatalog,
  apiAdminLookupRedemption,
  apiAdminUpdateReward,
  apiAdminUpdateRewardTiers,
  apiAdminUploadRewardImage,
  apiAdminVerifyUseRedemption,
  apiGetRewardTiers,
  resolveRewardImageUrl,
  type ApiRewardCatalogItemOut,
  type ApiRewardRedemptionOut,
  type ApiTierConfigIn,
  type ApiTierConfigOut,
} from '../lib/backend-api'

const TABS = ['Danh mục phần thưởng', 'Mốc điểm & Danh hiệu', 'Quầy xác thực mã']

const CATEGORY_OPTIONS: { value: 'VOUCHER' | 'GIFT' | 'CERTIFICATE'; label: string }[] = [
  { value: 'VOUCHER', label: 'Voucher điện tử' },
  { value: 'GIFT', label: 'Quà hiện vật' },
  { value: 'CERTIFICATE', label: 'Chứng nhận điện tử' },
]

const STATUS_FILTERS = [
  { id: 'ALL', label: 'Tất cả' },
  { id: 'ISSUED', label: 'Chưa dùng' },
  { id: 'USED', label: 'Đã dùng' },
  { id: 'EXPIRED', label: 'Hết hạn' },
]

type RewardFormState = {
  id?: string
  code: string
  name: string
  description: string
  partner_name: string
  points_cost: string
  category: 'VOUCHER' | 'GIFT' | 'CERTIFICATE'
  image_url: string
  usage_instructions: string
  stock_quantity: string
  valid_days: string
  is_printable_certificate: boolean
  is_active: boolean
  sort_order: string
}

const emptyForm = (): RewardFormState => ({
  code: '',
  name: '',
  description: '',
  partner_name: '',
  points_cost: '50',
  category: 'VOUCHER',
  image_url: '',
  usage_instructions: '',
  stock_quantity: '',
  valid_days: '60',
  is_printable_certificate: false,
  is_active: true,
  sort_order: '10',
})

function formatDateVi(iso: string | null | undefined): string {
  if (!iso) return 'Vô thời hạn'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()}`
}

export default function AdminRewardsScreen() {
  const [tab, setTab] = useState(TABS[0])
  const [catalog, setCatalog] = useState<ApiRewardCatalogItemOut[]>([])
  const [tiers, setTiers] = useState<ApiTierConfigOut[]>([])
  const [redemptions, setRedemptions] = useState<ApiRewardRedemptionOut[]>([])
  const [loading, setLoading] = useState(true)
  const [toast, setToast] = useState<null | { kind: 'success' | 'error' | 'info'; text: string }>(null)

  // Reward modal state
  const [formOpen, setFormOpen] = useState(false)
  const [form, setForm] = useState<RewardFormState>(emptyForm)
  const [savingForm, setSavingForm] = useState(false)
  const [uploadingImg, setUploadingImg] = useState(false)

  // Tier edit state
  const [savingTiers, setSavingTiers] = useState(false)

  // Counter verification state
  const [lookupCode, setLookupCode] = useState('')
  const [lookupResult, setLookupResult] = useState<ApiRewardRedemptionOut | null>(null)
  const [lookupNote, setLookupNote] = useState('')
  const [lookingUp, setLookingUp] = useState(false)
  const [verifyingId, setVerifyingId] = useState<string | null>(null)
  const [redStatusFilter, setRedStatusFilter] = useState('ALL')

  const say = useCallback((kind: 'success' | 'error' | 'info', text: string) => {
    setToast({ kind, text })
    setTimeout(() => setToast(null), 3000)
  }, [])

  const loadAll = useCallback(async () => {
    setLoading(true)
    try {
      const [cat, tr, reds] = await Promise.all([
        apiAdminListRewardCatalog(),
        apiGetRewardTiers(),
        apiAdminListRedemptions({ status: redStatusFilter, limit: 100 }),
      ])
      setCatalog(cat)
      setTiers(tr)
      setRedemptions(reds)
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không tải được dữ liệu phần thưởng.')
    } finally {
      setLoading(false)
    }
  }, [redStatusFilter, say])

  useEffect(() => {
    queueMicrotask(() => {
      void loadAll()
    })
  }, [loadAll])

  const openCreate = () => {
    setForm(emptyForm())
    setFormOpen(true)
  }

  const openEdit = (item: ApiRewardCatalogItemOut) => {
    setForm({
      id: item.id ?? undefined,
      code: item.code,
      name: item.name,
      description: item.description,
      partner_name: item.partner_name,
      points_cost: String(item.points_cost),
      category:
        item.category === 'GIFT' || item.category === 'CERTIFICATE'
          ? item.category
          : 'VOUCHER',
      image_url: item.image_url ?? '',
      usage_instructions: item.usage_instructions ?? '',
      stock_quantity: item.stock_quantity === null ? '' : String(item.stock_quantity),
      valid_days: String(item.valid_days),
      is_printable_certificate: item.is_printable_certificate,
      is_active: item.is_active,
      sort_order: String(item.sort_order),
    })
    setFormOpen(true)
  }

  const handleUploadImage = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setUploadingImg(true)
    try {
      const res = await apiAdminUploadRewardImage(file)
      setForm((prev) => ({ ...prev, image_url: res.image_url }))
      say('success', 'Đã tải ảnh phần thưởng lên máy chủ.')
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể tải ảnh lên.')
    } finally {
      setUploadingImg(false)
      e.target.value = ''
    }
  }

  const handleSaveReward = async () => {
    const points = Number(form.points_cost)
    if (!form.name.trim() || !Number.isFinite(points) || points <= 0) {
      say('error', 'Vui lòng nhập tên phần thưởng và số điểm hợp lệ.')
      return
    }
    if (!form.id && !form.code.trim()) {
      say('error', 'Vui lòng nhập mã phần thưởng (ví dụ: VOUCHER_CINEMA).')
      return
    }
    setSavingForm(true)
    try {
      const stock = form.stock_quantity.trim() === '' ? null : Math.max(0, Number(form.stock_quantity))
      const validDays = Math.max(0, Number(form.valid_days) || 0)
      const sortOrder = Math.max(0, Number(form.sort_order) || 0)
      if (form.id) {
        await apiAdminUpdateReward(form.id, {
          name: form.name.trim(),
          description: form.description.trim(),
          partner_name: form.partner_name.trim(),
          points_cost: points,
          category: form.category,
          image_url: form.image_url.trim() || null,
          usage_instructions: form.usage_instructions.trim() || null,
          stock_quantity: stock,
          valid_days: validDays,
          is_printable_certificate: form.is_printable_certificate,
          is_active: form.is_active,
          sort_order: sortOrder,
        })
        say('success', 'Đã cập nhật phần thưởng.')
      } else {
        await apiAdminCreateReward({
          code: form.code.trim().toUpperCase(),
          name: form.name.trim(),
          description: form.description.trim(),
          partner_name: form.partner_name.trim(),
          points_cost: points,
          category: form.category,
          image_url: form.image_url.trim() || null,
          usage_instructions: form.usage_instructions.trim() || null,
          stock_quantity: stock,
          valid_days: validDays,
          is_printable_certificate: form.is_printable_certificate,
          is_active: form.is_active,
          sort_order: sortOrder,
        })
        say('success', 'Đã thêm phần thưởng mới.')
      }
      setFormOpen(false)
      await loadAll()
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể lưu phần thưởng.')
    } finally {
      setSavingForm(false)
    }
  }

  const handleDeleteReward = async (item: ApiRewardCatalogItemOut) => {
    if (!item.id) return
    if (!window.confirm(`Xóa phần thưởng "${item.name}"?`)) return
    try {
      await apiAdminDeleteReward(item.id)
      say('success', 'Đã xóa phần thưởng.')
      await loadAll()
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể xóa phần thưởng.')
    }
  }

  const handleToggleActive = async (item: ApiRewardCatalogItemOut) => {
    if (!item.id) return
    try {
      await apiAdminUpdateReward(item.id, { is_active: !item.is_active })
      say('success', item.is_active ? 'Đã ẩn phần thưởng.' : 'Đã kích hoạt phần thưởng.')
      await loadAll()
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể cập nhật trạng thái.')
    }
  }

  const updateTierRow = (idx: number, patch: Partial<ApiTierConfigOut>) => {
    setTiers((prev) => prev.map((t, i) => (i === idx ? { ...t, ...patch } : t)))
  }

  const handleAddTier = () => {
    const nextOrder = tiers.length + 1
    setTiers((prev) => [
      ...prev,
      {
        id: null,
        code: `TIER_${nextOrder}`,
        name: 'Danh hiệu mới',
        min_points: (prev[prev.length - 1]?.min_points ?? 0) + 100,
        badge_color: '#111111',
        perks: '',
        sort_order: nextOrder,
      },
    ])
  }

  const handleSaveTiers = async () => {
    setSavingTiers(true)
    try {
      const payload: ApiTierConfigIn[] = tiers.map((t, idx) => ({
        code: t.code.trim().toUpperCase(),
        name: t.name.trim(),
        min_points: Math.max(0, Number(t.min_points) || 0),
        badge_color: t.badge_color || '#111111',
        perks: t.perks?.trim() || null,
        sort_order: idx + 1,
      }))
      const updated = await apiAdminUpdateRewardTiers(payload)
      setTiers(updated)
      say('success', 'Đã lưu cấu hình mốc điểm & danh hiệu!')
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể lưu mốc điểm.')
    } finally {
      setSavingTiers(false)
    }
  }

  const handleLookup = async () => {
    if (!lookupCode.trim()) return
    setLookingUp(true)
    setLookupResult(null)
    try {
      const res = await apiAdminLookupRedemption(lookupCode)
      setLookupResult(res)
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không tìm thấy mã voucher.')
    } finally {
      setLookingUp(false)
    }
  }

  const handleVerifyUse = async (redemptionId: string, note?: string) => {
    setVerifyingId(redemptionId)
    try {
      const updated = await apiAdminVerifyUseRedemption(redemptionId, note)
      if (lookupResult?.id === redemptionId) setLookupResult(updated)
      setLookupNote('')
      say('success', `Đã xác nhận sử dụng mã ${updated.voucher_code}!`)
      await loadAll()
    } catch (err) {
      say('error', err instanceof Error ? err.message : 'Không thể xác nhận mã.')
    } finally {
      setVerifyingId(null)
    }
  }

  return (
    <AdminShell
      title="Vinh danh & Phần thưởng"
      subtitle="Quản lý danh mục quà đổi điểm, mốc danh hiệu và quầy xác thực mã DN-RWD"
      toast={toast}
      actions={
        tab === TABS[0] ? (
          <Button icon={Plus} onClick={openCreate}>Thêm phần thưởng</Button>
        ) : undefined
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PillTab tone="ink" items={TABS} value={tab} onChange={setTab} />
      </div>

      {/* Reward Create/Edit Modal */}
      {formOpen && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-ink/45 p-4 backdrop-blur-[2px]">
          <div className="max-h-[92vh] w-full max-w-[640px] overflow-y-auto rounded-card bg-card p-6 shadow-card">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-[18px] font-bold">
                {form.id ? 'Chỉnh sửa phần thưởng' : 'Thêm phần thưởng mới'}
              </h2>
              <button
                type="button"
                onClick={() => setFormOpen(false)}
                className="flex size-8 items-center justify-center rounded-full bg-surface"
              >
                <X size={16} {...ic} />
              </button>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="block">
                <span className="mb-1 block text-[12px] text-muted">Mã phần thưởng *</span>
                <input
                  value={form.code}
                  disabled={Boolean(form.id)}
                  onChange={(e) => setForm((p) => ({ ...p, code: e.target.value.toUpperCase() }))}
                  placeholder="VOUCHER_BUS_10"
                  className="h-10 w-full rounded-tile bg-surface px-3 text-[14px] outline-none focus:ring-2 focus:ring-ink disabled:opacity-60"
                />
              </label>

              <label className="block">
                <span className="mb-1 block text-[12px] text-muted">Phân loại</span>
                <select
                  value={form.category}
                  onChange={(e) =>
                    setForm((p) => ({
                      ...p,
                      category: e.target.value as 'VOUCHER' | 'GIFT' | 'CERTIFICATE',
                    }))
                  }
                  className="h-10 w-full rounded-tile bg-surface px-3 text-[14px] outline-none focus:ring-2 focus:ring-ink"
                >
                  {CATEGORY_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </label>

              <label className="block sm:col-span-2">
                <span className="mb-1 block text-[12px] text-muted">Tên phần thưởng *</span>
                <input
                  value={form.name}
                  onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                  placeholder="Thẻ 10 lượt xe buýt trợ giá Đà Nẵng"
                  className="h-10 w-full rounded-tile bg-surface px-3 text-[14px] outline-none focus:ring-2 focus:ring-ink"
                />
              </label>

              <label className="block sm:col-span-2">
                <span className="mb-1 block text-[12px] text-muted">Đơn vị / Đối tác phát hành</span>
                <input
                  value={form.partner_name}
                  onChange={(e) => setForm((p) => ({ ...p, partner_name: e.target.value }))}
                  placeholder="IOC Đà Nẵng / DATRAMAC / Đối tác..."
                  className="h-10 w-full rounded-tile bg-surface px-3 text-[14px] outline-none focus:ring-2 focus:ring-ink"
                />
              </label>

              <label className="block">
                <span className="mb-1 block text-[12px] text-muted">Điểm quy đổi *</span>
                <input
                  type="number"
                  min={1}
                  value={form.points_cost}
                  onChange={(e) => setForm((p) => ({ ...p, points_cost: e.target.value }))}
                  className="h-10 w-full rounded-tile bg-surface px-3 text-[14px] outline-none focus:ring-2 focus:ring-ink"
                />
              </label>

              <label className="block">
                <span className="mb-1 block text-[12px] text-muted">Tồn kho (bỏ trống = vô hạn)</span>
                <input
                  type="number"
                  min={0}
                  value={form.stock_quantity}
                  onChange={(e) => setForm((p) => ({ ...p, stock_quantity: e.target.value }))}
                  placeholder="Ví dụ: 100"
                  className="h-10 w-full rounded-tile bg-surface px-3 text-[14px] outline-none focus:ring-2 focus:ring-ink"
                />
              </label>

              <label className="block">
                <span className="mb-1 block text-[12px] text-muted">Hạn sử dụng (ngày, 0 = vô thời hạn)</span>
                <input
                  type="number"
                  min={0}
                  value={form.valid_days}
                  onChange={(e) => setForm((p) => ({ ...p, valid_days: e.target.value }))}
                  className="h-10 w-full rounded-tile bg-surface px-3 text-[14px] outline-none focus:ring-2 focus:ring-ink"
                />
              </label>

              <label className="block">
                <span className="mb-1 block text-[12px] text-muted">Thứ tự hiển thị</span>
                <input
                  type="number"
                  min={0}
                  value={form.sort_order}
                  onChange={(e) => setForm((p) => ({ ...p, sort_order: e.target.value }))}
                  className="h-10 w-full rounded-tile bg-surface px-3 text-[14px] outline-none focus:ring-2 focus:ring-ink"
                />
              </label>

              {/* Image upload + preview */}
              <div className="sm:col-span-2">
                <span className="mb-1 block text-[12px] text-muted">Ảnh minh họa phần thưởng</span>
                <div className="flex flex-wrap items-center gap-3 rounded-tile bg-surface p-3">
                  {form.image_url ? (
                    <img
                      src={resolveRewardImageUrl(form.image_url) ?? ''}
                      alt="Preview"
                      className="h-16 w-28 rounded-lg object-cover"
                    />
                  ) : (
                    <div className="flex h-16 w-28 items-center justify-center rounded-lg bg-card text-muted">
                      <ImagePlus size={20} {...ic} />
                    </div>
                  )}
                  <div className="min-w-0 flex-1 space-y-2">
                    <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full bg-ink px-3.5 text-[12px] font-semibold text-white">
                      <ImagePlus size={13} {...ic} />
                      {uploadingImg ? 'Đang tải lên…' : 'Tải ảnh từ máy'}
                      <input
                        type="file"
                        accept="image/jpeg,image/png,image/webp"
                        className="hidden"
                        disabled={uploadingImg}
                        onChange={(e) => void handleUploadImage(e)}
                      />
                    </label>
                    <input
                      value={form.image_url}
                      onChange={(e) => setForm((p) => ({ ...p, image_url: e.target.value }))}
                      placeholder="Hoặc dán URL ảnh (/uploads/public/rewards/...)"
                      className="h-9 w-full rounded-tile bg-card px-3 text-[12px] outline-none focus:ring-2 focus:ring-ink"
                    />
                  </div>
                </div>
              </div>

              <label className="block sm:col-span-2">
                <span className="mb-1 block text-[12px] text-muted">Mô tả ngắn</span>
                <textarea
                  rows={2}
                  value={form.description}
                  onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
                  className="w-full resize-none rounded-tile bg-surface p-3 text-[13px] outline-none focus:ring-2 focus:ring-ink"
                />
              </label>

              <label className="block sm:col-span-2">
                <span className="mb-1 block text-[12px] text-muted">Hướng dẫn sử dụng (hiển thị trong Ví quà)</span>
                <textarea
                  rows={3}
                  value={form.usage_instructions}
                  onChange={(e) => setForm((p) => ({ ...p, usage_instructions: e.target.value }))}
                  placeholder="1. Xuất trình mã QR tại quầy..."
                  className="w-full resize-none rounded-tile bg-surface p-3 text-[13px] outline-none focus:ring-2 focus:ring-ink"
                />
              </label>

              <label className="flex items-center gap-2 text-[13px] font-medium">
                <input
                  type="checkbox"
                  checked={form.is_active}
                  onChange={(e) => setForm((p) => ({ ...p, is_active: e.target.checked }))}
                />
                Hiển thị cho công dân đổi
              </label>
              <label className="flex items-center gap-2 text-[13px] font-medium">
                <input
                  type="checkbox"
                  checked={form.is_printable_certificate}
                  onChange={(e) =>
                    setForm((p) => ({ ...p, is_printable_certificate: e.target.checked }))
                  }
                />
                Là giấy chứng nhận in A4
              </label>
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <Button variant="subtle" onClick={() => setFormOpen(false)}>Hủy</Button>
              <Button icon={Save} loading={savingForm} onClick={() => void handleSaveReward()}>
                Lưu phần thưởng
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* TAB 1: REWARD CATALOG */}
      {tab === TABS[0] && (
        loading ? (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {[0, 1, 2].map((i) => <Skeleton key={i} className="h-[260px] rounded-card" />)}
          </div>
        ) : catalog.length === 0 ? (
          <div className="rounded-card bg-card p-10 shadow-card">
            <EmptyState icon={Gift} text="Chưa có phần thưởng nào" />
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {catalog.map((item) => {
              const img = resolveRewardImageUrl(item.image_url)
              return (
                <article
                  key={item.code}
                  className={cn(
                    'flex flex-col overflow-hidden rounded-card bg-card shadow-card transition',
                    !item.is_active && 'opacity-70',
                  )}
                >
                  <div className="relative h-36 bg-surface">
                    {img ? (
                      <img src={img} alt={item.name} className="size-full object-cover" />
                    ) : (
                      <div className="flex size-full items-center justify-center text-muted">
                        <Gift size={28} {...ic} />
                      </div>
                    )}
                    <span
                      className={cn(
                        'absolute top-2.5 left-2.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold',
                        item.is_active ? 'bg-done text-white' : 'bg-ink/75 text-white',
                      )}
                    >
                      {item.is_active ? 'Đang mở' : 'Đang ẩn'}
                    </span>
                    <span className="absolute right-2.5 bottom-2.5 rounded-full bg-ink px-3 py-1 text-[12px] font-bold text-white tabular-nums">
                      {item.points_cost} đ
                    </span>
                  </div>
                  <div className="flex flex-1 flex-col p-4">
                    <p className="text-[11px] font-semibold text-muted tabular-nums">{item.code}</p>
                    <h3 className="mt-0.5 line-clamp-2 text-[15px] font-bold">{item.name}</h3>
                    <p className="mt-1 truncate text-[12px] text-muted">{item.partner_name || 'Chưa gắn đối tác'}</p>
                    <p className="mt-2 text-[12px] text-muted">
                      Tồn kho: <strong className="text-ink">{item.stock_quantity ?? 'Không giới hạn'}</strong> · HSD:{' '}
                      <strong className="text-ink">{item.valid_days > 0 ? `${item.valid_days} ngày` : 'Vô hạn'}</strong>
                    </p>
                    <div className="mt-auto flex flex-wrap gap-1.5 pt-4">
                      <Button size="sm" variant="subtle" icon={Pencil} onClick={() => openEdit(item)}>
                        Sửa
                      </Button>
                      <Button size="sm" variant="subtle" onClick={() => void handleToggleActive(item)}>
                        {item.is_active ? 'Ẩn' : 'Hiện'}
                      </Button>
                      <Button size="sm" variant="ghost" icon={Trash2} onClick={() => void handleDeleteReward(item)}>
                        Xóa
                      </Button>
                    </div>
                  </div>
                </article>
              )
            })}
          </div>
        )
      )}

      {/* TAB 2: TIERS CONFIG */}
      {tab === TABS[1] && (
        <section className="rounded-card bg-card p-5 shadow-card">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-[16px] font-bold">
                <Award size={18} {...ic} />
                Cấu hình mốc điểm & danh hiệu Công dân số
              </h2>
              <p className="text-[12px] text-muted">
                Áp dụng tức thì cho bảng vinh danh và thanh tiến độ cá nhân (phải có ít nhất 1 mốc từ 0 điểm).
              </p>
            </div>
            <div className="flex gap-2">
              <Button size="sm" variant="subtle" icon={Plus} onClick={handleAddTier}>Thêm mốc</Button>
              <Button size="sm" icon={Save} loading={savingTiers} onClick={() => void handleSaveTiers()}>
                Lưu mốc điểm
              </Button>
            </div>
          </div>

          <div className="space-y-3">
            {tiers.map((t, idx) => (
              <div
                key={`${t.code}-${idx}`}
                className="grid grid-cols-1 items-end gap-3 rounded-tile bg-surface p-3 md:grid-cols-12"
              >
                <label className="md:col-span-2">
                  <span className="mb-1 block text-[11px] text-muted">Mã</span>
                  <input
                    value={t.code}
                    onChange={(e) => updateTierRow(idx, { code: e.target.value.toUpperCase() })}
                    className="h-9 w-full rounded-lg bg-card px-2.5 text-[12px] font-semibold outline-none focus:ring-2 focus:ring-ink"
                  />
                </label>
                <label className="md:col-span-3">
                  <span className="mb-1 block text-[11px] text-muted">Tên danh hiệu</span>
                  <input
                    value={t.name}
                    onChange={(e) => updateTierRow(idx, { name: e.target.value })}
                    className="h-9 w-full rounded-lg bg-card px-2.5 text-[13px] outline-none focus:ring-2 focus:ring-ink"
                  />
                </label>
                <label className="md:col-span-2">
                  <span className="mb-1 block text-[11px] text-muted">Điểm tối thiểu</span>
                  <input
                    type="number"
                    min={0}
                    value={t.min_points}
                    onChange={(e) => updateTierRow(idx, { min_points: Number(e.target.value) })}
                    className="h-9 w-full rounded-lg bg-card px-2.5 text-[13px] font-bold tabular-nums outline-none focus:ring-2 focus:ring-ink"
                  />
                </label>
                <label className="md:col-span-1">
                  <span className="mb-1 block text-[11px] text-muted">Màu</span>
                  <input
                    type="color"
                    value={t.badge_color || '#111111'}
                    onChange={(e) => updateTierRow(idx, { badge_color: e.target.value })}
                    className="h-9 w-full cursor-pointer rounded-lg bg-card p-1"
                  />
                </label>
                <label className="md:col-span-3">
                  <span className="mb-1 block text-[11px] text-muted">Quyền lợi hiển thị</span>
                  <input
                    value={t.perks ?? ''}
                    onChange={(e) => updateTierRow(idx, { perks: e.target.value })}
                    placeholder="Mở khóa voucher..."
                    className="h-9 w-full rounded-lg bg-card px-2.5 text-[12px] outline-none focus:ring-2 focus:ring-ink"
                  />
                </label>
                <div className="flex justify-end md:col-span-1">
                  <button
                    type="button"
                    disabled={tiers.length <= 1}
                    onClick={() => setTiers((prev) => prev.filter((_, i) => i !== idx))}
                    className="flex size-9 items-center justify-center rounded-lg bg-card text-muted hover:text-urgent disabled:opacity-40"
                    title="Xóa mốc"
                  >
                    <Trash2 size={15} {...ic} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* TAB 3: VOUCHER VERIFICATION COUNTER */}
      {tab === TABS[2] && (
        <div className="space-y-4">
          <section className="rounded-card bg-card p-5 shadow-card">
            <h2 className="flex items-center gap-2 text-[16px] font-bold">
              <ShieldCheck size={18} {...ic} />
              Tra cứu & Xác nhận mã phần thưởng tại quầy
            </h2>
            <p className="mt-1 text-[12px] text-muted">
              Nhập mã <strong className="text-ink">DN-RWD-XXXXXX</strong> công dân xuất trình để đối soát và xác nhận đã trao quà / sử dụng.
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <input
                value={lookupCode}
                onChange={(e) => setLookupCode(e.target.value.toUpperCase())}
                onKeyDown={(e) => e.key === 'Enter' && void handleLookup()}
                placeholder="DN-RWD-XXXXXX"
                className="h-10 w-full max-w-[320px] rounded-full bg-surface px-4 text-[14px] font-semibold tracking-wider uppercase outline-none focus:ring-2 focus:ring-ink"
              />
              <Button icon={Search} loading={lookingUp} onClick={() => void handleLookup()}>
                Tra cứu mã
              </Button>
            </div>

            {lookupResult && (
              <div className="mt-4 flex flex-col gap-4 rounded-card border border-black/10 bg-surface p-4 md:flex-row md:items-center md:justify-between">
                <div className="flex items-center gap-4">
                  <VoucherQRCode code={lookupResult.voucher_code} size={84} className="shrink-0 rounded-xl bg-white p-1.5" />
                  <div>
                    <p className="text-[12px] font-bold text-ink tabular-nums">{lookupResult.voucher_code}</p>
                    <p className="text-[15px] font-bold">{lookupResult.reward_name}</p>
                    <p className="text-[12px] text-muted">
                      Công dân: <strong className="text-ink">{lookupResult.citizen_name || 'N/A'}</strong> · HSD: {formatDateVi(lookupResult.expires_at)}
                    </p>
                    <p className="mt-1 text-[12px] font-semibold">
                      Trạng thái:{' '}
                      <span
                        className={cn(
                          lookupResult.status === 'ISSUED'
                            ? 'text-done'
                            : lookupResult.status === 'EXPIRED'
                              ? 'text-urgent'
                              : 'text-muted',
                        )}
                      >
                        {lookupResult.status === 'ISSUED'
                          ? 'Hợp lệ — Sẵn sàng sử dụng'
                          : lookupResult.status === 'USED'
                            ? 'Đã sử dụng'
                            : 'Đã hết hạn'}
                      </span>
                    </p>
                  </div>
                </div>
                {lookupResult.status === 'ISSUED' && (
                  <div className="flex flex-col gap-2 md:w-[260px]">
                    <input
                      value={lookupNote}
                      onChange={(e) => setLookupNote(e.target.value)}
                      placeholder="Ghi chú (quầy / số CCCD...)"
                      className="h-9 rounded-tile bg-card px-3 text-[12px] outline-none focus:ring-2 focus:ring-ink"
                    />
                    <Button
                      icon={CheckCircle2}
                      loading={verifyingId === lookupResult.id}
                      onClick={() => void handleVerifyUse(lookupResult.id, lookupNote)}
                    >
                      Xác nhận đã trao / Đã dùng
                    </Button>
                  </div>
                )}
              </div>
            )}
          </section>

          <section className="overflow-hidden rounded-card bg-card shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-surface px-5 py-3.5">
              <h3 className="flex items-center gap-2 text-[15px] font-semibold">
                <Ticket size={16} {...ic} />
                Lịch sử đổi quà công dân ({redemptions.length})
              </h3>
              <div className="flex gap-1">
                {STATUS_FILTERS.map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setRedStatusFilter(f.id)}
                    className={cn(
                      'h-7 rounded-full px-3 text-[11px] font-semibold transition',
                      redStatusFilter === f.id ? 'bg-ink text-white' : 'bg-surface text-muted hover:text-ink',
                    )}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>
            {redemptions.length === 0 ? (
              <div className="p-8 text-center text-[13px] text-muted">Chưa có lượt đổi quà nào.</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[680px] text-left text-[13px]">
                  <thead className="bg-surface text-[11px] text-muted">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Mã voucher</th>
                      <th className="px-4 py-2.5 font-medium">Công dân</th>
                      <th className="px-4 py-2.5 font-medium">Phần thưởng</th>
                      <th className="px-4 py-2.5 font-medium">HSD</th>
                      <th className="px-4 py-2.5 font-medium">Trạng thái</th>
                      <th className="px-4 py-2.5 text-right font-medium">Thao tác</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface">
                    {redemptions.map((r) => (
                      <tr key={r.id} className="hover:bg-surface/40">
                        <td className="px-4 py-3 font-bold tabular-nums">{r.voucher_code}</td>
                        <td className="px-4 py-3">{r.citizen_name || 'N/A'}</td>
                        <td className="px-4 py-3">
                          <p className="font-medium">{r.reward_name}</p>
                          <p className="text-[11px] text-muted">-{r.points_cost} điểm</p>
                        </td>
                        <td className="px-4 py-3 text-muted">{formatDateVi(r.expires_at)}</td>
                        <td className="px-4 py-3">
                          <span
                            className={cn(
                              'inline-flex h-6 items-center rounded-full px-2.5 text-[11px] font-semibold',
                              r.status === 'ISSUED'
                                ? 'bg-done/10 text-done'
                                : r.status === 'EXPIRED'
                                  ? 'bg-urgent/10 text-urgent'
                                  : 'bg-surface text-muted',
                            )}
                          >
                            {r.status === 'ISSUED' ? 'Sẵn sàng' : r.status === 'USED' ? 'Đã dùng' : 'Hết hạn'}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right">
                          {r.status === 'ISSUED' ? (
                            <Button
                              size="sm"
                              icon={CheckCircle2}
                              loading={verifyingId === r.id}
                              onClick={() => void handleVerifyUse(r.id)}
                            >
                              Xác nhận dùng
                            </Button>
                          ) : (
                            <span className="text-[11px] text-muted">{r.used_note || '—'}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </AdminShell>
  )
}
