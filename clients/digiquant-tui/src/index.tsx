import { createCliRenderer } from "@opentui/core";
import { createRoot } from "@opentui/react";
import { App } from "./app";

// Parked: a digichat terminal tab is not built. See README.md.

export const APP_NAME = "digiquant-tui";

export const USAGE = `${APP_NAME} — terminal client for the digiquant desk

Usage:
  bun src/index.tsx [path]

No flag is required. A catalog path (for example /brief) opens that page on
launch.

  -h, --help     Show this help, then exit.
  -V, --version  Print ${APP_NAME} <version>, then exit.

Environment:
  DQ_API_URL  Dashboard API base URL (default http://127.0.0.1:8788).

Keys for day one:
  ↑ ↓        change page
  → / tab    focus a block
  r          retry after the dashboard comes back
  q          quit
`;

export type CliDecision =
  | { kind: "tui" }
  | { kind: "help" }
  | { kind: "version" }
  | { kind: "error"; flag: string };

/** Pure: decide what the command line means, without a terminal or a file read. */
export function parseCliArgs(args: string[]): CliDecision {
  const known = new Set(["-h", "--help", "-V", "--version"]);
  const unknown = args.find((arg) => arg.startsWith("-") && !known.has(arg));
  if (unknown) return { kind: "error", flag: unknown };
  if (args.includes("-h") || args.includes("--help")) return { kind: "help" };
  if (args.includes("-V") || args.includes("--version")) return { kind: "version" };
  return { kind: "tui" };
}

/** The version is this package's own, never the monorepo's. */
export async function packageVersion(): Promise<string> {
  const pkg = await Bun.file(new URL("../package.json", import.meta.url)).json();
  return String(pkg.version);
}

export type CliOutput = { stream: "stdout" | "stderr"; text: string; code: number };

/** Resolve a decision into output. `null` means the ordinary TUI starts. */
export async function resolveCli(args: string[]): Promise<CliOutput | null> {
  const decision = parseCliArgs(args);
  if (decision.kind === "tui") return null;
  if (decision.kind === "help") return { stream: "stdout", text: USAGE, code: 0 };
  if (decision.kind === "version") {
    return { stream: "stdout", text: `${APP_NAME} ${await packageVersion()}\n`, code: 0 };
  }
  return {
    stream: "stderr",
    text: `unknown flag "${decision.flag}"\n${USAGE}`,
    code: 1,
  };
}

if (import.meta.main) {
  const output = await resolveCli(process.argv.slice(2));
  if (output) {
    (output.stream === "stderr" ? process.stderr : process.stdout).write(output.text);
    process.exit(output.code);
  }
  const renderer = await createCliRenderer({ exitOnCtrlC: true });
  createRoot(renderer).render(<App />);
}
