'use client'

import { useCallback, useEffect, useState } from 'react'
import { Bell, LogIn, Siren } from 'lucide-react'
import { Button, EmptyState, ErrorState, IconChip, Skeleton, StatusPill, type Level } from '../components/primitives'
import { IncidentListItem } from '../components/data'
import CitizenShell from './CitizenShell'
import { agoText, levelOf, mapApiIncidentToTicket, statusLabel, type Kind } from '../data/tickets'
import { AUTH_CHANGE_EVENT, apiListIncidents, getAuthToken, getStoredUser } from '../lib/backend-api'

type NotifItem = {
  id: string
  group: 'Hôm nay' | 'Trước đó'
  title: string
  message: string
  time: string
  to: string
  kind: Kind
  level: Level
  imageUrl?: string
  emergency?: boolean
}

const storageKeyForUser = (userId: string) => `urbana.noti.read.${userId}`

function loadReadIds(userId: string | null): string[] {
  if (typeof window === 'undefined' || !userId) return []
  try {
    const raw = localStorage.getItem(storageKeyForUser(userId))
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === 'string') : []
  } catch {
    return []
  }
}

function saveReadIds(userId: string | null, ids: string[]): void {
  if (typeof window === 'undefined' || !userId) return
  try {
    localStorage.setItem(storageKeyForUser(userId), JSON.stringify(ids))
  } catch {
    // ignore quota errors
  }
}

