"use client";

import {
  useEffect,
  useRef,
  useState,
  type ComponentPropsWithRef,
  type ComponentPropsWithoutRef,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  type RefObject,
} from "react";

type ComposerMenuShellProps = {
  rootRef: RefObject<HTMLDivElement | null>;
  bodyRef: RefObject<HTMLDivElement | null>;
  room: number | null;
  title: string;
  form: boolean;
  canNavigate: boolean;
  explicitHeader?: boolean;
  onBack?: () => void;
  children: ReactNode;
};

/** Shared pane frame for the composer. The host owns drafts and navigation. */
export function ComposerMenuShell({
  rootRef, bodyRef, room, title, form, canNavigate, explicitHeader, onBack, children,
}: ComposerMenuShellProps) {
  return (
    <div
      ref={rootRef}
      className="dc-composer-menu aui-composer-trigger-popover absolute inset-x-0 bottom-full z-50 mb-1 w-full overflow-hidden rounded-none border"
      style={room === null ? undefined : ({ "--dc-menu-room": `${room}px` } as CSSProperties)}
      data-thread-skin="digichat"
      data-embed-settings
      data-embed-composer-menu
      role={form ? "dialog" : "menu"}
      aria-label={title}
    >
      {explicitHeader ? (
        <div className="border-hair text-ink-mute flex min-h-7 items-center gap-2 border-b px-2 font-mono text-xs">
          {onBack ? (
            <button
              type="button"
              role={form ? undefined : "menuitem"}
              aria-label="Back"
              data-composer-menu-back
              className="hover:bg-surface-2 focus-visible:outline-ink inline-flex size-6 cursor-pointer items-center justify-center"
              onClick={onBack}
            >
              <span aria-hidden>←</span>
            </button>
          ) : null}
          <span>{title}</span>
        </div>
      ) : null}
      <div className="relative min-h-0">
        <div
          ref={bodyRef}
          className="dc-composer-menu-body flex max-h-[min(50vh,22rem,var(--dc-menu-room,22rem))] flex-col overflow-y-auto pt-0.5 pb-1.5"
        >
          {children}
        </div>
        <MenuScrollbar targetRef={bodyRef} />
      </div>
      <div className="text-ink-mute px-3 py-1 font-mono text-[0.68rem]">
        {explicitHeader ? "" : `${title} · `}
        {canNavigate ? "↑↓ navigate · ⏎/→ submit · " : ""}
        {onBack && !form ? "← back · " : ""}esc close
      </div>
    </div>
  );
}

export function ComposerMenuHeading({ label, value }: { label: string; value?: string }) {
  return (
    <div
      role="presentation"
      className="text-ink-mute flex items-baseline gap-2 px-2 pt-2 pb-0.5 text-[11px] uppercase tracking-wide"
    >
      <span>{label}</span>
      {value ? <span className="normal-case tracking-normal">{value}</span> : null}
    </div>
  );
}

type ComposerMenuRowProps = Omit<ComponentPropsWithoutRef<"button">, "children" | "value"> & {
  label: string;
  value?: string;
  detail?: string;
  detailId?: string;
  /**
   * Keep the description visible on every row, not just the selected one.
   * @deprecated Kept for consumers of the public `@digithings-ai/ui/chat/composer-menu`
   * export. Prefer `detailVisible` (controlled) or the default selected-row disclosure.
   */
  alwaysShowDetail?: boolean;
  /** Controlled description visibility (e.g. hover/focus-only tool rows). */
  detailVisible?: boolean;
  /** Read-only plain row: renders a non-button menuitem with no expand affordance. */
  plain?: boolean;
  selected?: boolean;
  checked?: boolean;
  checkbox?: boolean;
  exclusive?: boolean;
  expanded?: boolean;
  showToggleMark?: boolean;
  monospace?: boolean;
  branch?: string;
};

