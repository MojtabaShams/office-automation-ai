import type { Metadata } from "next";
import "./globals.css";
import { ThemeProvider } from "../theme-context";
import { AuthProvider } from "./auth-context";
import AdminShell from "../components/AdminShell";

export const metadata: Metadata = {
  title: "پنل مدیریت | میز خدمت هوشمند",
  description: "پنل مدیریت سامانه اتوماسیون اداری",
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
          <AuthProvider>
            <AdminShell>{children}</AdminShell>
          </AuthProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
