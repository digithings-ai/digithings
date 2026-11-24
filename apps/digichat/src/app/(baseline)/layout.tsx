import type { Metadata } from "next";
import type { ReactNode } from "react";
import { fontVariables } from "@/app/fonts";
import "./baseline.css";

export const metadata: Metadata = {
  title: "assistant-ui baseline",
  robots: { index: false, follow: false },
};

/**
 * Isolated root layout: no digichat globals.css, tokens, CLI skin, or Providers.
 * CSS is the official assistant-ui default template sheet. It takes the same
 * one face as every other surface (Geist Mono, via the shared font loader), so
 * the catalog's first-party `digichat` skin renders like the embed.
 */
export default function BaselineRootLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      className={`${fontVariables} h-full`}
    >
      <body className="h-full antialiased">{children}</body>
    </html>
  );
}
