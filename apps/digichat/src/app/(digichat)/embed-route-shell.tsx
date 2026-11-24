/**
 * Embed route shell (single-route plan, Step 3).
 *
 * Server-side tenant verify + first-paint seeding, shared by `/embed` and
 * `/?mode=embed` so both serve byte-identical HTML. The tenant is knowable
 * before a single byte is painted (`token`/`host` are already in the URL),
 * which removes the dark→light flash a client-only resolve would cause.
 * Reading `headers()` opts consumers into dynamic rendering, which is
 * correct and required: the response varies per tenant token, so a cached
 * or prerendered copy would serve one tenant's theme to another. It also
 * owns the `dc-embed-shell` wrapper div and the transparent first-paint
 * style (moved from `app/(digichat)/embed/layout.tsx` so the `?mode=embed`
 * rewrite serves byte-identical HTML).
 */

import { resolveEmbedHostParamOrReferer } from "@/lib/embed-client-config";
import { embedOriginHostOf, resolveEmbedClientConfigForPaint } from "@/lib/embed-chat-tenant";
import { resolveEmbedRenderToken } from "@/lib/embed-token-transport";
import { resolveEmbedSeededTenant } from "@/lib/route-client-config";
import { parseEmbedPaletteParam } from "@/lib/embed-theme-messages";
import {
  SITE_EMBED_CANVAS_CSS,
  SITE_RAILS_SCRIPT,
  embedPalettePinScript,
  themePinScript,
} from "@/lib/embed-site-theme";
import { isPaletteId } from "@digithings-ai/ui/theme";
import { LayoutLines } from "@digithings-ai/ui";
import { skinShowsSiteRails } from "@digithings-ai/ui/chat/skins";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import EmbedClient from "./embed/embed-client";
import { inviteRequiredButMissing } from "@/lib/embed-invite-only";
import { isPrivateUrlParam, privateFirstPaintTenant } from "@/lib/private-chrome";
import { tenantColorsCss } from "@/lib/tenant-colors";

/* Pre-paint theme pin for the embed document. Runs after the root layout's
   head scripts. A top-level page with no ?theme= (a /chat/<slug> tenant document)
   leaves themeInitScript's dt-theme / dt-palette paint in place. An iframe
   or a ?theme= lock still pins the tenant/parent mode. The script bodies
   live in embed-site-theme.ts and contain no request data. */

const first = (value: string | string[] | undefined): string | undefined =>
  Array.isArray(value) ? value[0] : value;

