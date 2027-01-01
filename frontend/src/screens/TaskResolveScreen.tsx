'use client'

import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  Check,
  CheckCircle2,
  Crosshair,
  MapPin,
  Package,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  TrafficCone,
  Wrench,
} from 'lucide-react'
import { Avatar, Button, ErrorState, IconChip, PillTab, StatusPill, Toast, cn, ic } from '../components/primitives'
import { EvidenceUploadCard, InputField, MetricBentoCard, Timeline } from '../components/data'
import { TechnicianNav } from '../components/nav'
import { getTask, loadTechAudit, plan, useMedia } from './technicianData'
import {
  distanceM,
  getTicket,
  hydrateTicketDetail,
  isInitialBackendSyncDone,
  shortHash,
  upsertBackendIncident,
  useTicketVersion,
} from '../data/tickets'
import { apiGetMe, apiUpdateIncidentStatus, apiUpdateShift, getStoredUser } from '../lib/backend-api'

type Photo = 'empty' | 'done'
const STEPS = ['Ảnh', 'Biên bản', 'Gửi']
const ALLOWED_IMAGE_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])
const MAX_IMAGE_BYTES = 10 * 1024 * 1024
const GPS_THRESHOLD_M = 150
const chipBase = 'inline-flex h-6 items-center gap-1 rounded-full px-3 text-[12px] font-semibold text-white'

