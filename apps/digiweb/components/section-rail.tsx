"use client";

import { useEffect, useState } from "react";
import { type RailSection } from "@/lib/rail";

/**
 * The docs rail: 240px (`--rail`), transparent over `--bg`, one full-height
 * hairline on its right edge. Links are 13px mono; the active section is
 * `--ink` and carries the bracket marker the brand already uses. Below 1080px
 * the rail retires and SiteNav's Sheet carries the same anchors.
 */
export function SectionRail({
  title,
  sections,
}: {
  title: string;
  sections: readonly RailSection[];
}) {
  const [active, setActive] = useState<string>(sections[0]?.id ?? "");

  useEffect(() => {
    const targets = sections
      .map((section) => document.getElementById(section.id))
      .filter((element): element is HTMLElement => element !== null);

    if (targets.length === 0 || typeof IntersectionObserver === "undefined") return;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (visible) setActive(visible.target.id);
      },
      { rootMargin: "-20% 0px -70% 0px" },
    );

    for (const target of targets) observer.observe(target);
    return () => observer.disconnect();
  }, [sections]);

  return (
    <aside className="ref-rail" aria-label={`${title} sections`}>
      <p className="kicker">
        {"// "}
        {title}
      </p>
      <nav>
        {sections.map((section, index) => (
          <a
            key={section.id}
            href={`#${section.id}`}
            aria-current={active === section.id ? "true" : undefined}
            onClick={() => setActive(section.id)}
          >
            <span className="ref-rail-mark">[{index}]</span>
            {section.label}
          </a>
        ))}
      </nav>
    </aside>
  );
}
