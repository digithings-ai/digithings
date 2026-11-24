import { apiBase } from "./api";
import { writeFile } from "node:fs/promises";
import type { SubmitEvent } from "@opentui/core";
import { useKeyboard, useRenderer, useTerminalDimensions } from "@opentui/react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Manifest } from "../../../packages/contract/src/desk-manifest";
import { WEB_SLOTS } from "./web-slots";
import { BLOCKS, layoutFor, layoutMatchesPage, pageByPath } from "./catalog";
import {
  COMMAND_LIMIT,
  deskChoices,
  deskIndex,
  isPublicPage,
  publicRailPaths,
  publicRailRows,
  searchCommandPages,
  type CommandHit,
} from "./command";
import { COLS, ROWS, nudge, type Layout } from "./grid";
import { fitFooter } from "./footer";
import { narrowLayout } from "./layout";
import { MARK_COLS, MARK_ROWS, REVEAL_MS, glintCell, markDirection, markElapsed, markLines, revealedColumns } from "./mark";
import type { DeskThread } from "./chat-model";
import { BriefPage } from "./pages/brief";
import { ChatPage } from "./pages/chat";
import { PipelinePage } from "./pages/pipeline";
import { PortfolioPages, isPortfolioPath } from "./pages/portfolio";
import { StrategiesPages } from "./pages/strategies";
import { deskForPath, loadManifest } from "./manifest";
import { railLine, stepRailCols, RAIL_COLS_DEFAULT } from "./rail";
import { readBlock, type ReadResult } from "./read";
import { BG, DANGER, DOWN, HAIR, HAIR_STRONG, INK, MUTE, SOFT, SOLID, UP, WARN, WASH } from "./theme";
import { asOfStatus, stateLines, stateTone } from "./format";
import { shouldRetry } from "./retry";

const STATUS = process.env.DQ_TUI_STATUS;

export type AppProps = {
  /** Test seam: use this manifest and skip the network. */
  initialManifest?: Manifest;
};

type Key = { name?: string; shift?: boolean; sequence?: string };

const share = (cells: number, total: number): `${number}%` => `${(cells / total) * 100}%` as `${number}%`;

const STRATEGY_PATHS = new Set(["/strategies", "/strategies/detail", "/strategies/deploy"]);
const WEB_ONLY = new Set<string>(WEB_SLOTS.map((slot) => slot.path));
const INK_FOR = { ink: INK, mute: MUTE, warn: WARN, danger: DANGER } as const;

function PixelMark() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(timer);
  }, []);
  const elapsed = markElapsed(now);
  const revealing = elapsed < REVEAL_MS;
  const lines = markLines(revealedColumns(elapsed));
  const glint = glintCell(elapsed);
  return (
    <box width={MARK_COLS} height={MARK_ROWS} flexDirection="column">
      {lines.map((line, row) => (
        <text key={row}>
          {[...line].map((ch, col) => {
            const glinting = glint !== null && glint.row === row && glint.col === col;
            const fg = glinting
              ? INK
              : revealing && ch !== " "
                ? markDirection(row, col) === "up"
                  ? UP
                  : DOWN
                : INK;
            return (
              <span key={col} fg={fg}>
                {ch}
              </span>
            );
          })}
        </text>
      ))}
    </box>
  );
}

function DeskList({
  manifest,
  current,
  cursor,
  onPick,
}: {
  manifest: Manifest;
  current: string;
  cursor: number;
  onPick: (id: string) => void;
}) {
  return (
    <box width="100%" border borderColor={HAIR_STRONG} backgroundColor={SOLID} flexDirection="column">
      {deskChoices(manifest).map((choice, index) => {
        const on = index === cursor;
        const here = choice.id === current;
        return (
          <box
            key={choice.id}
            flexDirection="column"
            backgroundColor={on ? WASH : BG}
            onMouseDown={() => onPick(choice.id)}
          >
            <box height={1} paddingLeft={1} paddingRight={1} overflow="hidden">
              <text fg={on || here ? INK : SOFT}>{`${here ? "▸ " : "  "}${choice.label}`}</text>
            </box>
            <box height={1} paddingLeft={1} paddingRight={1} overflow="hidden">
              <text fg={MUTE}>{choice.blurb}</text>
            </box>
          </box>
        );
      })}
    </box>
  );
}

