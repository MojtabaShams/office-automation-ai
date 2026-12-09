import type { Metadata, Viewport } from "next";
import "./globals.css";
import { ThemeProvider } from "./theme-context";
import AppShell from "./components/AppShell";

export const metadata: Metadata = {
  title: "میز خدمت هوشمند",
  description: "سامانه اتوماسیون اداری",
  applicationName: "میز خدمت هوشمند",
  icons: {
    icon: "/pwa/icon-192.png",
    apple: "/pwa/icon-192.png",
  },
  appleWebApp: {
    capable: true,
    title: "میزخدمت",
    statusBarStyle: "default",
  },
};

export const viewport: Viewport = {
  themeColor: "#15554f",
  viewportFit: "cover",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="fa" dir="rtl">
      <body>
        <ThemeProvider>
          <AppShell>{children}</AppShell>
        </ThemeProvider>
      </body>
    </html>
  );
}