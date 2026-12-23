import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { en } from "@/lib/i18n/en";
import "./globals.css";

// Geist is bundled with the app (no font download), so an in-shop install works offline.

export const metadata: Metadata = {
  title: en.product,
  description: en.start.headline,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={GeistSans.variable}>
      <body>{children}</body>
    </html>
  );
}