function PathHits({
  hits,
  selected,
  onPick,
}: {
  hits: CommandHit[];
  selected: number;
  onPick: (path: string) => void;
}) {
  if (hits.length === 0) {
    return (
      <box height={1} paddingLeft={1} border borderColor={HAIR_STRONG} backgroundColor={SOLID}>
        <text fg={MUTE}>no matching pages</text>
      </box>
    );
  }
  return (
    <box width="100%" border borderColor={HAIR_STRONG} backgroundColor={SOLID} flexDirection="column">
      {hits.map((item, index) => (
        <box
          key={item.path}
          height={1}
          paddingLeft={1}
          paddingRight={1}
          flexDirection="row"
          backgroundColor={index === selected ? WASH : BG}
          overflow="hidden"
          onMouseDown={() => onPick(item.path)}
        >
          <text fg={index === selected ? INK : SOFT}>{item.path}</text>
          <box flexGrow={1} />
          <text fg={MUTE}>{item.label}</text>
        </box>
      ))}
    </box>
  );
}

/** The rail's narrow stand-in: one line naming the page and the walker's place.
 *  `↑`/`↓` still move between pages through the same branch as the full rail.
 *  No border: a one-row box with a bottom rule would spend its row on the rule. */
function PageSelector({ path, index, count }: { path: string; index: number; count: number }) {
  return (
    <box
      height={1}
      paddingLeft={1}
      paddingRight={1}
      backgroundColor={SOLID}
      flexDirection="row"
      flexShrink={0}
      overflow="hidden"
    >
      <text fg={MUTE}>{`↑↓ pages ${index + 1}/${count}`}</text>
      <box flexGrow={1} />
      <text fg={INK}>{path}</text>
    </box>
  );
}

function canOpen(manifest: Manifest | null, path: string): boolean {
  if (!manifest || !isPublicPage(path)) return false;
  return deskChoices(manifest).some((desk) => publicRailPaths(manifest, desk.id).includes(path));
}

function isWebSlot(manifest: Manifest | null, path: string): boolean {
  return WEB_ONLY.has(path) && canOpen(manifest, path);
}

/** Dedicated pages paint themselves. Any other public catalog path keeps the grid. */
function isCatalogPath(manifest: Manifest | null, path: string): boolean {
  if (!canOpen(manifest, path) || isWebSlot(manifest, path)) return false;
  if (path === "/brief" || path === "/pipeline") return false;
  if (isPortfolioPath(path) || STRATEGY_PATHS.has(path)) return false;
  return true;
}

function mountedView(path: string) {
  if (path === "/brief") return <BriefPage />;
  if (isPortfolioPath(path)) return <PortfolioPages path={path} api={apiBase()} />;
  if (path === "/pipeline") return <PipelinePage api={apiBase()} />;
  if (STRATEGY_PATHS.has(path)) return <StrategiesPages path={path} api={apiBase()} />;
  return null;
}

function publicDeskId(manifest: Manifest, path: string): string {
  const owner = deskForPath(manifest, path);
  return deskChoices(manifest).find((desk) => desk.id === owner)?.id ?? deskChoices(manifest)[0]?.id ?? "baseline";
}

