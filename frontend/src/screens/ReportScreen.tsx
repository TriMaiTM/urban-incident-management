'use client'

import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronUp,
  Clock,
  Construction,
  Droplets,
  Lightbulb,
  RefreshCw,
  Search,
  Send,
  Sparkles,
  Trash2,
  TreeDeciduous,
  Users,
  Wrench,
} from 'lucide-react'
import {
  Button,
  IconChip,
  Skeleton,
  StatusPill,
  Toast,
  cn,
  ic,
  type Level,
} from '../components/primitives'
import {
  EvidenceUploadCard,
  IncidentListItem,
  InputField,
  MapBentoViewport,
  MetricBentoCard,
  Timeline,
} from '../components/data'
import { CitizenTabBar, TopPillNav } from '../components/nav'
import {
  ZONES_UPDATED_EVENT,
  ensureLiveZonesLoaded,
  fallbackStreetAddress,
  findDistrictAtLngLat,
  lngLatToXY,
  requestBrowserGpsInDaNang,
  reverseGeocodeDaNang,
  xyToLngLat,
} from '../components/GoongBentoMap'
import { agoText, upsertBackendIncident, type Kind } from '../data/tickets'
import {
  apiAnalyzeImage,
  apiCreateIncident,
  apiGetNearbyIncidents,
  apiValidateLocation,
  apiVoteDuplicate,
  getStoredUser,
  type ApiNearbyItem,
} from '../lib/backend-api'

type Photo = 'empty' | 'scanning' | 'done'
type Pt = { x: number; y: number; lng?: number; lat?: number }

const TYPES = ['Đường', 'Ngập úng', 'Cây đổ', 'Rác', 'Đèn', 'Khác']
const kindOf: Record<string, Kind> = {
  'Đường': 'road',
  'Ngập úng': 'flood',
  'Cây đổ': 'tree',
  'Rác': 'trash',
  'Đèn': 'light',
  'Khác': 'road',
}
const categoryToKind = (cat: string | null): Kind => {
  const c = (cat ?? '').toUpperCase()
  if (c === 'FLOODING') return 'flood'
  if (c === 'FALLEN_TREE') return 'tree'
  if (c === 'GARBAGE') return 'trash'
  if (c === 'STREETLIGHT') return 'light'
  return 'road'
}
const apiPrioToLevel = (p: string): Level => {
  const u = p.toUpperCase()
  if (u === 'EMERGENCY' || u === 'URGENT' || u === 'CRITICAL') return 'urgent'
  if (u === 'HIGH') return 'high'
  if (u === 'LOW') return 'low'
  return 'normal'
}

const LEVELS: { label: string; level: Level; hours: number }[] = [
  { label: 'Khẩn cấp', level: 'urgent', hours: 4 },
  { label: 'Cao', level: 'high', hours: 12 },
  { label: 'Trung bình', level: 'normal', hours: 24 },
  { label: 'Thấp', level: 'low', hours: 48 },
]

const ALLOWED_IMAGE_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])
const MAX_IMAGE_BYTES = 10 * 1024 * 1024

type GeocodeSuggestion = {
  display_name: string
  lat: number
  lon: number
}

async function forwardGeocodeDaNang(query: string): Promise<GeocodeSuggestion[]> {
  const trimmed = query.trim()
  if (trimmed.length < 3) return []
  const url =
    `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&countrycodes=vn` +
    `&viewbox=107.8,16.3,108.4,15.9&bounded=1&accept-language=vi&q=${encodeURIComponent(trimmed + ', Đà Nẵng')}`
  const res = await fetch(url, { headers: { Accept: 'application/json' } })
  if (!res.ok) return []
  const rows = (await res.json()) as Array<{ display_name?: string; lat?: string; lon?: string }>
  return rows
    .map((r) => ({
      display_name: r.display_name ?? '',
      lat: Number(r.lat),
      lon: Number(r.lon),
    }))
    .filter((r) => r.display_name && Number.isFinite(r.lat) && Number.isFinite(r.lon))
}

function resolveSyncAddress(p: Pt): { address: string | null; district: string | null } {
  const [lng, lat] =
    p.lng !== undefined && p.lat !== undefined ? [p.lng, p.lat] : xyToLngLat(p.x, p.y)
  const dist = findDistrictAtLngLat(lng, lat)
  if (!dist || !dist.on) return { address: null, district: null }
  return {
    address: fallbackStreetAddress(lng, lat, dist.name),
    district: dist.name,
  }
}

