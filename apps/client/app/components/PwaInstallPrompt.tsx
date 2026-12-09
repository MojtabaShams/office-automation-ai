"use client";

import { useEffect, useState } from "react";
import { Download, Smartphone, X } from "lucide-react";
import { useTheme } from "../theme-context";

type InstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>;
};

export default function PwaInstallPrompt() {
  const { isDarkMode } = useTheme();
  const [installEvent, setInstallEvent] = useState<InstallPromptEvent | null>(null);
  const [isIos, setIsIos] = useState(false);
  const [isStandalone, setIsStandalone] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const [showIosHelp, setShowIosHelp] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (process.env.NODE_ENV === "production" && "serviceWorker" in navigator) {
      void navigator.serviceWorker
        .register("/sw.js", { scope: "/", updateViaCache: "none" })
        .catch((registrationError: unknown) => {
          console.error("Could not register the client service worker.", registrationError);
        });
    }

    const standalone =
      window.matchMedia("(display-mode: standalone)").matches ||
      (navigator as Navigator & { standalone?: boolean }).standalone === true;
    const appleMobile =
      /iPad|iPhone|iPod/.test(navigator.userAgent) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    setIsStandalone(standalone);
    setIsIos(appleMobile && !standalone);

    const onBeforeInstallPrompt = (event: Event) => {
      event.preventDefault();
      setInstallEvent(event as InstallPromptEvent);
    };
    const onInstalled = () => {
      setInstallEvent(null);
      setDismissed(true);
    };

    window.addEventListener("beforeinstallprompt", onBeforeInstallPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onBeforeInstallPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  const install = async () => {
    if (!installEvent) {
      setShowIosHelp(true);
      return;
    }
    try {
      await installEvent.prompt();
      await installEvent.userChoice;
      setInstallEvent(null);
      setDismissed(true);
    } catch (installError) {
      console.error("Could not open the client install prompt.", installError);
      setError("نمایش پنجره نصب ممکن نشد؛ از منوی مرورگر برای نصب استفاده کنید.");
      setInstallEvent(null);
    }
  };

  if (isStandalone || dismissed || (!installEvent && !isIos && !error)) return null;

  return (
    <div
      className={`shrink-0 px-3 pr-14 pt-2 md:pr-[5.25rem] ${
        isDarkMode ? "text-white" : "text-[#28443d]"
      }`}
    >
      <section
        role="status"
        aria-live="polite"
        className={`mx-auto flex max-w-[52rem] flex-wrap items-center gap-2 rounded-2xl border px-3 py-2 shadow-sm ${
          isDarkMode
            ? "border-white/10 bg-[#193632]"
            : "border-[#d5dad4] bg-white/95"
        }`}
      >
        <Smartphone className="h-4 w-4 shrink-0 text-[#15554f]" />
        <div className="min-w-0 flex-1 text-[0.7rem] leading-5">
          <p className="font-bold">میز خدمت را روی دستگاهتان نصب کنید</p>
          {showIosHelp ? (
            <p className={isDarkMode ? "text-white/65" : "text-[#68766c]"}>
              از دکمه اشتراک‌گذاری مرورگر، «افزودن به صفحه اصلی» را انتخاب کنید.
            </p>
          ) : null}
          {error ? (
            <p className="text-rose-500">{error}</p>
          ) : null}
        </div>
        {(installEvent || isIos) ? (
          <button
            type="button"
            onClick={() => void install()}
            className="inline-flex shrink-0 items-center gap-1 rounded-xl bg-[#15554f] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#246b61]"
          >
            <Download className="h-3.5 w-3.5" />
            {isIos ? "راهنمای نصب" : "نصب"}
          </button>
        ) : null}
        <button
          type="button"
          onClick={() => setDismissed(true)}
          aria-label="بستن پیشنهاد نصب"
          title="بستن"
          className={`rounded-lg p-1 transition-colors ${
            isDarkMode ? "hover:bg-white/10" : "hover:bg-black/5"
          }`}
        >
          <X className="h-4 w-4" />
        </button>
      </section>
    </div>
  );
}
