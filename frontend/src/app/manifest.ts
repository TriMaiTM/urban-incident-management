import type { MetadataRoute } from 'next'

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: 'CivicSpot Đà Nẵng',
    short_name: 'CivicSpot',
    description:
      'Nền tảng tiếp nhận, phân loại và điều phối xử lý sự cố hạ tầng đô thị TP Đà Nẵng',
    start_url: '/',
    display: 'standalone',
    background_color: '#e9e9eb',
    theme_color: '#e9e9eb',
    orientation: 'portrait',
    icons: [
      {
        src: '/favicon.png',
        sizes: '192x192',
        type: 'image/png',
      },
      {
        src: '/logos/civicspot-icon.svg',
        sizes: 'any',
        type: 'image/svg+xml',
      },
    ],
  }
}