function ScreenFrame({ title, sub, children }: { title: string; sub: string; children: ReactNode }) {
  return (
    <div className="min-h-screen bg-page pb-32 md:pb-6">
      <div className="mx-auto w-full max-w-[1440px] p-4 md:px-6 md:py-4">
        <div className="hidden md:block"><TopPillNav active={1} /></div>
        <header className="animate-rise mt-2 mb-4 md:mt-4">
          <h1 className="text-[24px] font-bold">{title}</h1>
          <p className="mt-1 text-[12px] text-muted">{sub}</p>
        </header>
        {children}
      </div>
      <div className="fixed inset-x-0 bottom-0 flex justify-center p-4 md:hidden">
        <CitizenTabBar />
      </div>
    </div>
  )
}

const typeIcon: Record<string, typeof Wrench> = {
  'Đường': Construction,
  'Ngập úng': Droplets,
  'Cây đổ': TreeDeciduous,
  'Rác': Trash2,
  'Đèn': Lightbulb,
  'Khác': Wrench,
}
const unitOf: Record<string, string> = {
  'Đường': 'Cầu đường',
  'Ngập úng': 'Thoát nước',
  'Cây đổ': 'Cây xanh',
  'Rác': 'Môi trường',
  'Đèn': 'Chiếu sáng',
  'Khác': 'Cơ động',
}

function useMedia(q: string) {
  const [m, setM] = useState(() => (typeof window !== 'undefined' ? window.matchMedia(q).matches : false))
  useEffect(() => {
    const mq = window.matchMedia(q)
    const f = () => setM(mq.matches)
    mq.addEventListener('change', f)
    return () => mq.removeEventListener('change', f)
  }, [q])
  return m
}

function AiSuggestCard({
  photo,
  analyzing,
  type,
  level,
  address,
  hazard,
  aiError,
  onType,
  onLevel,
  onReanalyze,
}: {
  photo: Photo
  analyzing: boolean
  type: string
  level: (typeof LEVELS)[number]
  address: string
  hazard: string | null
  aiError: string | null
  onType: () => void
  onLevel: () => void
  onReanalyze: () => void
}) {
  const TI = typeIcon[type]
  const chip =
    'flex items-center gap-2 rounded-full bg-white/10 p-1 pr-3.5 text-[13px] font-semibold text-white transition hover:bg-white/20'
  const showScanning = photo === 'scanning' || (photo === 'done' && analyzing)
  return (
    <section
      className="animate-rise relative shrink-0 overflow-hidden rounded-card p-3.5 text-white shadow-card transition hover:-translate-y-0.5 md:p-4"
      style={{
        background:
          'radial-gradient(120% 140% at 100% 100%, rgba(229,37,27,0.6) 0%, rgba(229,37,27,0) 60%), #111111',
      }}
    >
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <h2 className="text-[15px] font-semibold">AI gợi ý</h2>
        <div className="flex items-center gap-1.5">
          {photo === 'done' && !analyzing && (
            <button
              type="button"
              onClick={onReanalyze}
              className="inline-flex h-7 items-center gap-1 rounded-full bg-white/15 px-2.5 text-[11px] font-semibold text-white transition hover:bg-white/25"
            >
              <RefreshCw size={12} {...ic} />
              Phân tích lại AI
            </button>
          )}
          <IconChip icon={Sparkles} size={32} />
        </div>
      </div>
      {photo === 'empty' && (
        <div className="flex flex-wrap gap-1.5 opacity-40">
          <span className={chip}><IconChip icon={Droplets} size={32} />Ngập úng</span>
          <StatusPill level="high" />
          <span className={chip}><IconChip icon={Users} size={32} />Đội thoát nước</span>
        </div>
      )}
      {showScanning && (
        <div className="flex flex-wrap gap-2">
          <Skeleton dark className="h-8 w-28 rounded-full" />
          <Skeleton dark className="h-8 w-20 rounded-full" />
          <Skeleton dark className="h-8 w-36 rounded-full" />
        </div>
      )}
      {photo === 'done' && !analyzing && (
        <div className="animate-rise space-y-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <button type="button" onClick={onType} title="Đổi loại" className={chip}>
              <IconChip icon={TI} tone="neutral" size={32} />
              {type}
            </button>
            <button type="button" onClick={onLevel} title="Đổi mức" className="transition active:scale-95">
              <StatusPill level={level.level} />
            </button>
            <span className={chip}>
              <IconChip icon={Users} size={32} />
              Đội {unitOf[type]}
            </span>
          </div>
          {hazard && <p className="text-[11px] leading-snug text-amber-300">Cảnh báo: {hazard}</p>}
          {aiError && (
            <p className="text-[11px] leading-snug text-amber-300">
              AI tạm gián đoạn ({aiError}) — bạn có thể chọn lại loại/mức hoặc bấm &quot;Phân tích lại AI&quot;.
            </p>
          )}
          <p className="flex items-center gap-1 truncate text-[12px] text-white/70">
            <Clock size={13} {...ic} />
            {level.hours} giờ · {address || 'Đang xác định địa chỉ…'}
          </p>
        </div>
      )}
    </section>
  )
}

