"use client";

/**
 * The digithings wordmark.
 *
 * Same 4×4 mask the brand studio composes
 * (`apps/digiweb/public/brand/studio/wordmark-mask.svg`), drawn in `currentColor`.
 * The studio's own builder script is not in this repository; the generated
 * artwork under `apps/digiweb/public/brand/studio/` is the source of truth.
 * Static on purpose: the animated build belongs to the studio, not a page header.
 *
 * The mask is inlined as a data URI: `npm pack` ships no SVG files, so a
 * `/wordmark-mask.svg` default left consumers with a blank box. The inline cut
 * is the lossless 352×40 dot-matrix packed as a paletted PNG inside an SVG with
 * `image-rendering="pixelated"`, which reproduces the studio's
 * `shape-rendering="crispEdges"` rasterisation exactly at every scale.
 */
import { useEffect, useState } from "react";

import { TerminalWordmark } from "../symbols/terminal-marks";

/** The shipped mask. Cannot fail to load, so it is never probed. */
const INLINE_MASK = "data:image/svg+xml,%3Csvg%20xmlns=%22http://www.w3.org/2000/svg%22%20viewBox=%220%200%2088%2010%22%20width=%2288%22%20height=%2210%22%20shape-rendering=%22crispEdges%22%3E%3Cimage%20href=%22data:image/png;base64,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%22%20x=%220%22%20y=%220%22%20width=%2288%22%20height=%2210%22%20image-rendering=%22pixelated%22/%3E%3C/svg%3E";

export function BrandWordmark({
  className,
  label = "digithings",
  mask = INLINE_MASK,
}: {
  className?: string;
  /** Accessible name. The mark is ink, not text. */
  label?: string;
  /**
   * Mask URL. Apps served under a base path pass the prefixed path. A
   * caller-supplied mask is probed and falls back to the text wordmark if it
   * fails to load; the inline default cannot fail.
   */
  mask?: string;
}) {
  const [maskFailed, setMaskFailed] = useState(false);
  const probe = mask !== INLINE_MASK;

  useEffect(() => {
    if (!probe) {
      setMaskFailed(false);
      return;
    }
    setMaskFailed(false);
    const image = new Image();
    image.onload = () => setMaskFailed(false);
    image.onerror = () => setMaskFailed(true);
    image.src = mask;
    return () => {
      image.onload = null;
      image.onerror = null;
    };
  }, [mask, probe]);

  const classes = className ? `brand-wordmark ${className}` : "brand-wordmark";

  if (maskFailed) {
    // No .brand-wordmark here: that class carries the mask, so keeping it
    // would stamp the dot-matrix over the text instead of showing plain text.
    const textClasses = className ? `brand-wordmark-text ${className}` : "brand-wordmark-text";
    return (
      <span className={textClasses} role="img" aria-label={label}>
        <TerminalWordmark suffix="things" />
      </span>
    );
  }

  return (
    <span
      className={classes}
      role="img"
      aria-label={label}
      style={{ ["--brand-wordmark" as string]: `url("${mask}")` }}
    />
  );
}
