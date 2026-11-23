import Link from "next/link";

/**
 * One-row footer on the page ground: copyright left, the reference links
 * centred, the build line right. Hairline top rule, no band fill, no colour —
 * ink and grey only (Chris, 2026-11-23).
 */

const BUILD_SHA = process.env.NEXT_PUBLIC_BUILD_SHA ?? "dev";

export function SiteFooter() {
  return (
    <footer className="site-footer">
      <div className="site-footer-row">
        <span className="site-footer-copy">© 2026 digithings</span>
        <nav className="site-footer-links" aria-label="digithings links">
          <Link href="/foundations">foundations</Link>
          <Link href="/components">components</Link>
          <Link href="/brand">brand</Link>
          <a href="https://github.com/digithings-ai/digithings" rel="noreferrer">
            github
          </a>
        </nav>
        <span className="site-footer-status">status: nominal · {BUILD_SHA}</span>
      </div>
    </footer>
  );
}
