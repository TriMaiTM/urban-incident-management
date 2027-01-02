'use client'

import type { ReactNode } from 'react'
import { Toast } from '../components/primitives'
import { CitizenTabBar, TopPillNav } from '../components/nav'

export type CitizenToast = string | { kind: 'success' | 'error' | 'info'; text: string } | null

export default function CitizenShell({
  title,
  sub,
  children,
  toast,
  right,
}: {
  title: string
  sub: string
  children: ReactNode
  toast?: CitizenToast
  right?: ReactNode
}) {
  const normalized =
    typeof toast === 'string'
      ? { kind: 'success' as const, text: toast }
      : toast

  return (
    <div className="min-h-screen bg-page pb-[calc(6.5rem+env(safe-area-inset-bottom))] md:pb-8">
      {normalized && (
        <div className="fixed top-6 left-1/2 z-50 -translate-x-1/2 animate-rise">
          <Toast kind={normalized.kind} text={normalized.text} />
        </div>
      )}
      <div className="mx-auto w-full max-w-[1440px] px-4 pt-[max(1rem,env(safe-area-inset-top))] pb-4 md:p-8">
        <div className="hidden md:block"><TopPillNav active={1} /></div>
        <header className="animate-rise mt-2 mb-4 flex items-end justify-between gap-4 md:mt-6 md:mb-6">
          <div className="min-w-0">
            <h1 className="truncate text-[24px] font-bold">{title}</h1>
            <p className="mt-1 truncate text-[12px] text-muted">{sub}</p>
          </div>
          {right}
        </header>
        {children}
      </div>
      <div className="fixed inset-x-0 bottom-0 z-40 flex justify-center px-3 pt-1 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:hidden"><CitizenTabBar /></div>
    </div>
  )
}
