import type { Metadata } from "next";
import { fontVariables } from "@/app/fonts";
import "./globals.css";
import { faviconThemeScript, themeInitScript } from "@digithings-ai/ui";
import { themeColorFor } from "@digithings-ai/ui/theme";
import { p } from "@/lib/base-path";
import { PUBLIC_ORIGIN } from "@/lib/public-origin";
import { auth } from "@/auth";
import { Providers } from "@/components/providers";
import {
  getDigichatConfig,
  getPrimaryDeployment,
} from "@/lib/deploy-config/loader";

const faviconInit = faviconThemeScript({
  dark: p("/icons/digi-app-dark.svg"),
  light: p("/icons/digi-app-light.svg"),
  touchDark: p("/icons/digi-app-touch-dark.png"),
  touchLight: p("/icons/digi-app-touch-light.png"),
});

const defaultMetadata: Metadata = {
  // Absolute og:image / twitter:image (see lib/public-origin.ts).
  metadataBase: PUBLIC_ORIGIN,
  title: "digichat · digithings",
  description: "Production chat UI for the digigraph orchestrator.",
  icons: {
    icon: [
      { url: "/icons/digi-app-dark.svg", type: "image/svg+xml" },
      { url: "/favicon.ico", sizes: "48x48" },
    ],
    apple: [{ url: "/icons/digi-app-touch-dark.png", sizes: "180x180" }],
  },
  openGraph: {
    title: "digichat · digithings",
    description: "Production chat UI for the digigraph orchestrator.",
    images: [{ url: "/og.png", width: 1200, height: 630, alt: "digithings" }],
  },
  twitter: {
    card: "summary_large_image",
    images: ["/og.png"],
  },
};

export function generateMetadata(): Metadata {
  // A deployment favicon is emitted once, by the layout's <head> below. Passing
  // it through `icons` as well made the browser end up with two identical tags.
  return deployChrome()?.favicon ? { ...defaultMetadata, icons: { icon: [] } } : defaultMetadata;
}

// Pre-paint companion to the shared themeInitScript: mirror [data-theme] onto
// the .dark/.light classes, because the Tailwind `dark:` variant
// (@custom-variant in globals.css) and the /embed wrapper key off classes.
// Runtime flips are mirrored by ThemeClassSync in providers.tsx — same rule,
// keep the two in lockstep.
const themeClassSyncScript =
  "try{var e=document.documentElement,l=e.getAttribute('data-theme')==='light';e.classList.toggle('light',l);e.classList.toggle('dark',!l)}catch(t){}";

function deployChrome() {
  try {
    return getPrimaryDeployment(getDigichatConfig())?.chrome;
  } catch {
    return undefined;
  }
}

/**
 * Pre-paint override for deployments with a fixed theme allowlist (e.g.
 * DataTap trials): when the visitor has no stored `dt-theme`, paint the
 * deployment's configured mode and palette instead of following the OS dark
 * scheme. An explicit stored `dt-theme` choice still persists.
 */
function buildFixedDefaultThemeScript(
  defaultMode: "light" | "dark",
  defaultPalette: string | undefined,
): string {
  const pal = defaultPalette && defaultPalette !== "default" ? defaultPalette : "default";
  const lightColor = themeColorFor(pal, "light");
  const darkColor = themeColorFor(pal, "dark");
  return (
    "try{" +
    "var e=document.documentElement;" +
    "var s=localStorage.getItem('dt-theme');" +
    "var t=(s==='light'||s==='dark')?s:" +
    JSON.stringify(defaultMode) +
    ";" +
    "e.setAttribute('data-theme',t);" +
    (pal !== "default"
      ? "var p=localStorage.getItem('dt-palette');" +
        "if(!p||p==='default'){e.setAttribute('data-palette'," +
        JSON.stringify(pal) +
        ");}"
      : "") +
    "var m=document.querySelector('meta[name=\"theme-color\"]');" +
    "if(m){m.setAttribute('content',t==='light'?" +
    JSON.stringify(lightColor) +
    ":" +
    JSON.stringify(darkColor) +
    ");}" +
    "}catch(err){}"
  );
}

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const session = await auth();
  const localBootstrapEnabled =
    process.env.NODE_ENV !== "production" &&
    !!process.env.DIGICHAT_LOCAL_AUTH_KEY?.trim();
  const chrome = deployChrome();
  const theme = chrome?.theme === "light" ? "light" : "dark";
  const hasFixedDefaultTheme = Boolean(chrome?.themes?.length);
  const fixedDefaultThemeScript = hasFixedDefaultTheme
    ? buildFixedDefaultThemeScript(theme, chrome?.palette)
    : null;
  // data-theme + className are the SSR/no-JS defaults from chrome.theme;
  // themeInitScript may re-point from dt-theme / prefers-color-scheme.
  // suppressHydrationWarning: those scripts legitimately flip this element's
  // attributes before React hydrates — scoped to <html>'s own attributes only.
  return (
    <html
      lang="en"
      data-theme={theme}
      {...(hasFixedDefaultTheme ? { "data-theme-default": theme } : {})}
      suppressHydrationWarning
      className={`${fontVariables} ${theme === "light" ? "light" : "dark"} h-full antialiased`}
    >
      {/* Pre-paint theme: plain inline <head> scripts, like digithings.ai.
          next/script "beforeInteractive" in the App Router does not run
          inline: it queues the body into self.__next_s and the Next runtime
          runs it only after its chunks load. Until then the page painted
          the server default (data-theme="dark", no palette), and the boot
          loader and the chat could each paint a different theme. These run
          before <body> parses, so a saved dt-theme / dt-palette (shared with
          digithings.ai, same origin) or the OS scheme holds from the first
          frame. The embed route's own pin scripts run later, in <body>. */}
      <head>
        <script id="digichat-theme-init" dangerouslySetInnerHTML={{ __html: themeInitScript }} />
        {chrome?.favicon ? <link rel="icon" href={p(chrome.favicon)} /> : (
          <script id="digichat-favicon-theme" dangerouslySetInnerHTML={{ __html: faviconInit }} />
        )}
        {fixedDefaultThemeScript ? (
          <script
            id="digichat-theme-default"
            dangerouslySetInnerHTML={{ __html: fixedDefaultThemeScript }}
          />
        ) : null}
        <script
          id="digichat-theme-class-sync"
          dangerouslySetInnerHTML={{ __html: themeClassSyncScript }}
        />
      </head>
      <body
        className="accent-digichat flex min-h-full flex-col bg-background text-foreground"
      >
        <Providers
          session={session}
          localBootstrapEnabled={localBootstrapEnabled}
        >
          <div className="flex min-h-dvh w-full flex-1 flex-col">{children}</div>
        </Providers>
      </body>
    </html>
  );
}
