import type { Metadata } from "next";
import "./globals.css";
import { ThemeProvider } from "./theme-context";
import AppShell from "./components/AppShell";

export const metadata: Metadata = {
  title: "میز خدمت هوشمند",
  description: "سامانه اتوماسیون اداری",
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