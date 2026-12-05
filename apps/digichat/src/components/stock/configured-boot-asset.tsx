"use client";

import { useEffect, useState, type ReactNode } from "react";
import { readPaintedTheme } from "@digithings-ai/ui/theme";
import { bootAssetSrc, resolveMarkSrc, type BootAssetTheme } from "@/lib/boot-asset";

/**
 * Deployment-hosted boot animation. The image bytes stay outside this image;
 * only the URL is configured. The painted surface, not the OS, picks the
 * `#light` / `#dark` fragment, and a load failure restores the generic loader
 * so a missing asset never blocks boot. The asset's own CSS owns reduced
 * motion.
 */
export function ConfiguredBootAsset({
  url,
  alt = "",
  children,
}: {
  url?: string;
  alt?: string;
  children: ReactNode;
}) {
  const [theme, setTheme] = useState<BootAssetTheme>("dark");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setTheme(readPaintedTheme().resolved);
  }, []);

  if (!url || failed) return <>{children}</>;

  return (
    // eslint-disable-next-line @next/next/no-img-element -- hosted asset, no Next image optimisation in the boot cover
    <img
      className="dboot-configured-asset"
      src={bootAssetSrc(url, theme)}
      alt={alt}
      aria-hidden="true"
      onError={() => setFailed(true)}
    />
  );
}

/** Painted-surface page mark with the favicon fallback for single-mark deployments. */
export function ThemeMark({
  urls,
  alt = "",
  className = "dboot-brand-logo",
}: {
  urls: { favicon?: string; markLight?: string; markDark?: string } | undefined;
  alt?: string;
  className?: string;
}) {
  const [theme, setTheme] = useState<BootAssetTheme>("dark");
  useEffect(() => {
    setTheme(readPaintedTheme().resolved);
  }, []);
  const src = resolveMarkSrc(urls, theme);
  if (!src) return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element -- deployment mark, same markup as the generic loader
    <img src={src} alt={alt} width={40} height={40} className={className} />
  );
}
