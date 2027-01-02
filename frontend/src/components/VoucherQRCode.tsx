'use client'

import { useMemo } from 'react'

const SIZE = 21

function hashString(input: string): number {
  let h = 2166136261
  for (let i = 0; i < input.length; i += 1) {
    h ^= input.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return h >>> 0
}

function isFinderCell(r: number, c: number): boolean {
  const inTopLeft = r < 7 && c < 7
  const inTopRight = r < 7 && c >= SIZE - 7
  const inBottomLeft = r >= SIZE - 7 && c < 7
  return inTopLeft || inTopRight || inBottomLeft
}

function finderValue(r: number, c: number): boolean {
  const lr = r < 7 ? r : r - (SIZE - 7)
  const lc = c < 7 ? c : c - (SIZE - 7)
  if (lr === 0 || lr === 6 || lc === 0 || lc === 6) return true
  if (lr >= 2 && lr <= 4 && lc >= 2 && lc <= 4) return true
  return false
}

function isSeparatorCell(r: number, c: number): boolean {
  if (r === 7 && (c <= 7 || c >= SIZE - 8)) return true
  if (c === 7 && (r <= 7 || r >= SIZE - 8)) return true
  if (r === SIZE - 8 && c <= 7) return true
  if (c === SIZE - 8 && r <= 7) return true
  return false
}

export function VoucherQRCode({
  code,
  size = 168,
  className,
}: {
  code: string
  size?: number
  className?: string
}) {
  const matrix = useMemo(() => {
    const normalized = code.trim().toUpperCase() || 'DN-RWD-000000'
    let seed = hashString(normalized)
    const grid: boolean[][] = []

    for (let r = 0; r < SIZE; r += 1) {
      const row: boolean[] = []
      for (let c = 0; c < SIZE; c += 1) {
        if (isFinderCell(r, c)) {
          row.push(finderValue(r, c))
        } else if (isSeparatorCell(r, c)) {
          row.push(false)
        } else if (r === 6 || c === 6) {
          row.push((r + c) % 2 === 0)
        } else {
          // Deterministic xorshift32 bit stream seeded by voucher code
          seed ^= seed << 13
          seed ^= seed >>> 17
          seed ^= seed << 5
          const charInfluence = normalized.charCodeAt((r * SIZE + c) % normalized.length)
          row.push(((seed ^ charInfluence) & 3) !== 0 && ((seed >>> 2) & 1) === 1)
        }
      }
      grid.push(row)
    }
    return grid
  }, [code])

  return (
    <div
      className={className}
      aria-label={`Mã QR đối chiếu ${code}`}
      title={`Mã đối chiếu: ${code}`}
    >
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${SIZE + 2} ${SIZE + 2}`}
        shapeRendering="crispEdges"
        className="block rounded-xl bg-white"
      >
        <rect x="0" y="0" width={SIZE + 2} height={SIZE + 2} fill="#FFFFFF" />
        {matrix.map((row, r) =>
          row.map((on, c) =>
            on ? <rect key={`${r}-${c}`} x={c + 1} y={r + 1} width="1" height="1" fill="#111111" /> : null,
          ),
        )}
      </svg>
    </div>
  )
}