export default async function EmbedRouteShell({
  params,
}: {
  params: Record<string, string | string[] | undefined>;
}) {
  const hdrs = await headers();
  const referer = hdrs.get("referer") ?? hdrs.get("referrer");
  // DIG-3523: the token arrives via the proxy-forwarded x-embed-token header
  // (the proxy strips ?token= from the render URL so the flight payload
  // cannot echo it into the HTML). The query param stays as fallback for
  // direct hits that bypassed the proxy.
  const token = resolveEmbedRenderToken({
    headerToken: hdrs.get("x-embed-token"),
    queryToken: params.token,
  });
  const requestedHost = resolveEmbedHostParamOrReferer(first(params.host), referer);
  const initialTenantCfg = resolveEmbedClientConfigForPaint(
    token,
    requestedHost,
    embedOriginHostOf(hdrs),
  );
  // Invite-only hosts (DIG-1210; claims in embed-invite-only.ts): no valid invite token -> the standard
  // 404, no hint, no branding, no chat.
  if (inviteRequiredButMissing(requestedHost, initialTenantCfg.slug)) {
    notFound();
  }
  const { seeded: tenantSeededCfg, urlTheme } = resolveEmbedSeededTenant(initialTenantCfg, params);
  // A private page (`?private=1`, or a reload of one) for a tenant that opted
  // in paints the generic support-desk copy from the first byte: the tenant's
  // welcome, title, placeholder and chips never reach the HTML or the client
  // props serialised into it. Normal mode keeps the tenant's own copy.
  const seededCfg = privateFirstPaintTenant(tenantSeededCfg, isPrivateUrlParam(params.private));
  const paintTheme = urlTheme ?? initialTenantCfg.theme;
  // The host's URL overrides (welcome / placeholder / suggestions / accent)
  // seed the first paint too: the client hook applies them post-mount, which
  // let the generic default copy ("Ask a question") and other unconfigured
  // chrome flash before the configured values landed. Never show a
  // placeholder that is not configured.

  // The canvas walk: the attribution strip is transparent and sits on the
  // shell, while the thread paints its own canvas — two surfaces that must be
  // the same colour from the first byte, not (as they were) white until a
  // post-mount `data-skin-canvas` effect landed. Resolve the one token here,
  // server-side, from what the paint already knows.
  // The digichat skin paints no ground of its own: the host page is the ground,
  // so the old dark/light pair (#121417 / #f1f0eb) is gone and the embed is
  // transparent from the first parsed byte. Tenant palettes and site embeds
  // still resolve their own canvas below, and the theme-color meta keeps a real
  // colour for the browser chrome (src/lib/embed-theme-messages.ts).
  const embedCanvas = seededCfg.skin === "digichat" ? "transparent" : "var(--background)";
  const tenantPalettePin = (() => {
    const raw = parseEmbedPaletteParam(seededCfg.palette ?? null);
    return raw && raw !== "default" && isPaletteId(raw) ? raw : null;
  })();
  const digichatNamedPaletteCanvas =
    seededCfg.skin === "digichat" ? ":root[data-palette]{--embed-canvas:var(--bg)}" : "";

  const tenantCfgColorsCss = tenantColorsCss(seededCfg.colors);

  return (
    /* Server-side so the grain gate holds from the first painted frame: the
       client effect in `embed/embed-client.tsx` re-applies the same value after
       mount, but by then the 4% grain would already have covered the
       transparent ground for a frame. */
    <div
      className="dc-embed-shell flex h-dvh w-full flex-col overflow-hidden bg-background text-foreground"
      data-skin-canvas={seededCfg.skin === "digichat" ? "1" : "0"}
    >
      {/* The embed paints no colour of its own until the canvas below streams
          the tenant's surface (moved verbatim from `app/(digichat)/embed/layout.tsx`):
          the root layout's no-JS default is dark, and the light `--background`
          that follows is white — two frames the visitor should never see. Stay
          transparent instead, the same surface the attribution strip sits on, so
          footer and chat space always move together; the canvas rule below
          replaces this in the same streamed document. `body.bg-background`
          (0-1-1) beats the root body's Tailwind utility (0-1-0); the canvas
          rule's later rule of the same shape wins the tie. */}
      <style
        dangerouslySetInnerHTML={{
          __html:
            "html{background:transparent}body.bg-background{background:transparent}.dc-embed-shell{background:transparent}",
        }}
      />
      {/* The app owns its canvas, and it owns exactly ONE of them — and for the
          digichat skin that canvas is now `transparent`, so the host page is
          the ground. A tenant palette still resolves its own colour
          (`:root[data-palette]{--embed-canvas:var(--bg)}`) and a site embed
          still follows the site's `--bg`, both server-side, so body, shell,
          thread and the attribution strip agree from the first parsed byte and
          the footer can never flash a lighter or darker colour between
          hydration steps. The bare baseline view (no host/token) stays fully
          transparent so it is a clean baseline for future work. The host
          iframe is always transparent; the scheme keeps widgets themed.

          The scheme is deliberately NOT on the root any more. `color-scheme:
          dark` on `html`/`body` makes the UA paint the document's canvas with
          its dark base colour (#121212) — measured: a 0.04-opacity grain over
          black reads #141514, the dark base reads #121212, and either one
          redraws the embed's rectangle on a black host. Scoping the scheme to
          `.dc-embed-shell` keeps dark scrollbars, carets and form controls
          while the canvas itself stays transparent, so the host ground shows
          through. */}
      <style
        dangerouslySetInnerHTML={{
          __html: `html{background:transparent}:root{--embed-canvas:${embedCanvas}}${digichatNamedPaletteCanvas}${
            first(params.host) || token
              ? "body.bg-background{background:var(--embed-canvas)}.dc-embed-shell{background:var(--embed-canvas)}"
              : "body.bg-background{background:transparent!important}body *{background:transparent!important}"
          }:root[data-embed-wide="1"] body.bg-background{background:transparent}:root[data-embed-wide="1"] .dc-embed-shell{background:transparent}:root:root{color-scheme:light}:root[data-theme="dark"] .dc-embed-shell{color-scheme:dark}:root[data-theme="light"] .dc-embed-shell{color-scheme:light}${SITE_EMBED_CANVAS_CSS}`,
        }}
      />
      {/* Tenant colours (src/lib/tenant-colors.ts): the tenant's own light and
          dark hexes, validated #rrggbb only, painted from the first byte. Later
          in the document than the canvas rule above, and :root:root beats it. */}
      {tenantCfgColorsCss ? (
        <style data-tenant-colors="" dangerouslySetInnerHTML={{ __html: tenantCfgColorsCss }} />
      ) : null}
      <script dangerouslySetInnerHTML={{ __html: themePinScript(paintTheme) }} />
      <script dangerouslySetInnerHTML={{ __html: embedPalettePinScript(tenantPalettePin) }} />
      <script
        dangerouslySetInnerHTML={{
          __html:
            "try{document.documentElement.dataset.embedWide=/[?&]wide=1(?:&|$)/.test(window.location.search)?'1':'0';}catch(e){}",
        }}
      />
      <script dangerouslySetInnerHTML={{ __html: SITE_RAILS_SCRIPT }} />
      {/* Hidden unless the pre-paint script marked this document top-level,
          so an iframed dashboard or website embed does not draw a second pair.
          The lines are the house look: only a skin that carries them mounts them. */}
      {skinShowsSiteRails(seededCfg.skin) ? <LayoutLines className="dc-site-rails" /> : null}
      <EmbedClient
        initialTenantCfg={seededCfg}
        initialBoot={first(params.boot) ?? null}
        initialHost={first(params.host) ?? null}
      />
    </div>
  );
}