export function App({ initialManifest }: AppProps = {}) {
  const renderer = useRenderer();
  const { width: termWidth } = useTerminalDimensions();
  const compact = narrowLayout(termWidth);
  const [manifest, setManifest] = useState<Manifest | null>(initialManifest ?? null);
  const [manifestReady, setManifestReady] = useState(initialManifest !== undefined);
  const [unavailable, setUnavailable] = useState<string | null>(null);
  const start = "/brief";
  const [path, setPath] = useState(start);
  const [desk, setDesk] = useState(() => (initialManifest ? publicDeskId(initialManifest, start) : "baseline"));
  const [layout, setLayout] = useState<Layout>(() => layoutFor(start));
  const [focus, setFocus] = useState(-1);
  const [mode, setMode] = useState<"desk" | "path">("desk");
  const [draft, setDraft] = useState("");
  const [hitIndex, setHitIndex] = useState(0);
  const [deskOpen, setDeskOpen] = useState(false);
  const [deskCursor, setDeskCursor] = useState(() =>
    initialManifest ? deskIndex(initialManifest, publicDeskId(initialManifest, start)) : 0,
  );
  const [railCols, setRailCols] = useState(RAIL_COLS_DEFAULT);
  const [chatThreads, setChatThreads] = useState<DeskThread[]>([]);
  const [chatActive, setChatActive] = useState<string | undefined>();
  const [chatTyping, setChatTyping] = useState(false);
  const [note, setNote] = useState("");
  const [reads, setReads] = useState<Record<string, ReadResult>>({});
  /** Bumped by `r`: one reload of the manifest and one fresh set of page reads. */
  const [reloadToken, setReloadToken] = useState(0);

  const pathRef = useRef(path);
  const deskRef = useRef(desk);
  const layoutRef = useRef(layout);
  const focusRef = useRef(focus);
  const modeRef = useRef(mode);
  const draftRef = useRef(draft);
  const hitIndexRef = useRef(hitIndex);
  const deskOpenRef = useRef(deskOpen);
  const deskCursorRef = useRef(deskCursor);
  const manifestRef = useRef(manifest);
  const catalogRef = useRef(true);
  const chatTypingRef = useRef(false);
  const setTyping = useCallback((on: boolean) => {
    chatTypingRef.current = on;
    setChatTyping(on);
  }, []);
  pathRef.current = path;
  deskRef.current = desk;
  layoutRef.current = layout;
  focusRef.current = focus;
  modeRef.current = mode;
  draftRef.current = draft;
  hitIndexRef.current = hitIndex;
  deskOpenRef.current = deskOpen;
  deskCursorRef.current = deskCursor;
  manifestRef.current = manifest;

  useEffect(() => {
    if (initialManifest !== undefined) {
      setManifest(initialManifest);
      setManifestReady(true);
      setUnavailable(null);
      return;
    }
    let cancel = false;
    void loadManifest({ apiBase: apiBase() }).then((result) => {
      if (cancel) return;
      if (result.ok) {
        setManifest(result.manifest);
        setUnavailable(null);
        const arg = process.argv.find((entry) => entry.startsWith("/") && canOpen(result.manifest, entry));
        if (arg) {
          const owner = publicDeskId(result.manifest, arg);
          pathRef.current = arg;
          deskRef.current = owner;
          setPath(arg);
          setDesk(owner);
          setLayout(layoutFor(arg));
          setDeskCursor(deskIndex(result.manifest, owner));
        } else {
          setDesk(publicDeskId(result.manifest, pathRef.current));
        }
      } else {
        setManifest(null);
        setUnavailable(result.reason);
      }
      setManifestReady(true);
    });
    return () => {
      cancel = true;
    };
  }, [initialManifest, reloadToken]);

  const page = pageByPath(path);
  catalogRef.current = isCatalogPath(manifest, path);
  const aligned = page ? layoutMatchesPage(path, layout) : false;
  const shown = aligned ? layout : layoutFor(path);
  const shownReads = aligned ? reads : {};
  const shownFocus = aligned ? focus : -1;
  const rows = manifest ? publicRailRows(manifest, desk) : [];
  const railPages = manifest ? publicRailPaths(manifest, desk) : [];
  const hits =
    manifest && mode === "path" ? searchCommandPages(manifest, draft, desk).slice(0, COMMAND_LIMIT) : [];
  const selectedHit = hits.length ? Math.min(hitIndex, hits.length - 1) : 0;
  const deskLabelText =
    (manifest && deskChoices(manifest).find((choice) => choice.id === desk)?.label) || "Baseline";

  const openPath = (next: string) => {
    const live = manifestRef.current;
    if (!live || !canOpen(live, next) || next === pathRef.current) return;
    const owner = publicDeskId(live, next);
    const placements = layoutFor(next);
    pathRef.current = next;
    deskRef.current = owner;
    layoutRef.current = placements;
    focusRef.current = -1;
    setPath(next);
    setDesk(owner);
    setLayout(placements);
    setFocus(-1);
    setReads({});
    setNote("");
  };

  const chooseDesk = (id: string) => {
    const live = manifestRef.current;
    if (!live || !deskChoices(live).some((choice) => choice.id === id)) return;
    setDeskOpen(false);
    if (id === deskRef.current) return;
    const home = publicRailPaths(live, id)[0];
    if (home) openPath(home);
  };

  const openHit = (next: string) => {
    openPath(next);
    setMode("desk");
    setDraft("");
    setHitIndex(0);
    hitIndexRef.current = 0;
    setDeskOpen(false);
  };

  const startPath = () => {
    setMode("path");
    setDeskOpen(false);
    setDraft("");
    setHitIndex(0);
    draftRef.current = "";
    hitIndexRef.current = 0;
    setNote("");
  };

  const startDesk = () => {
    const live = manifestRef.current;
    setMode("desk");
    setDraft("");
    setHitIndex(0);
    if (live) setDeskCursor(deskIndex(live, deskRef.current));
    setDeskOpen(true);
  };

  const onDraft = (value: string) => {
    draftRef.current = value;
    hitIndexRef.current = 0;
    setDraft(value);
    setHitIndex(0);
  };

  useEffect(() => {
    if (!isCatalogPath(manifest, path)) return;
    const placements = layoutFor(path);
    setLayout(placements);
    setFocus(-1);
    setReads({});
    const ac = new AbortController();
    let cancel = false;
    for (const placement of placements) {
      const def = BLOCKS[placement.id];
      void readBlock(apiBase(), def.route, def.kind, ac.signal).then((result) => {
        if (cancel) return;
        setReads((prev) => ({ ...prev, [placement.id]: result }));
      });
    }
    return () => {
      cancel = true;
      ac.abort();
    };
  }, [path, manifest, reloadToken]);

  useEffect(() => {
    if (!STATUS) return;
    if (!page || !layoutMatchesPage(path, layout)) return;
    if (layout.some((placement) => !reads[placement.id])) return;
    const payload = {
      path,
      blocks: layout.map((placement) => ({
        id: placement.id,
        route: BLOCKS[placement.id].route,
        status: reads[placement.id].status,
        line: reads[placement.id].lines[0] ?? "",
      })),
    };
    void writeFile(STATUS, JSON.stringify(payload, null, 2));
  }, [STATUS, layout, path, page, reads]);

  useEffect(() => {
    if (path === "/tools/digichat") return;
    setChatThreads([]);
    chatTypingRef.current = false;
    setChatTyping(false);
  }, [path]);

  const onKey = useRef<(key: Key) => void>(() => {});
  onKey.current = (key) => {
    const name = key.name ?? "";
    // One reload per press: a backend still down lands back in the same
    // bounded error state, with no timer or loop. Text fields own their keys.
    if (
      shouldRetry(key, {
        typing: chatTypingRef.current,
        mode: modeRef.current,
        deskOpen: deskOpenRef.current,
      })
    ) {
      setNote("");
      setReloadToken((token) => token + 1);
      return;
    }
    if (chatTypingRef.current && modeRef.current === "desk" && !deskOpenRef.current) {
      if (name === "escape") setTyping(false);
      return;
    }
    if (modeRef.current === "path") {
      if (name === "escape") {
        setMode("desk");
        setDraft("");
        setHitIndex(0);
        return;
      }
      if (name === "up" || name === "down") {
        const live = manifestRef.current;
        if (!live) return;
        const count = searchCommandPages(live, draftRef.current, deskRef.current).slice(0, COMMAND_LIMIT).length;
        if (!count) return;
        const next =
          name === "up"
            ? Math.max(hitIndexRef.current - 1, 0)
            : Math.min(hitIndexRef.current + 1, count - 1);
        hitIndexRef.current = next;
        setHitIndex(next);
      }
      return;
    }
    if (name === "q") {
      renderer.destroy();
      return;
    }
    if (name === "d") {
      if (deskOpenRef.current) {
        setDeskOpen(false);
        return;
      }
      const live = manifestRef.current;
      if (live) setDeskCursor(deskIndex(live, deskRef.current));
      setDeskOpen(true);
      return;
    }
    if (name === "/" || key.sequence === "/") {
      startPath();
      return;
    }
    if (deskOpenRef.current) {
      if (name === "escape") {
        setDeskOpen(false);
        return;
      }
      if (name === "enter") {
        const live = manifestRef.current;
        const choice = live ? deskChoices(live)[deskCursorRef.current] : undefined;
        if (choice) chooseDesk(choice.id);
        return;
      }
      const move = name === "up" || name === "k" ? -1 : name === "down" || name === "j" ? 1 : 0;
      if (move !== 0) {
        const live = manifestRef.current;
        const count = live ? deskChoices(live).length : 0;
        const next = Math.min(Math.max(deskCursorRef.current + move, 0), Math.max(count - 1, 0));
        deskCursorRef.current = next;
        setDeskCursor(next);
      }
      return;
    }
    if (name === "[" || name === "]" || key.sequence === "[" || key.sequence === "]") {
      const wider = name === "]" || key.sequence === "]";
      setRailCols((current) => stepRailCols(current, wider ? 1 : -1));
      return;
    }
    if (name === "escape") {
      setFocus(-1);
      setNote("");
      return;
    }
    if (name === "tab") {
      if (!catalogRef.current) return;
      const count = layoutRef.current.length;
      setFocus((current) => {
        if (key.shift) return current <= 0 ? -1 : current - 1;
        if (current < 0) return count ? 0 : -1;
        return current + 1 >= count ? -1 : current + 1;
      });
      return;
    }
    const dx = name === "left" || name === "h" ? -1 : name === "right" || name === "l" ? 1 : 0;
    const dy = name === "up" || name === "k" ? -1 : name === "down" || name === "j" ? 1 : 0;
    if (dx === 0 && dy === 0) return;
    if (focusRef.current < 0 || !catalogRef.current) {
      if (dy === 0) {
        if (dx > 0 && catalogRef.current && layoutRef.current.length) setFocus(0);
        return;
      }
      const live = manifestRef.current;
      const pages = live ? publicRailPaths(live, deskRef.current) : [];
      const index = pages.indexOf(pathRef.current);
      const next = pages[index + dy];
      if (next) openPath(next);
      return;
    }
    const id = layoutRef.current[focusRef.current]?.id;
    if (!id) return;
    const next = nudge(layoutRef.current, id, dx, dy, Boolean(key.shift));
    if (!next) {
      setNote("no room");
      return;
    }
    setLayout(next);
    setNote(key.shift ? "resized" : "moved");
  };
  useKeyboard((key) => onKey.current(key));

  const go = (raw: string | SubmitEvent) => {
    const live = manifestRef.current;
    const text = typeof raw === "string" ? raw : draftRef.current;
    const found = live ? searchCommandPages(live, text, deskRef.current).slice(0, COMMAND_LIMIT) : [];
    const picked = found[Math.min(hitIndexRef.current, Math.max(found.length - 1, 0))];
    if (!picked) {
      setNote("no such page");
      setMode("desk");
      setDraft("");
      setHitIndex(0);
      return;
    }
    openHit(picked.path);
  };

  const catalog = isCatalogPath(manifest, path);
  const chat = path === "/tools/digichat";
  const undrawn = isWebSlot(manifest, path) && !chat;
  const view = chat ? (
    <ChatPage
      api={apiBase()}
      activeId={chatActive}
      typing={chatTyping}
      onThreads={setChatThreads}
      onActive={setChatActive}
      onTyping={setTyping}
    />
  ) : catalog || undrawn ? null : mountedView(path);
  const selected = catalog && shownFocus >= 0 ? shown[shownFocus] : undefined;
  const footerSegments =
    mode === "path"
      ? ["↑↓ choose", "enter open", "esc"]
      : deskOpen
        ? ["↑↓ desk", "enter", "esc", "d close"]
        : [
            catalog && selected ? "tab block" : "↑↓ page",
            ...(catalog && selected ? ["arrows move", "shift+arrows resize"] : ["→ block"]),
            "[ ] sidebar",
            "d desk",
            "/ path",
            ...(unavailable ? ["r retry"] : []),
            "q quit",
            selected ? `${selected.id} ${selected.x},${selected.y} ${selected.w}×${selected.h}` : path,
            note,
          ].filter(Boolean);
  const footer = fitFooter(
    termWidth - 2,
    footerSegments,
    footerSegments.includes("q quit") ? ["q quit"] : [footerSegments[footerSegments.length - 1] ?? ""],
  );

  return (
    <box width="100%" height="100%" flexDirection="column" backgroundColor={BG}>
      <box flexShrink={0} flexDirection="column" backgroundColor={BG}>
        <box flexDirection="row">
          <box paddingLeft={1} paddingRight={1} flexDirection="row" alignItems="center" flexShrink={0}>
            {/* The word is always text: a screen reader and a copy can read it
                at every width. The braille mark stays as the wide lockup next
                to it; below 64 columns only the text brand remains. */}
            <box paddingRight={compact ? 0 : 1}>
              <text fg={INK}>digiquant</text>
            </box>
            {compact ? null : <PixelMark />}
          </box>
          <box flexGrow={1} flexDirection="column">
            <box height={MARK_ROWS} flexDirection="column" justifyContent="center">
              <box height={1} flexDirection="row" alignItems="center" paddingRight={1}>
                <box paddingRight={2} onMouseDown={() => (deskOpen ? setDeskOpen(false) : startDesk())}>
                  <text fg={SOFT}>{`desk: ${deskLabelText} ▾`}</text>
                </box>
                <box flexGrow={1} onMouseDown={() => startPath()}>
                  {mode === "path" ? (
                    <input
                      flexGrow={1}
                      focused
                      value={draft}
                      placeholder="/ go to…"
                      placeholderColor={MUTE}
                      backgroundColor={BG}
                      textColor={INK}
                      focusedBackgroundColor={WASH}
                      focusedTextColor={INK}
                      onInput={onDraft}
                      onSubmit={go}
                    />
                  ) : (
                    <text fg={INK}>{path}</text>
                  )}
                </box>
              </box>
            </box>
            {deskOpen && manifest ? (
              <DeskList manifest={manifest} current={desk} cursor={deskCursor} onPick={chooseDesk} />
            ) : null}
          </box>
        </box>
        <box height={1} border={["bottom"]} borderColor={HAIR} />
      </box>
      <box flexGrow={1} flexDirection={compact ? "column" : "row"}>
        {compact ? (
          <PageSelector path={path} index={Math.max(0, railPages.indexOf(path))} count={railPages.length} />
        ) : (
        <box width={railCols} border={["right"]} borderColor={HAIR_STRONG} flexDirection="column" flexShrink={0} overflow="hidden">
          <box height={1} paddingLeft={1} border={["bottom"]} borderColor={HAIR} flexDirection="row">
            <text fg={MUTE}>~/pages</text>
            <box flexGrow={1} />
            <box paddingLeft={1} onMouseDown={() => setRailCols((current) => stepRailCols(current, -1))}>
              <text fg={SOFT}>−</text>
            </box>
            <box paddingLeft={1} paddingRight={1} onMouseDown={() => setRailCols((current) => stepRailCols(current, 1))}>
              <text fg={SOFT}>+</text>
            </box>
          </box>
          {manifestReady && unavailable ? (
            <box height={2} paddingLeft={1} paddingRight={1}>
              <text fg={MUTE}>{unavailable}</text>
            </box>
          ) : (
            rows.map((row) =>
              row.kind === "title" ? (
                <box key={row.text} height={1} paddingLeft={1}>
                  <text fg={MUTE}>{row.text}</text>
                </box>
              ) : (
                <box key={row.path} height={1} paddingLeft={1} paddingRight={1} backgroundColor={row.path === path ? WASH : BG}>
                  <text fg={row.path === path ? INK : SOFT}>{railLine(row)}</text>
                </box>
              ),
            )
          )}
          {path === "/tools/digichat" && chatThreads.length > 0 ? (
            <box flexDirection="column">
              <box height={1} paddingLeft={1}>
                <text fg={MUTE}>threads</text>
              </box>
              {chatThreads.map((thread) => (
                <box
                  key={thread.id}
                  height={1}
                  paddingLeft={1}
                  paddingRight={1}
                  backgroundColor={thread.id === chatActive ? WASH : BG}
                  onMouseDown={() => setChatActive(thread.id)}
                >
                  <text fg={thread.id === chatActive ? INK : SOFT}>{`▸ ${thread.title}`}</text>
                </box>
              ))}
            </box>
          ) : null}
        </box>
        )}
        <box flexGrow={1} position="relative" overflow="hidden">
          <box key={`${path}:${reloadToken}`} width="100%" height="100%" position="relative" overflow="hidden">
          {undrawn ? (
            <box paddingLeft={1} paddingTop={1}>
              <text fg={MUTE}>This page is not drawn on the terminal.</text>
            </box>
          ) : (
            (view ??
              shown.map((placement, index) => {
                const def = BLOCKS[placement.id];
                const read = shownReads[placement.id];
                const status = read?.status ?? "loading";
                const lines = read?.lines ?? ["loading…"];
                const on = index === shownFocus;
                const state = stateTone(status);
                const border =
                  on ? INK : state === "danger" ? DANGER : state === "warn" ? WARN : HAIR;
                return (
                  <box
                    key={placement.id}
                    position="absolute"
                    left={share(placement.x - 1, COLS)}
                    top={share(placement.y - 1, ROWS)}
                    width={share(placement.w, COLS)}
                    height={share(placement.h, ROWS)}
                    border
                    borderColor={border}
                    title={def.title}
                    titleColor={on ? INK : MUTE}
                    bottomTitle={asOfStatus(def.route, read?.asOf, read?.dataAsOf).label}
                    overflow="hidden"
                    zIndex={on ? 1 : 0}
                    paddingLeft={1}
                    paddingRight={1}
                  >
                    <text fg={INK_FOR[state]}>{stateLines(status, lines).slice(0, 14).join("\n")}</text>
                  </box>
                );
              }))
          )}
          </box>
          {mode === "path" ? (
            <box position="absolute" top={0} left={0} width="100%" zIndex={8} backgroundColor={SOLID}>
              <PathHits hits={hits} selected={selectedHit} onPick={openHit} />
            </box>
          ) : null}
        </box>
      </box>
      {/* A box with a top border spends its first row on the rule: one row for
          that rule and one for the fitted hints, so the words actually paint. */}
      <box height={2} paddingLeft={1} paddingRight={1} border={["top"]} borderColor={HAIR} flexDirection="row">
        <text fg={MUTE}>{footer}</text>
      </box>
    </box>
  );
}
