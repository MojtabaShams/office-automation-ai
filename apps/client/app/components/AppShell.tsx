"use client";

import React from "react";
import Sidebar from "./Sidebar";
import PwaInstallPrompt from "./PwaInstallPrompt";
import { useTheme } from "../theme-context";

export default function AppShell({ children }: { children: React.ReactNode }) {
  const { isDarkMode } = useTheme();

  return (
    <div
      className={`fixed inset-0 transition-colors duration-300 ${
        isDarkMode
          ? "theme-dark bg-gradient-to-br from-[#203b39] via-[#17332f] to-[#102623] text-white"
          : "theme-light bg-gradient-to-br from-[#f1eee5] via-[#efebe2] to-[#eae6dd] text-[#28443d]"
      }`}
    >
      <div
        className={`relative flex h-full min-h-0 flex-col overflow-hidden transition-colors duration-300 ${
          isDarkMode ? "bg-[#122925]" : "bg-[#efede7]"
        }`}
      >
        <Sidebar />
        <PwaInstallPrompt />
        <main
          id="app-main-scroll"
          className={`relative min-h-0 flex-1 overflow-hidden px-4 safe-top-header transition-colors duration-300 md:px-6 md:pr-[5.25rem] ${
            isDarkMode ? "bg-[#122925]/90" : "bg-[#efede7]/95"
          }`}
        >
          {children}
        </main>
      </div>
    </div>
  );
}