export function ComposerMenuRow({
  label, value, detail, detailId, alwaysShowDetail, detailVisible, plain, selected, checked, checkbox, exclusive,
  expanded, showToggleMark, monospace, branch, onMouseLeave, ...button
}: ComposerMenuRowProps) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView({ block: "nearest" });
  }, [selected]);
  const showDetail = Boolean(
    detail && (detailVisible !== undefined ? detailVisible : selected || alwaysShowDetail),
  );
  const mark = checked && (exclusive || showToggleMark);
  const inner = (
    <>
      {branch ? (
        <span
          data-slot="tools-tree-branch"
          className="text-ink-mute shrink-0 ps-3 font-mono whitespace-pre"
          aria-hidden
        >
          {branch}
        </span>
      ) : null}
      <span className={`min-w-0 flex-1 font-medium break-words [overflow-wrap:anywhere]${monospace ? " font-mono" : ""}`}>
        {label}
      </span>
      {value || mark || expanded !== undefined ? (
        <span
          data-slot="palette-value"
          className="text-ink-mute ml-auto flex min-w-0 max-w-[45%] items-center justify-end gap-2 truncate text-right text-xs"
        >
          {value ? <span className="truncate">{value}</span> : null}
          {expanded !== undefined ? <span aria-hidden>{expanded ? "▾" : "▸"}</span> : null}
          {mark ? (
            <span data-slot="dropdown-menu-radio-item-indicator" className="inline-flex shrink-0">
              <span className="aui-menu-mark inline-flex shrink-0" aria-hidden>
                {[0, 1, 0, 1, 1, 1, 0, 1, 0].map((on, cell) => (
                  <span key={cell} className={on ? "aui-menu-mark-cell is-on" : "aui-menu-mark-cell"} />
                ))}
              </span>
            </span>
          ) : null}
        </span>
      ) : null}
    </>
  );
  return (
    <div
      className="flex flex-col"
      onMouseLeave={onMouseLeave as ComponentPropsWithoutRef<"div">["onMouseLeave"]}
    >
      {plain ? (
        <div
          id={button.id}
          role="menuitem"
          tabIndex={button.tabIndex ?? -1}
          aria-label={button["aria-label"]}
          aria-selected={button["aria-selected"]}
          aria-describedby={showDetail ? detailId : undefined}
          data-cursor={selected ? "true" : undefined}
          data-plain-row="true"
          data-slot="composer-menu-row"
          className="flex w-full items-center gap-2 px-2 py-1 text-start text-sm outline-none"
          onMouseEnter={button.onMouseEnter as ComponentPropsWithoutRef<"div">["onMouseEnter"]}
          onMouseMove={button.onMouseMove as ComponentPropsWithoutRef<"div">["onMouseMove"]}
          onPointerDown={button.onPointerDown as ComponentPropsWithoutRef<"div">["onPointerDown"]}
          onClick={button.onClick as ComponentPropsWithoutRef<"div">["onClick"]}
          onFocus={button.onFocus as ComponentPropsWithoutRef<"div">["onFocus"]}
          onBlur={button.onBlur as ComponentPropsWithoutRef<"div">["onBlur"]}
          onKeyDown={button.onKeyDown as ComponentPropsWithoutRef<"div">["onKeyDown"]}
          ref={ref as RefObject<HTMLDivElement>}
        >
          {inner}
        </div>
      ) : (
        <button
          {...button}
          type="button"
          role={checkbox ? "menuitemcheckbox" : exclusive ? "menuitemradio" : "menuitem"}
          aria-checked={checked}
          aria-expanded={expanded}
          aria-describedby={showDetail ? detailId : undefined}
          data-cursor={selected ? "true" : undefined}
          data-slot="composer-menu-row"
          className="flex w-full cursor-pointer items-center gap-2 px-2 py-1 text-start text-sm outline-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-current"
          ref={ref as RefObject<HTMLButtonElement>}
        >
          {inner}
        </button>
      )}
      {showDetail ? (
        <p
          id={detailId}
          data-slot="palette-detail"
          className={`text-ink-mute px-2 pb-1 text-xs leading-tight ${alwaysShowDetail || detailVisible !== undefined ? "break-words" : "truncate"}`}
        >
          {detail}
        </p>
      ) : null}
    </div>
  );
}

export function ComposerMenuSuggestion({
  highlighted, ...button
}: ComponentPropsWithRef<"button"> & { highlighted: boolean }) {
  return (
    <button
      {...button}
      className={`hover:bg-surface-2/50 flex w-full cursor-pointer items-baseline justify-between gap-4 rounded-none px-3 py-1.5 text-start text-sm outline-none outline-offset-[-1px] ${highlighted ? "bg-surface-2/50" : ""}`}
    />
  );
}

function MenuScrollbar({ targetRef }: { targetRef: RefObject<HTMLDivElement | null> }) {
  const [thumb, setThumb] = useState<{ top: number; height: number } | null>(null);

  useEffect(() => {
    const el = targetRef.current;
    if (!el) return;
    const update = () => {
      const { scrollTop, scrollHeight, clientHeight } = el;
      if (scrollHeight <= clientHeight + 1) {
        setThumb(null);
        return;
      }
      const height = Math.max(12, Math.round((clientHeight / scrollHeight) * clientHeight));
      const maxTop = clientHeight - height;
      const maxScroll = scrollHeight - clientHeight;
      setThumb({
        top: maxScroll > 0 ? Math.round((scrollTop / maxScroll) * maxTop) : 0,
        height,
      });
    };
    update();
    el.addEventListener("scroll", update, { passive: true });
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    observer?.observe(el);
    const mutations = typeof MutationObserver === "undefined" ? null : new MutationObserver(update);
    mutations?.observe(el, { childList: true, subtree: true });
    return () => {
      el.removeEventListener("scroll", update);
      observer?.disconnect();
      mutations?.disconnect();
    };
  }, [targetRef]);

  if (!thumb) return null;

  const startDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    const el = targetRef.current;
    if (!el) return;
    event.preventDefault();
    const startY = event.clientY;
    const startScroll = el.scrollTop;
    const maxScroll = el.scrollHeight - el.clientHeight;
    const track = el.clientHeight - thumb.height;
    const move = (e: PointerEvent) => {
      if (track <= 0) return;
      el.scrollTop = startScroll + ((e.clientY - startY) / track) * maxScroll;
    };
    const end = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end, { once: true });
  };

  return (
    <div className="dc-composer-menu-scroll" aria-hidden>
      <div
        className="dc-composer-menu-thumb"
        style={{ top: thumb.top, height: thumb.height }}
        onPointerDown={startDrag}
      />
    </div>
  );
}
