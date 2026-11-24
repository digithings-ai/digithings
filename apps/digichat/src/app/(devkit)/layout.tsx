import type { Metadata } from "next";
import type { ReactNode } from "react";
import { fontVariables } from "@/app/fonts";
import "../(baseline)/baseline.css";
import "./devkit-controls.css";

export const metadata: Metadata = {
  title: "digichat devkit",
  robots: { index: false, follow: false },
};

/**
 * Isolated root layout: no digichat globals.css, tokens, CLI skin, or Providers.
 * Shares the baseline assistant-ui template sheet — the devkit menu and the
 * saved-file preview both render on stock tokens, never app chrome.
 */
export default function DevkitRootLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      className={`${fontVariables} h-full`}
    >
      <body className="h-full antialiased">{children}</body>
    </html>
  );
}