export default function NotificationsScreen() {
  const [userId, setUserId] = useState<string | null>(null)
  const [loggedIn, setLoggedIn] = useState(true)
  const [read, setRead] = useState<string[]>([])
  const [list, setList] = useState<NotifItem[]>([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState<string | null>(null)

  const loadNotifications = useCallback(async () => {
    const token = getAuthToken()
    const user = getStoredUser()
    if (!token || !user) {
      setLoggedIn(false)
      setUserId(null)
      setList([])
      setRead([])
      setLoading(false)
      return
    }
    setLoggedIn(true)
    setUserId(user.id)
    setRead(loadReadIds(user.id))
    setLoading(true)
    setFailed(null)

    try {
      const res = await apiListIncidents({ mine: true, page: 1, page_size: 50 })
      const now = Date.now()
      const items: NotifItem[] = res.items.map((raw) => {
        const t = mapApiIncidentToTicket(raw)
        const isToday = now - t.submittedAt < 86_400_000
        const awaitingFeedback = t.status === 'CONFIRMED'
        const isClosed = t.status === 'CLOSED'
        return {
          id: `notif-${t.id}-${t.status}`,
          group: isToday ? 'Hôm nay' : 'Trước đó',
          title: t.title,
          message: awaitingFeedback
            ? `${statusLabel[t.status]} · Mời đánh giá kết quả`
            : isClosed
              ? `${statusLabel[t.status]} · Đã hoàn tất`
              : `${statusLabel[t.status]} · ${t.unit}`,
          time: `${agoText(t.submittedAt)} trước`,
          to: awaitingFeedback ? `/citizen/feedback/${t.id}` : `/citizen/reports/${t.id}`,
          kind: t.kind,
          level: levelOf(t),
          imageUrl: t.imageUrl,
          emergency: t.priority === 'urgent',
        }
      })
      setList(items)
    } catch (err) {
      setFailed(err instanceof Error ? err.message : 'Không tải được thông báo.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    queueMicrotask(() => {
      void loadNotifications()
    })
    const onAuth = () => {
      void loadNotifications()
    }
    window.addEventListener(AUTH_CHANGE_EVENT, onAuth)
    return () => window.removeEventListener(AUTH_CHANGE_EVENT, onAuth)
  }, [loadNotifications])

  const markRead = (ids: string[]) => {
    const merged = Array.from(new Set([...read, ...ids]))
    setRead(merged)
    saveReadIds(userId, merged)
  }

  const open = (n: NotifItem) => {
    markRead([n.id])
    window.location.assign(n.to)
  }

  const unread = list.filter((n) => !read.includes(n.id)).length

  if (!loggedIn) {
    return (
      <CitizenShell title="Thông báo" sub="Cập nhật tiến độ phản ánh của bạn">
        <div className="mx-auto flex max-w-[460px] flex-col items-center rounded-card bg-card p-8 text-center shadow-card">
          <IconChip icon={LogIn} tone="ink" size={48} />
          <h2 className="mt-4 text-[18px] font-bold">Vui lòng đăng nhập</h2>
          <p className="mt-1 mb-5 text-[13px] text-muted">
            Đăng nhập để nhận thông báo cập nhật trạng thái cho các phản ánh của bạn.
          </p>
          <Button icon={LogIn} onClick={() => { window.location.href = '/auth/login?next=/citizen/notifications' }}>
            Đăng nhập
          </Button>
        </div>
      </CitizenShell>
    )
  }

  const row = (n: NotifItem, i: number) => {
    const isUnread = !read.includes(n.id)
    if (n.emergency) {
      return (
        <div
          key={n.id}
          role="button"
          onClick={() => open(n)}
          style={{
            animationDelay: `${i * 50}ms`,
            background:
              'radial-gradient(90% 160% at 100% 100%, rgba(229,37,27,0.5) 0%, rgba(229,37,27,0) 60%), #111111',
          }}
          className="animate-rise relative flex cursor-pointer items-center gap-4 rounded-card p-4 text-white shadow-card transition hover:-translate-y-1 md:p-6"
        >
          <IconChip icon={Siren} size={48} tone="urgent" />
          <div className="min-w-0 flex-1">
            <p className="text-[16px] font-semibold">{n.title}</p>
            <p className="mt-1 text-[12px] text-white/60">
              IOC Đà Nẵng · {n.message} · {n.time}
            </p>
          </div>
          <StatusPill level="urgent" />
          {isUnread && <span className="absolute top-3 right-3 size-2 rounded-full bg-white" />}
        </div>
      )
    }
    return (
      <div
        key={n.id}
        role="button"
        onClick={() => open(n)}
        style={{ animationDelay: `${i * 50}ms` }}
        className="animate-rise relative cursor-pointer"
      >
        <IncidentListItem
          kind={n.kind}
          imageUrl={n.imageUrl}
          title={n.title}
          address={n.message}
          time={n.time}
          level={n.level}
        />
        {isUnread && (
          <span className="absolute top-2 left-2 size-2.5 rounded-full bg-ink ring-2 ring-card" />
        )}
      </div>
    )
  }

  const group = (g: NotifItem['group']) => {
    const items = list.filter((n) => n.group === g)
    if (!items.length) return null
    return (
      <section key={g} className="animate-rise rounded-card bg-card p-4 shadow-card md:p-6">
        <h2 className="mb-4 text-[16px] font-semibold">{g}</h2>
        <div className="flex flex-col gap-3">{items.map((n, i) => row(n, i))}</div>
      </section>
    )
  }

  return (
    <CitizenShell
      title="Thông báo"
      sub={unread ? `${unread} tin cập nhật từ phiếu phản ánh của bạn` : 'Đã đọc hết'}
      right={
        <Button
          variant="subtle"
          disabled={!unread}
          onClick={() => markRead(list.map((n) => n.id))}
        >
          Đọc tất cả
        </Button>
      }
    >
      <div className="mx-auto flex max-w-[860px] flex-col gap-4">
        {failed ? (
          <div className="rounded-card bg-card p-8 text-center shadow-card">
            <ErrorState text={failed} />
            <Button variant="subtle" onClick={() => void loadNotifications()}>
              Thử lại
            </Button>
          </div>
        ) : loading ? (
          [0, 1, 2].map((i) => <Skeleton key={i} className="h-[100px] rounded-card" />)
        ) : list.length === 0 ? (
          <div className="rounded-card bg-card p-8 shadow-card">
            <EmptyState icon={Bell} text="Chưa có thông báo" />
          </div>
        ) : (
          <>
            {group('Hôm nay')}
            {group('Trước đó')}
          </>
        )}
      </div>
    </CitizenShell>
  )
}