function DuplicateAlert({
  item,
  timeText,
  joining,
  onJoin,
  onNew,
}: {
  item: ApiNearbyItem
  timeText: string
  joining: boolean
  onJoin: () => void
  onNew: () => void
}) {
  return (
    <section className="animate-rise rounded-card bg-card p-4 shadow-card ring-1 ring-high">
      <div className="mb-3 flex items-center gap-3">
        <IconChip icon={AlertTriangle} tone="high" />
        <h2 className="text-[16px] font-semibold">Trùng lặp {Math.round(item.distance_meters)}m</h2>
      </div>
      <IncidentListItem
        kind={categoryToKind(item.category_code)}
        title={item.title}
        address={item.ticket_code}
        time={timeText}
        level={apiPrioToLevel(item.priority)}
      />
      <div className="mt-3 flex gap-2">
        <Button icon={Users} loading={joining} disabled={joining} onClick={onJoin}>
          Tôi cũng gặp
        </Button>
        <Button variant="subtle" disabled={joining} onClick={onNew}>
          Gửi mới
        </Button>
      </div>
    </section>
  )
}

export default function ReportScreen() {
  const desktop = useMedia('(min-width: 768px)')
  const [photo, setPhoto] = useState<Photo>('empty')
  const [type, setType] = useState('Ngập úng')
  const [levelLabel, setLevelLabel] = useState('Cao')
  const [pin, setPin] = useState<Pt | null>(null)
  const [liveAddress, setLiveAddress] = useState<string | null>(null)
  const [liveDistrict, setLiveDistrict] = useState<string | null>(null)
  const [isOutside, setIsOutside] = useState(false)
  const [outsideMessage, setOutsideMessage] = useState<string | null>(null)
  const [nearbyItems, setNearbyItems] = useState<ApiNearbyItem[]>([])
  const [nearbyFetchedAt, setNearbyFetchedAt] = useState(() => Date.now())
  const [dupHandled, setDupHandled] = useState(false)
  const [joiningDup, setJoiningDup] = useState(false)
  const [note, setNote] = useState('')
  const [phone, setPhone] = useState(() => getStoredUser()?.phone || '')
  const [sending, setSending] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [result, setResult] = useState<null | { code: string; merged: boolean; duplicateCount?: number }>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | undefined>(undefined)
  const [submitErr, setSubmitErr] = useState<string | null>(null)
  const [aiAnalyzing, setAiAnalyzing] = useState(false)
  const [aiHazard, setAiHazard] = useState<string | null>(null)
  const [aiError, setAiError] = useState<string | null>(null)
  const [searchText, setSearchText] = useState('')
  const [searchBusy, setSearchBusy] = useState(false)
  const [suggestions, setSuggestions] = useState<GeocodeSuggestion[]>([])
  const camRef = useRef<HTMLInputElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const userEditedNoteRef = useRef(false)
  const userPickedPinRef = useRef(false)
  const geocodeSeqRef = useRef(0)
  const previewUrlRef = useRef<string | undefined>(undefined)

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

  useEffect(() => {
    void ensureLiveZonesLoaded(true)
    const onFocus = () => {
      void ensureLiveZonesLoaded(true)
    }
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [])

  useEffect(() => {
    const onZonesChange = () => {
      if (pin) {
        const [lng, lat] =
          pin.lng !== undefined && pin.lat !== undefined
            ? [pin.lng, pin.lat]
            : xyToLngLat(pin.x, pin.y)
        void apiValidateLocation(lat, lng)
          .then((res) => {
            setIsOutside(!res.is_inside)
            setOutsideMessage(res.is_inside ? null : res.message)
          })
          .catch(() => {})
      }
    }
    window.addEventListener(ZONES_UPDATED_EVENT, onZonesChange)
    return () => window.removeEventListener(ZONES_UPDATED_EVENT, onZonesChange)
  }, [pin])

  const applyAiResult = (ai: {
    category_code: string
    priority: string
    summary_vi?: string
    hazard_warning?: string | null
    anonymized_preview_base64?: string | null
  }) => {
    const c = ai.category_code.toUpperCase()
    if (c === 'STREETLIGHT' || c.includes('LIGHT')) setType('Đèn')
    else if (c === 'FLOODING' || c.includes('FLOOD')) setType('Ngập úng')
    else if (c === 'FALLEN_TREE' || c.includes('TREE')) setType('Cây đổ')
    else if (c === 'GARBAGE' || c.includes('WASTE') || c.includes('TRASH')) setType('Rác')
    else if (c === 'OTHER') setType('Khác')
    else setType('Đường')
    const p = ai.priority.toUpperCase()
    if (p === 'URGENT' || p === 'EMERGENCY' || p === 'CRITICAL') setLevelLabel('Khẩn cấp')
    else if (p === 'HIGH') setLevelLabel('Cao')
    else if (p === 'LOW') setLevelLabel('Thấp')
    else setLevelLabel('Trung bình')
    setAiHazard(ai.hazard_warning?.trim() || null)
    setAiError(null)
    if (ai.anonymized_preview_base64) {
      setPreviewUrl((prev) => {
        if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev)
        return ai.anonymized_preview_base64 ?? prev
      })
    }
    if (ai.summary_vi?.trim() && !userEditedNoteRef.current) {
      setNote(ai.summary_vi.trim())
    }
  }

  const runAiAnalysis = (file: File, desc: string) => {
    setAiAnalyzing(true)
    setAiHazard(null)
    setAiError(null)
    apiAnalyzeImage(file, desc)
      .then(applyAiResult)
      .catch((err) => {
        setAiError(err instanceof Error ? err.message : 'Lỗi kết nối AI')
      })
      .finally(() => {
        setAiAnalyzing(false)
      })
  }

  const applyPinAndGeocode = (nextPin: Pt) => {
    setPin(nextPin)
    setDupHandled(false)
    setNearbyItems([])
    setSuggestions([])
    const [lng, lat] =
      nextPin.lng !== undefined && nextPin.lat !== undefined
        ? [nextPin.lng, nextPin.lat]
        : xyToLngLat(nextPin.x, nextPin.y)
    const seq = ++geocodeSeqRef.current
    const sync = resolveSyncAddress(nextPin)
    setLiveAddress('Đang xác định địa chỉ…')
    setLiveDistrict(sync.district)

    // Real PostGIS geofence validation + 50m nearby duplicate check
    void apiValidateLocation(lat, lng)
      .then((res) => {
        if (seq !== geocodeSeqRef.current) return
        if (!res.is_inside) {
          setIsOutside(true)
          setOutsideMessage(res.message || 'Ngoài ranh giới Đà Nẵng hoặc vùng đang tạm dừng')
          setLiveAddress(null)
          setLiveDistrict(null)
          setNearbyItems([])
          return
        }
        setIsOutside(false)
        setOutsideMessage(null)
        if (res.zone_name) setLiveDistrict(res.zone_name)
        void apiGetNearbyIncidents(lat, lng, 50)
          .then((nearRes) => {
            if (seq !== geocodeSeqRef.current) return
            setNearbyFetchedAt(Date.now())
            setNearbyItems(nearRes.items)
          })
          .catch(() => {})
      })
      .catch(() => {
        // Fallback to client-side polygon check only if validate API is unreachable
        if (seq !== geocodeSeqRef.current) return
        if (!sync.address) {
          setIsOutside(true)
          setOutsideMessage('Ngoài ranh giới Đà Nẵng hoặc vùng đang tạm dừng')
        } else {
          setIsOutside(false)
          setOutsideMessage(null)
        }
      })

    reverseGeocodeDaNang(lng, lat)
      .then((geo) => {
        if (seq !== geocodeSeqRef.current) return
        if (geo.address) {
          setLiveAddress(geo.address)
          setSearchText(geo.address)
        }
        if (geo.district) setLiveDistrict(geo.district)
      })
      .catch(() => {
        if (seq !== geocodeSeqRef.current) return
        if (sync.address) {
          setLiveAddress(sync.address)
          setSearchText(sync.address)
        }
      })
  }

  const startUpload = (file: File) => {
    if (photo === 'scanning') return
    if (!ALLOWED_IMAGE_TYPES.has(file.type)) {
      setSubmitErr('Chỉ hỗ trợ ảnh định dạng JPG, PNG hoặc WEBP.')
      return
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setSubmitErr('Dung lượng ảnh tối đa là 10 MB.')
      return
    }
    setSubmitErr(null)
    setSelectedFile(file)
    setPreviewUrl((prev) => {
      if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev)
      return URL.createObjectURL(file)
    })
    setPhoto('scanning')
    if (!userEditedNoteRef.current) {
      setNote('')
    }
    setPin(null)
    userPickedPinRef.current = false
    setLiveAddress(null)
    setNearbyItems([])
    setIsOutside(false)
    setOutsideMessage(null)
    setDupHandled(false)

    // Run AI analysis ONCE on upload (no re-uploading on every keystroke)
    runAiAnalysis(file, userEditedNoteRef.current ? note : '')
  }

  useEffect(() => {
    if (photo !== 'scanning') return
    let active = true
    const t = setTimeout(() => {
      requestBrowserGpsInDaNang().then((gps) => {
        if (!active) return
        setPhoto('done')
        if (!userPickedPinRef.current) {
          applyPinAndGeocode({ x: gps.x, y: gps.y, lng: gps.lng, lat: gps.lat })
        }
        setSheetOpen(true)
      })
    }, 900)
    return () => {
      active = false
      clearTimeout(t)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [photo])

  const handleAddressSearch = async () => {
    const q = searchText.trim()
    if (q.length < 3 || searchBusy) return
    setSearchBusy(true)
    try {
      const results = await forwardGeocodeDaNang(q)
      if (results.length === 1) {
        const hit = results[0]
        const xy = lngLatToXY(hit.lon, hit.lat)
        userPickedPinRef.current = true
        applyPinAndGeocode({ x: xy.x, y: xy.y, lng: hit.lon, lat: hit.lat })
        setSuggestions([])
      } else {
        setSuggestions(results)
      }
    } catch {
      setSuggestions([])
    } finally {
      setSearchBusy(false)
    }
  }

  const lv = LEVELS.find((l) => l.label === levelLabel)!
  const addr = liveAddress
  const outside = !!pin && isOutside
  const dup = !outside && !dupHandled && nearbyItems.length > 0 ? nearbyItems[0] : null
  const phoneBad = phone.length > 0 && !/^0\d{9}$/.test(phone.replace(/\s/g, ''))
  const ready = photo === 'done' && !!selectedFile && !!pin && !outside && /^0\d{9}$/.test(phone.replace(/\s/g, ''))

  const submit = async () => {
    if (!selectedFile || !pin) {
      setSubmitErr('Vui lòng tải ảnh hiện trường thực tế và chọn vị trí trước khi gửi.')
      return
    }
    setSending(true)
    setSubmitErr(null)
    const [lon, lat] =
      pin.lng !== undefined && pin.lat !== undefined
        ? [pin.lng, pin.lat]
        : xyToLngLat(pin.x, pin.y)
    const catCode =
      type === 'Ngập úng'
        ? 'FLOODING'
        : type === 'Cây đổ'
          ? 'FALLEN_TREE'
          : type === 'Đèn'
            ? 'STREETLIGHT'
            : type === 'Rác'
              ? 'GARBAGE'
              : type === 'Khác'
                ? 'OTHER'
                : 'ROAD_DAMAGE'
    const prio =
      lv.level === 'urgent'
        ? 'EMERGENCY'
        : lv.level === 'high'
          ? 'HIGH'
          : lv.level === 'low'
            ? 'LOW'
            : 'NORMAL'
    const distName = liveDistrict || addr?.split(',').pop()?.trim() || 'Hải Châu'
    const truncateWords = (text: string, maxLen: number): string => {
      if (text.length <= maxLen) return text
      const slice = text.slice(0, maxLen)
      const lastSpace = slice.lastIndexOf(' ')
      const clean = lastSpace > maxLen * 0.6 ? slice.slice(0, lastSpace) : slice
      return `${clean.trimEnd()}…`
    }
    try {
      const created = await apiCreateIncident({
        title: note.trim() ? `${type}: ${truncateWords(note.trim(), 90)}` : `${type} tại ${addr ?? 'Đà Nẵng'}`,
        description: note.trim() || `${type} tại ${addr ?? 'Đà Nẵng'}`,
        latitude: lat,
        longitude: lon,
        address_text: addr ?? 'Đà Nẵng',
        district: distName,
        category_code: catCode,
        priority: prio,
        citizen_contact: phone.replace(/\s/g, ''),
        image: selectedFile,
      })
      upsertBackendIncident(created)
      setSending(false)
      setResult({ code: created.ticket_code, merged: false })
    } catch (err) {
      setSending(false)
      setSubmitErr(err instanceof Error ? err.message : 'Không thể gửi phản ánh lên hệ thống.')
    }
  }

  const reset = () => {
    setPhoto('empty')
    setPin(null)
    userPickedPinRef.current = false
    setLiveAddress(null)
    setLiveDistrict(null)
    setSearchText('')
    setSuggestions([])
    setNearbyItems([])
    setIsOutside(false)
    setOutsideMessage(null)
    setDupHandled(false)
    setNote('')
    userEditedNoteRef.current = false
    userPickedPinRef.current = false
    setResult(null)
    setSheetOpen(false)
    setSelectedFile(null)
    setPreviewUrl((prev) => {
      if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev)
      return undefined
    })
    setSubmitErr(null)
  }

  const onFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (f) startUpload(f)
    e.target.value = ''
  }
  const cycleType = () => setType(TYPES[(TYPES.indexOf(type) + 1) % TYPES.length])
  const cycleLevel = () => setLevelLabel(LEVELS[(LEVELS.indexOf(lv) + 1) % LEVELS.length].label)

  const nearbyPins = nearbyItems.map((it) => {
    const xy = lngLatToXY(it.longitude, it.latitude)
    return {
      x: xy.x,
      y: xy.y,
      lat: it.latitude,
      lng: it.longitude,
      level: apiPrioToLevel(it.priority),
      title: it.title,
      address: it.ticket_code,
      time: agoText(new Date(it.created_at).getTime() || nearbyFetchedAt),
      kind: categoryToKind(it.category_code),
      code: it.ticket_code,
    }
  })

  if (result) {
    return (
      <ScreenFrame
        title={result.merged ? 'Đã ghi nhận' : 'Gửi thành công'}
        sub={result.merged ? 'Cộng thêm vào phiếu đã có' : 'Lưu mã để theo dõi'}
      >
        <ResultView
          code={result.code}
          merged={result.merged}
          duplicateCount={result.duplicateCount}
          type={type}
          level={lv.level}
          hours={lv.hours}
          address={addr ?? ''}
          pin={pin!}
          existing={nearbyPins}
          imageUrl={previewUrl}
          onReset={reset}
        />
      </ScreenFrame>
    )
  }

  const photoCard = (
    <section
      className="animate-rise shrink-0 rounded-card bg-card shadow-card transition hover:-translate-y-0.5"
      onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        const f = e.dataTransfer.files[0]
        if (f) startUpload(f)
      }}
    >
      <EvidenceUploadCard
        height={desktop ? 210 : 190}
        state={photo}
        imageUrl={previewUrl}
        dragging={dragging}
        onCapture={() => camRef.current?.click()}
        onChoose={() => fileRef.current?.click()}
      />
    </section>
  )

  const aiCard = (
    <AiSuggestCard
      photo={photo}
      analyzing={aiAnalyzing}
      type={type}
      level={lv}
      address={addr ?? ''}
      hazard={aiHazard}
      aiError={aiError}
      onType={cycleType}
      onLevel={cycleLevel}
      onReanalyze={() => {
        if (selectedFile && !aiAnalyzing) runAiAnalysis(selectedFile, note)
      }}
    />
  )

  const formCard = (
    <section className="animate-rise shrink-0 rounded-card bg-card p-4 shadow-card md:p-5" style={{ animationDelay: '120ms' }}>
      <div className="grid gap-3.5">
        <InputField
          kind="textarea"
          height={68}
          placeholder="Mô tả hiện trường"
          onChange={(val) => {
            userEditedNoteRef.current = val.trim().length > 0
            setNote(val)
          }}
          value={note}
        />
        <InputField
          kind="tel"
          placeholder="Số điện thoại liên hệ (09xx xxx xxx)"
          value={phone}
          onChange={setPhone}
          error={phoneBad ? 'Số điện thoại gồm 10 số, bắt đầu bằng 0' : undefined}
        />
        {submitErr && <p className="text-[12px] text-urgent">{submitErr}</p>}
        <Button variant="hero" size="lg" icon={Send} loading={sending} disabled={!ready} onClick={() => void submit()}>
          Gửi phản ánh
        </Button>
      </div>
    </section>
  )

  const dupAlert = dup && (
    <DuplicateAlert
      item={dup}
      timeText={agoText(new Date(dup.created_at).getTime() || nearbyFetchedAt)}
      joining={joiningDup}
      onJoin={async () => {
        setJoiningDup(true)
        setSubmitErr(null)
        try {
          const res = await apiVoteDuplicate(dup.ticket_code)
          setResult({ code: res.ticket_code, merged: true, duplicateCount: res.duplicate_count })
        } catch (err) {
          setSubmitErr(err instanceof Error ? err.message : 'Không thể ghi nhận trùng lặp lúc này.')
        } finally {
          setJoiningDup(false)
        }
      }}
      onNew={() => setDupHandled(true)}
    />
  )

  const mapOverlay = (
    <>
      <div className="pointer-events-none absolute inset-x-3 top-3 z-10 flex flex-col gap-1.5">
        <div className="pointer-events-auto flex items-center gap-2 md:w-[440px]">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void handleAddressSearch()
            }}
            className="min-w-0 flex-1 rounded-full shadow-card"
          >
            <InputField
              kind="search"
              placeholder="Tìm đường/địa điểm tại Đà Nẵng…"
              value={searchText}
              onChange={(v) => {
                setSearchText(v)
                if (!v.trim()) setSuggestions([])
              }}
            />
          </form>
          <Button size="md" variant="primary" icon={Search} loading={searchBusy} onClick={() => void handleAddressSearch()} />
        </div>
        {suggestions.length > 0 && (
          <div className="pointer-events-auto max-h-48 overflow-y-auto rounded-card bg-card p-1 shadow-card md:w-[440px]">
            {suggestions.map((s, idx) => (
              <button
                key={`${s.lat}-${s.lon}-${idx}`}
                type="button"
                onClick={() => {
                  const xy = lngLatToXY(s.lon, s.lat)
                  userPickedPinRef.current = true
                  applyPinAndGeocode({ x: xy.x, y: xy.y, lng: s.lon, lat: s.lat })
                  setSearchText(s.display_name)
                  setSuggestions([])
                }}
                className="block w-full truncate rounded-tile px-3 py-2 text-left text-[12px] text-ink transition hover:bg-surface"
              >
                {s.display_name}
              </button>
            ))}
          </div>
        )}
      </div>
      {outside && (
        <div className="absolute inset-x-3 bottom-3 z-10 flex justify-center md:bottom-4 md:justify-start">
          <Toast kind="error" text={outsideMessage || 'Ngoài ranh giới Đà Nẵng hoặc vùng đang tạm dừng'} />
        </div>
      )}
      {desktop && dupAlert && <div className="absolute bottom-4 left-4 z-10 w-[440px]">{dupAlert}</div>}
    </>
  )

  const mapNode = (
    <MapBentoViewport
      fill
      detailed
      controls="bottom"
      pins={nearbyPins}
      userPin={pin ? { ...pin, level: lv.level, bad: outside, radius: 50 } : undefined}
      onPick={(x, y, info) => {
        userPickedPinRef.current = true
        applyPinAndGeocode({ x, y, lng: info?.lng, lat: info?.lat })
      }}
    />
  )

  return (
    <div className="min-h-screen bg-page pb-28 md:h-dvh md:overflow-hidden md:pb-0">
      <input ref={camRef} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" hidden onChange={onFile} />
      <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={onFile} />
      <div className="mx-auto flex h-full w-full max-w-[1440px] flex-col p-4 md:px-6 md:py-4">
        <div className="hidden shrink-0 md:block"><TopPillNav active={1} /></div>
        <header className="mt-2 mb-3 flex shrink-0 items-center justify-between md:mt-3 md:mb-3.5">
          <div className="animate-rise">
            <h1 className="text-[22px] leading-tight font-bold md:text-[24px]">Báo cáo hiện trường</h1>
            <p className="mt-0.5 text-[12px] text-muted">Ảnh thực tế, định vị GPS, gửi nhanh dưới một phút</p>
          </div>
        </header>

        {desktop ? (
          <div className="grid min-h-0 flex-1 grid-cols-12 gap-5">
            <div className="col-span-4 flex min-h-0 flex-col gap-4 overflow-y-auto pr-1 pb-2">
              {photoCard}
              {aiCard}
              {formCard}
            </div>
            <section className="relative col-span-8 h-full min-h-0 overflow-hidden rounded-card shadow-card">
              {mapNode}
              {mapOverlay}
            </section>
          </div>
        ) : (
          <>
            <section className="relative h-[calc(100dvh-300px)] min-h-[380px] overflow-hidden rounded-card shadow-card">
              {mapNode}
              {mapOverlay}
            </section>
            <div
              className="fixed inset-x-0 bottom-[96px] z-30 flex flex-col rounded-t-[20px] bg-page shadow-[0_-8px_32px_rgba(0,0,0,0.12)] transition-[height] duration-500 ease-out"
              style={{ height: sheetOpen ? 'calc(100dvh - 96px - 72px)' : 236 }}
            >
              <button onClick={() => setSheetOpen(!sheetOpen)} aria-label="Mở rộng" className="flex shrink-0 justify-center py-3">
                <span className="flex h-5 w-12 items-center justify-center rounded-full bg-low/40">
                  <ChevronUp size={16} {...ic} className={cn('transition duration-500', sheetOpen && 'rotate-180')} />
                </span>
              </button>
              <div className="flex flex-1 flex-col gap-4 overflow-y-auto px-4 pb-4">
                {dupAlert}
                {photoCard}
                {aiCard}
                {formCard}
              </div>
            </div>
          </>
        )}
      </div>
      <div className="fixed inset-x-0 bottom-0 z-40 flex justify-center p-4 md:hidden">
        <CitizenTabBar />
      </div>
    </div>
  )
}

