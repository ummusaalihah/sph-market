import { Confirmation } from "@/components/confirmation";
import type { Metadata } from "next";
import { storefront } from "@/lib/store-metadata";
import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: storefront,
  applicationName: "SPH Market",
  title: { default: "SPH Market | Shop Online", template: "%s | SPH Market" },
  icons: {
    icon: [
      { url: "/favicon.svg", type: "image/svg+xml" },
      { url: "/icon-32.png", sizes: "32x32" },
    ],
    apple: "/apple-touch-icon.png",
  },
  description: "Shop SPH Market products and track your order",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <Providers>{children}</Providers>
        <Confirmation />
      </body>
    </html>
  );
}
