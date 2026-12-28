import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { ThemeProvider } from "@/components/layout/theme-provider";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    default: "AgentFlow — AI Agent Management & Orchestration",
    template: "%s | AgentFlow",
  },
  description:
    "Create, configure, execute, monitor, and evaluate intelligent AI agents and multi-agent workflows.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  // Pre-paint theme script: applies the persisted theme (or system preference)
  // before first paint to avoid a flash of the wrong theme. The ThemeProvider
  // re-applies and stays in sync afterwards.
  const themeScript = `(function(){var s;try{s=localStorage.getItem("agentflow-theme")}catch(e){}var t=["light","dark","system"].includes(s)?s:"system";var d=t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);var r=document.documentElement;r.classList.remove("light","dark");r.classList.add(d?"dark":"light");r.setAttribute("data-theme",t);})();`;
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
      suppressHydrationWarning
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body className="min-h-full font-sans">
        <ThemeProvider>{children}</ThemeProvider>
      </body>
    </html>
  );
}