function ResultView({
  code,
  merged,
  duplicateCount,
  type,
  level,
  hours,
  address,
  pin,
  existing,
  imageUrl,
  onReset,
}: {
  code: string
  merged: boolean
  duplicateCount?: number
  type: string
  level: Level
  hours: number
  address: string
  pin: Pt
  existing: Array<{ x: number; y: number; lat: number; lng: number; level: Level }>
  imageUrl?: string
  onReset: () => void
}) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
      <section className="animate-rise relative flex flex-col justify-between gap-8 overflow-hidden rounded-card bg-ink p-6 text-white shadow-card md:col-span-7 md:min-h-[260px] md:p-8">
        <div className="pointer-events-none absolute -top-24 -right-24 size-72 rounded-full bg-accent/60 blur-3xl" />
        <div className="relative flex items-center justify-between">
          <span className="flex size-12 animate-bounce items-center justify-center rounded-tile bg-done text-white">
            <CheckCircle2 size={24} {...ic} />
          </span>
          <StatusPill level={level} />
        </div>
        <div className="relative">
          <p className="text-[12px] text-white/60">{merged ? 'Mã phiếu đã có' : 'Mã phiếu'}</p>
          <p className="mt-2 text-[32px] leading-none font-bold tabular-nums md:text-[40px]">{code}</p>
          <div className="mt-6 flex flex-wrap gap-2">
            <Button variant="subtle" icon={Check} onClick={() => { navigator.clipboard?.writeText(code); setCopied(true) }}>
              {copied ? 'Đã chép' : 'Chép mã'}
            </Button>
            <Button variant="subtle" onClick={onReset}>Báo thêm</Button>
          </div>
        </div>
      </section>

      <div className="grid gap-4 md:col-span-5">
        <MetricBentoCard
          title={merged ? 'Người cùng gặp' : 'Hạn xử lý'}
          value={merged ? (duplicateCount ?? 1) : hours}
          suffix={merged ? '' : ' giờ'}
          icon={merged ? Users : Clock}
          tone="high"
        />
        <section className="animate-rise rounded-card bg-card p-4 shadow-card md:p-5" style={{ animationDelay: '120ms' }}>
          <h2 className="mb-3 text-[16px] font-semibold">Vị trí</h2>
          <MapBentoViewport compact detailed pins={existing} userPin={{ ...pin, level, radius: 50 }} />
        </section>
      </div>

      <section className="animate-rise rounded-card bg-card p-4 shadow-card md:col-span-7 md:p-6" style={{ animationDelay: '180ms' }}>
        <h2 className="mb-4 text-[16px] font-semibold">Phiếu của bạn</h2>
        <IncidentListItem
          kind={kindOf[type]}
          imageUrl={imageUrl}
          title={merged ? 'Đã gộp vào phiếu hiện có' : `${type} ${address.split(',')[0]}`}
          address={address || 'Đà Nẵng'}
          time="Vừa xong"
          level={level}
        />
      </section>
      <section className="animate-rise rounded-card bg-card p-4 shadow-card md:col-span-5 md:p-6" style={{ animationDelay: '240ms' }}>
        <h2 className="mb-4 text-[16px] font-semibold">Tiếp theo</h2>
        <Timeline current={0} steps={[{ label: 'Tiếp nhận', time: 'Giờ này' }, { label: 'Phân loại', time: '' }, { label: 'Giao việc', time: '' }]} />
        <div className="mt-6">
          <Button size="lg" onClick={() => { window.location.href = `/tracking/${code}` }}>
            Theo dõi tiến độ
          </Button>
        </div>
      </section>
    </div>
  )
}
