import type { Metadata, Viewport } from "next";
import "./globals.css";

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#e9e9eb",
};

export const metadata: Metadata = {
  title: "CivicSpot · Tiếp nhận & Điều phối Sự cố Đô thị Đà Nẵng",
  description:
    "Nền tảng tiếp nhận, phân loại và điều phối xử lý sự cố hạ tầng đô thị TP Đà Nẵng",
  manifest: "/manifest.webmanifest",
  appleWebApp: {
    capable: true,
    statusBarStyle: "default",
    title: "CivicSpot",
  },
  icons: {
    icon: "/logos/civicspot-icon.svg",
    shortcut: "/logos/civicspot-icon.svg",
    apple: "/favicon.png",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