export default function TaskResolveScreen({ id }: { id: string }) {
  useTicketVersion()
  const desktop = useMedia('(min-width: 768px)')
  const task = getTask(id)
  const tk = getTicket(id)
  const syncDone = isInitialBackendSyncDone()
  const hash = task ? shortHash(task.hash) : ''
  const p = task ? plan[task.kind] : plan.road
  const userName = getStoredUser()?.full_name || 'Kỹ thuật viên'

  const [photo, setPhoto] = useState<Photo>('empty')
  const [techCoords, setTechCoords] = useState<{ lat: number; lng: number } | null>(null)
  const [gpsStatus, setGpsStatus] = useState<'idle' | 'locating' | 'ok' | 'denied'>('idle')
  const [step, setStep] = useState(0)
  const [measure, setMeasure] = useState(() => {
    const audit = loadTechAudit(id, task?.aiSteps ?? p.steps, task?.aiMaterials ?? p.materials)
    return audit.steps.map((s) => s.text.trim()).filter(Boolean).join('; ')
  })
  const [material, setMaterial] = useState(() => {
    const audit = loadTechAudit(id, task?.aiSteps ?? p.steps, task?.aiMaterials ?? p.materials)
    const checked = audit.materials.filter((m) => m.checked && m.text.trim()).map((m) => m.text.trim())
    const list = checked.length > 0 ? checked : audit.materials.map((m) => m.text.trim()).filter(Boolean)
    return list.join(', ')
  })
  const userEditedResolveRef = useRef(false)
  const [hydratedVer, setHydratedVer] = useState(0)
  const [note, setNote] = useState('Đã hoàn tất khắc phục và mở lại lưu thông')
  const [sending, setSending] = useState(false)
  const [onShift, setOnShift] = useState(() => Boolean(getStoredUser()?.is_on_shift))
  const [shiftBusy, setShiftBusy] = useState(false)
  const [sent, setSent] = useState(false)
  const [copied, setCopied] = useState(false)
  const [proofFile, setProofFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | undefined>(undefined)
  const [nowMs, setNowMs] = useState(() => Date.now())
  const [toast, setToast] = useState<null | { kind: 'success' | 'error' | 'info'; text: string }>(null)
  const camRef = useRef<HTMLInputElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const previewUrlRef = useRef<string | undefined>(undefined)

  useEffect(() => {
    const t = window.setInterval(() => setNowMs(Date.now()), 30_000)
    return () => window.clearInterval(t)
  }, [])

  useEffect(() => {
    let active = true
    apiGetMe()
      .then((me) => {
        if (active) setOnShift(Boolean(me.is_on_shift))
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    previewUrlRef.current = previewUrl
  }, [previewUrl])

  useEffect(() => {
    return () => {
      if (previewUrlRef.current && previewUrlRef.current.startsWith('blob:')) {
        URL.revokeObjectURL(previewUrlRef.current)
      }
    }
  }, [])

  const showToast = (kind: 'success' | 'error' | 'info', text: string) => {
    setToast({ kind, text })
    window.setTimeout(() => setToast(null), 3200)
  }

  const requestGps = () => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      setGpsStatus('denied')
      showToast('error', 'Trình duyệt không hỗ trợ định vị GPS.')
      return
    }
    setGpsStatus('locating')
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setTechCoords({
          lat: +pos.coords.latitude.toFixed(6),
          lng: +pos.coords.longitude.toFixed(6),
        })
        setGpsStatus('ok')
      },
      () => {
        setGpsStatus('denied')
        showToast('error', 'Chưa lấy được GPS. Hãy cấp quyền vị trí để gửi nghiệm thu.')
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 10000 },
    )
  }

  useEffect(() => {
    let active = true
    void hydrateTicketDetail(id).then((hydrated) => {
      if (!active || !hydrated || userEditedResolveRef.current) return
      const tp = plan[hydrated.kind]
      const audit = loadTechAudit(id, hydrated.aiSteps ?? tp.steps, hydrated.aiMaterials ?? tp.materials)
      const nextMeasure = audit.steps.map((s) => s.text.trim()).filter(Boolean).join('; ')
      const checked = audit.materials.filter((m) => m.checked && m.text.trim()).map((m) => m.text.trim())
      const nextMaterial = (checked.length > 0 ? checked : audit.materials.map((m) => m.text.trim()).filter(Boolean)).join(', ')
      if (nextMeasure) setMeasure(nextMeasure)
      if (nextMaterial) setMaterial(nextMaterial)
      setHydratedVer((v) => v + 1)
    })
    return () => {
      active = false
    }
  }, [id])

  const back = () => {
    window.location.href = `/technician/tasks/${id}`
  }

  if (!task && !syncDone) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-page p-4">
        <div className="size-10 animate-spin rounded-full border-4 border-surface border-t-ink" />
      </div>
    )
  }

  if (!task) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-page p-4">
        <div className="rounded-card bg-card p-8 text-center shadow-card">
          <ErrorState text="Không tìm thấy nhiệm vụ" />
          <Button onClick={() => { window.location.href = '/technician/tasks' }}>Về danh sách</Button>
        </div>
      </div>
    )
  }

  const meters = techCoords ? Math.round(distanceM(task.gps, techCoords)) : null
  const gpsOk = meters !== null && meters < GPS_THRESHOLD_M
  const photoReady = photo === 'done' && Boolean(proofFile)
  const formReady = measure.trim() !== '' && material.trim() !== ''
  const ready = photoReady && techCoords !== null && formReady && onShift

  const enableShiftNow = async () => {
    if (shiftBusy) return
    setShiftBusy(true)
    try {
      const updated = await apiUpdateShift(true)
      setOnShift(Boolean(updated.is_on_shift))
      showToast('success', 'Đã bật ca trực. Bạn có thể gửi biên bản nghiệm thu.')
    } catch (err) {
      showToast('error', err instanceof Error ? err.message : 'Không thể bật ca trực lúc này.')
    } finally {
      setShiftBusy(false)
    }
  }

  const elapsedMinutes = Math.max(
    1,
    Math.round(((tk?.at.RESOLVED ?? nowMs) - (tk?.at.IN_PROGRESS ?? tk?.submittedAt ?? nowMs)) / 60000),
  )

  const onFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    if (!ALLOWED_IMAGE_TYPES.has(f.type)) {
      showToast('error', 'Chỉ hỗ trợ ảnh định dạng JPG, PNG hoặc WEBP.')
      return
    }
    if (f.size > MAX_IMAGE_BYTES) {
      showToast('error', 'Dung lượng ảnh tối đa là 10 MB.')
      return
    }
    setProofFile(f)
    setPreviewUrl((prev) => {
      if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev)
      return URL.createObjectURL(f)
    })
    setPhoto('done')
    requestGps()
  }

  const submit = async () => {
    if (!proofFile || !techCoords || sending) return
    setSending(true)
    try {
      const updated = await apiUpdateIncidentStatus(task.id, {
        to_status: 'RESOLVED',
        note: `${measure.trim()}. Vật tư: ${material.trim()}. ${note.trim()}`.trim(),
        proof_latitude: techCoords.lat,
        proof_longitude: techCoords.lng,
        proof_image: proofFile,
      })
      upsertBackendIncident(updated)
      setSent(true)
      showToast('success', 'Đã gửi biên bản nghiệm thu thành công')
    } catch (err) {
      showToast(
        'error',
        err instanceof Error ? err.message : 'Không thể gửi biên bản nghiệm thu lúc này.',
      )
    } finally {
      setSending(false)
    }
  }

  const gpsChip =
    gpsStatus === 'locating' ? (
      <span className={cn(chipBase, 'bg-ink')}>
        <Crosshair size={12} {...ic} className="animate-spin" />
        Đang lấy GPS…
      </span>
    ) : meters !== null ? (
      <span className={cn(chipBase, 'animate-rise', gpsOk ? 'bg-done' : 'bg-high')}>
        <MapPin size={12} {...ic} />
        {gpsOk ? `GPS: ${meters}m Đạt` : `GPS: ${meters}m (lệch > ${GPS_THRESHOLD_M}m)`}
      </span>
    ) : photoReady ? (
      <span className={cn(chipBase, 'bg-urgent')}>
        <MapPin size={12} {...ic} />
        Chưa có GPS thực tế
      </span>
    ) : null

  const ndChip = photoReady && (
    <span className={cn(chipBase, 'animate-rise bg-ink')}>
      <ShieldCheck size={12} {...ic} />
      Che mờ NĐ13 tự động
    </span>
  )

  const sign = (
    <div className="flex items-center gap-2 text-[12px] text-muted">
      <Avatar name={userName} size={24} />
      <span className="min-w-0 truncate">
        {userName} · SHA256 <span className="font-semibold text-ink tabular-nums">{hash || '…'}</span>
      </span>
    </div>
  )

  const activeImageUrl = previewUrl ?? tk?.afterImageUrl ?? tk?.imageUrl

  const photoBlock = (
    <section className="animate-rise rounded-card bg-card p-2 shadow-card">
      <EvidenceUploadCard
        height={desktop ? 400 : 260}
        state={photo}
        imageUrl={activeImageUrl}
        onCapture={() => camRef.current?.click()}
        onChoose={() => fileRef.current?.click()}
      />
      <div className="flex min-h-[48px] flex-wrap items-center justify-between gap-2 px-3 py-2">
        <div className="flex flex-wrap gap-2">
          {gpsChip}
          {!desktop && ndChip}
        </div>
        <div className="flex gap-2">
          {photoReady && (
            <Button size="sm" variant="subtle" icon={Crosshair} loading={gpsStatus === 'locating'} onClick={requestGps}>
              Lấy lại GPS
            </Button>
          )}
          {photoReady && (
            <Button size="sm" variant="subtle" icon={RotateCcw} onClick={() => { setPhoto('empty'); setProofFile(null) }}>
              Chụp lại
            </Button>
          )}
        </div>
      </div>
    </section>
  )

  const formBlock = (
    <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '80ms' }}>
      <div className="grid gap-4">
        <InputField
          key={`measure-${hydratedVer}`}
          kind="textarea"
          height={88}
          label="Biện pháp"
          placeholder="Nhập biện pháp xử lý thực tế"
          value={measure}
          onChange={(v) => {
            userEditedResolveRef.current = true
            setMeasure(v)
          }}
        />
        <InputField
          key={`material-${hydratedVer}`}
          label="Vật tư"
          placeholder="Nhập vật tư đã sử dụng"
          value={material}
          onChange={(v) => {
            userEditedResolveRef.current = true
            setMaterial(v)
          }}
          error={material.trim() === '' ? 'Chưa nhập vật tư' : undefined}
        />
        <InputField label="Ghi chú lưu thông" placeholder="Ghi chú lưu thông" value={note} onChange={setNote} />
      </div>
      <div className="mt-4">{sign}</div>
    </section>
  )

  const sendButton = (
    <Button size="lg" loading={sending} disabled={!ready || sending} onClick={() => void submit()}>
      Gửi biên bản
    </Button>
  )

  const review = (
    <section className="animate-rise rounded-card bg-card p-4 shadow-card">
      <div className="mb-4 flex items-center gap-3">
        <div className="size-20 shrink-0 overflow-hidden rounded-tile bg-surface">
          {activeImageUrl && <img src={activeImageUrl} alt="Ảnh nghiệm thu" className="size-full object-cover" />}
        </div>
        <div className="flex flex-wrap gap-2">{gpsChip}{ndChip}</div>
      </div>
      <div className="space-y-3 text-[14px]">
        {[[Wrench, measure], [Package, material], [TrafficCone, note]].map(([I, v], i) => {
          const Ic = I as typeof Wrench
          return (
            <div key={i} className="flex items-center gap-3">
              <IconChip icon={Ic} size={32} />
              <span className="truncate">{v as string}</span>
            </div>
          )
        })}
      </div>
      <div className="mt-4">{sign}</div>
    </section>
  )

  const successBody = (
    <div className="grid w-full gap-4 md:grid-cols-5">
      <section
        className="animate-rise relative flex flex-col justify-between gap-10 overflow-hidden rounded-card p-6 text-white shadow-card md:col-span-3 md:min-h-[360px] md:p-8"
        style={{ background: 'radial-gradient(100% 120% at 100% 0%, rgba(229,37,27,0.55) 0%, rgba(229,37,27,0) 60%), #111111' }}
      >
        <div className="flex items-center justify-between">
          <span className="flex size-12 animate-bounce items-center justify-center rounded-tile bg-done">
            <CheckCircle2 size={24} {...ic} />
          </span>
          <StatusPill level="done" />
        </div>
        <div>
          <h1 className="text-[24px] font-bold">Đã gửi biên bản</h1>
          <p className="mt-1 text-[12px] text-white/60">Chờ điều phối viên nghiệm thu</p>
          <p className="mt-6 text-[32px] leading-none font-bold tabular-nums md:text-[40px]">{task.id}</p>
          <div className="mt-6 flex flex-wrap gap-2">
            <Button variant="subtle" icon={Check} onClick={() => { navigator.clipboard?.writeText(task.id); setCopied(true) }}>
              {copied ? 'Đã chép' : 'Chép mã'}
            </Button>
            <Button variant="subtle" onClick={() => { window.location.href = '/technician/tasks' }}>
              Về danh sách
            </Button>
          </div>
        </div>
      </section>
      <div className="grid gap-4 md:col-span-2">
        <MetricBentoCard title="Sai lệch GPS" value={meters ?? 0} suffix=" m" icon={MapPin} tone={gpsOk ? 'done' : 'high'} />
        <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6" style={{ animationDelay: '120ms' }}>
          <h2 className="mb-4 text-[16px] font-semibold">Vòng đời</h2>
          <Timeline
            current={2}
            steps={[
              { label: 'Đang xử lý', time: task.startedAt ?? '--:--' },
              { label: 'Đã xử lý', time: 'Vừa xong' },
              { label: 'Đã xác nhận', time: '--:--' },
            ]}
          />
          <div className="mt-4">{sign}</div>
        </section>
      </div>
    </div>
  )

  const nextDisabled = step === 0 ? !(photoReady && techCoords !== null) : step === 1 ? !formReady : !ready

  return (
    <div className="min-h-screen bg-page pb-32 md:pb-4">
      {toast && (
        <div className="fixed top-6 left-1/2 z-50 -translate-x-1/2 animate-rise">
          <Toast kind={toast.kind} text={toast.text} />
        </div>
      )}
      <input ref={camRef} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" hidden onChange={onFile} />
      <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={onFile} />
      <div className="mx-auto flex w-full max-w-[1440px] gap-4 p-4">
        <div className="hidden shrink-0 md:block"><TechnicianNav mode="rail" /></div>
        <div className="min-w-0 flex-1">
          <header className="animate-rise mb-4 flex items-center gap-3">
            <Button variant="subtle" icon={ArrowLeft} onClick={back} />
            <div className="min-w-0 flex-1">
              <h1 className="text-[24px] font-bold">Nghiệm thu</h1>
              <p className="mt-1 truncate text-[12px] text-muted">{task.id} · {task.address}</p>
            </div>
            <StatusPill level={sent ? 'done' : task.level} />
          </header>

          {!onShift && !sent && (
            <div className="mb-4 flex animate-rise flex-wrap items-center justify-between gap-3 rounded-card bg-high/15 px-4 py-3 text-ink shadow-card ring-1 ring-high/40">
              <span className="text-[13px] font-semibold">
                Bạn đang ở trạng thái nghỉ ca — bật ca trực để gửi biên bản nghiệm thu.
              </span>
              <Button size="sm" loading={shiftBusy} disabled={shiftBusy} onClick={() => void enableShiftNow()}>
                Bật ca trực ngay
              </Button>
            </div>
          )}

          {sent ? (
            successBody
          ) : desktop ? (
            <div className="flex gap-4">
              <div className="min-w-0 flex-1">{photoBlock}</div>
              <div className="flex w-[520px] shrink-0 flex-col gap-4">
                <div className="grid grid-cols-2 gap-4">
                  <MetricBentoCard compact dark title="Sai lệch GPS" value={meters ?? 0} suffix={meters !== null ? ' m' : ''} icon={MapPin} />
                  <MetricBentoCard compact title="Thời gian xử lý" value={elapsedMinutes} suffix=" phút" icon={Sparkles} caption="Từ khi nhận việc" />
                </div>
                {formBlock}
                <div className="[&>button]:w-full">{sendButton}</div>
              </div>
            </div>
          ) : (
            <>
              <div className="mb-4">
                <PillTab
                  tone="ink"
                  items={STEPS}
                  value={STEPS[step]}
                  onChange={(v) => {
                    const i = STEPS.indexOf(v)
                    if (i <= step) setStep(i)
                  }}
                />
              </div>
              <div key={step}>{step === 0 ? photoBlock : step === 1 ? formBlock : review}</div>
            </>
          )}
        </div>
      </div>

      {!desktop && !sent && (
        <div className="fixed inset-x-0 bottom-0 z-40 flex justify-center bg-gradient-to-t from-page via-page/90 to-transparent p-4 pt-8">
          <div className="flex w-full max-w-[560px] gap-3 [&>button]:flex-1">
            {step > 0 && <Button size="lg" variant="subtle" onClick={() => setStep(step - 1)}>Quay lại</Button>}
            {step < 2 ? (
              <Button size="lg" disabled={nextDisabled} onClick={() => setStep(step + 1)}>Tiếp tục</Button>
            ) : (
              sendButton
            )}
          </div>
        </div>
      )}
    </div>
  )
}
