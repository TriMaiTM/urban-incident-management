'use client'

import { cn } from './primitives'

export type BrandVariant = 'light' | 'dark'
export type BrandSize = 'sm' | 'md' | 'lg'

export function CivicSpotIcon({
  size = 32,
  variant = 'light',
  className,
}: {
  size?: number
  variant?: BrandVariant
  className?: string
}) {
  const primary = variant === 'dark' ? '#FFFFFF' : '#0F172A'
  const width = Math.round((size * 84) / 98)
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="18 10 84 98"
      width={width}
      height={size}
      fill="none"
      role="img"
      aria-label="CivicSpot"
      className={cn('shrink-0', className)}
    >
      <path
        d="M 92.91 31 A 38 38 0 1 0 26.76 68.42 L 40.76 60.67 A 22 22 0 1 1 79.05 39 Z"
        fill={primary}
      />
      <path
        d="M 27.09 69 A 38 38 0 0 0 32.09 75.79 L 57.15 102.92 Q 60 106 62.85 102.92 L 87.91 75.79 A 38 38 0 0 0 92.91 69 L 79.05 61 A 22 22 0 0 1 40.95 61 Z"
        fill="#DC2626"
      />
      <circle cx="60" cy="50" r="12.5" fill={primary} />
      <path d="M 49.17 56.25 A 12.5 12.5 0 0 0 70.83 43.75 Z" fill="#DC2626" />
    </svg>
  )
}

export function CivicSpotWordmark({
  height = 24,
  variant = 'light',
  className,
}: {
  height?: number
  variant?: BrandVariant
  className?: string
}) {
  const primary = variant === 'dark' ? '#FFFFFF' : '#0F172A'
  const width = Math.round((height * 204) / 48)
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 12 204 48"
      width={width}
      height={height}
      fill="none"
      role="img"
      aria-label="CivicSpot"
      className={cn('shrink-0', className)}
    >
      <text
        x="0"
        y="49"
        textAnchor="start"
        fontFamily="'Plus Jakarta Sans', system-ui, -apple-system, sans-serif"
        fontSize="46"
        letterSpacing="-1.6"
      >
        <tspan fontWeight="700" fill="#DC2626">
          C
        </tspan>
        <tspan fontWeight="700" fill={primary}>
          ivic
        </tspan>
        <tspan fontWeight="500" fill={primary}>
          Spot
        </tspan>
      </text>
    </svg>
  )
}

const LOCKUP_DIMENSIONS: Record<BrandSize, { icon: number; wordmark: number; gap: string }> = {
  sm: { icon: 30, wordmark: 22, gap: 'gap-1.5' },
  md: { icon: 52, wordmark: 38, gap: 'gap-2' },
  lg: { icon: 64, wordmark: 46, gap: 'gap-2.5' },
}

export function CivicSpotLockup({
  size = 'sm',
  variant = 'light',
  suffix,
  className,
}: {
  size?: BrandSize
  variant?: BrandVariant
  suffix?: string
  className?: string
}) {
  const dims = LOCKUP_DIMENSIONS[size]
  return (
    <span className={cn('inline-flex items-center', dims.gap, className)}>
      <CivicSpotIcon size={dims.icon} variant={variant} />
      <CivicSpotWordmark height={dims.wordmark} variant={variant} />
      {suffix && (
        <>
          <span
            className={cn(
              'mx-1 h-4 w-px',
              variant === 'dark' ? 'bg-white/25' : 'bg-black/15',
            )}
          />
          <span
            className={cn(
              'text-[13px] font-semibold tracking-tight',
              variant === 'dark' ? 'text-white/75' : 'text-muted',
            )}
          >
            {suffix}
          </span>
        </>
      )}
    </span>
  )
}
