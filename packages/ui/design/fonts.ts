import localFont from "next/font/local";

/**
 * The one font loader. Each app re-exports `fontVariables` and puts that
 * class on `<html>`. The face is `digimono`: OpenMono v1.001 (SIL OFL 1.1,
 * Anomaly), vendored unmodified in `packages/digifonts`. next/font self-hosts
 * the files at build time, so no request leaves for a font host. The family
 * name in the files stays "OpenMono"; next/font names the CSS family after
 * this export, so pages report "digimono". Ligatures stay at OpenMono's defaults (on).
 */
export const digimono = localFont({
  src: [
    {
      path: "../../digifonts/fonts/openmono/woff2/OpenMono-Light.woff2",
      weight: "300",
      style: "normal",
    },
    {
      path: "../../digifonts/fonts/openmono/woff2/OpenMono-Regular.woff2",
      weight: "400",
      style: "normal",
    },
    {
      path: "../../digifonts/fonts/openmono/woff2/OpenMono-Italic.woff2",
      weight: "400",
      style: "italic",
    },
    {
      path: "../../digifonts/fonts/openmono/woff2/OpenMono-Medium.woff2",
      weight: "500",
      style: "normal",
    },
    {
      path: "../../digifonts/fonts/openmono/woff2/OpenMono-SemiBold.woff2",
      weight: "600",
      style: "normal",
    },
    {
      path: "../../digifonts/fonts/openmono/woff2/OpenMono-Bold.woff2",
      weight: "700",
      style: "normal",
    },
    {
      path: "../../digifonts/fonts/openmono/woff2/OpenMono-BoldItalic.woff2",
      weight: "700",
      style: "italic",
    },
  ],
  variable: "--font-mono-face",
  display: "swap",
  fallback: ["ui-monospace", "SF Mono", "Menlo", "Consolas", "DejaVu Sans Mono", "monospace"],
});

/** Older name for the same loader. */
export const mono = digimono;

/** The class a root layout puts on `<html>`. */
export const fontVariables = digimono.variable;
