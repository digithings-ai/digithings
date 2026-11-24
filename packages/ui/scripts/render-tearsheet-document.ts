/**
 * Static tearsheet-document renderer — TearsheetData-family JSON in, A4 PDF
 * out. The host-side print path (digiquant paper-update L1, 2026-11-23):
 * no browser app, no window.print — this script renders the document to
 * static markup (renderToStaticMarkup, the same server-render path the
 * family's render tests exercise) and hands one standalone HTML file to
 * headless Chrome via --print-to-pdf. Screenshot mode is deliberately NOT
 * used: --print-to-pdf is the verified-on-this-Mac route (it reproduced the
 * 17 Nov A4 reference to 24 bytes); headless screenshots fail here.
 *
 * Run (bun executes TS directly):
 *   bun packages/ui/scripts/render-tearsheet-document.ts \
 *     --fixture <payload.json> --out <dir> \
 *     [--strategies prof-adams-rsps] [--name update] [--chrome <path>]
 *
 * The paper adapter's own output directory is accepted directly — no manual
 * reshaping between the two leaves:
 *   bun packages/ui/scripts/render-tearsheet-document.ts \
 *     --adapter <dir with portfolio.json + books/*.json> --out <dir>
 * (the `fromTearsheetData` bridge in document-model.ts does the mapping).
 *
 * Output: <out>/<name>.html (kept for inspection) and <out>/<name>.pdf.
 * The payload stays read-only: this script never touches a database.
 */
import { spawnSync } from "node:child_process";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  buildTearsheetDocument,
  fromTearsheetData,
  TearsheetDocument,
  type PaperBookJson,
  type PaperPortfolioJson,
  type TearsheetDocumentPayload,
} from "../src/components/finance-tearsheet/index";

const HERE = dirname(fileURLToPath(import.meta.url));
const UI = resolve(HERE, "..");

const CHROME_DEFAULT =
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

interface Args {
  fixture?: string;
  adapter?: string;
  out: string;
  strategies?: string[];
  name: string;
  chrome: string;
}

function parseArgs(argv: string[]): Args {
  const out: Partial<Args> = { name: "tearsheet-document" };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--fixture") out.fixture = argv[++i];
    else if (a === "--adapter") out.adapter = argv[++i];
    else if (a === "--out") out.out = argv[++i];
    else if (a === "--name") out.name = argv[++i];
    else if (a === "--chrome") out.chrome = argv[++i];
    else if (a === "--strategies") out.strategies = (argv[++i] ?? "").split(",").map((s) => s.trim()).filter(Boolean);
    else throw new Error(`unknown argument: ${a}`);
  }
  if (!out.fixture && !out.adapter) {
    throw new Error("--fixture <payload.json> or --adapter <dir> is required");
  }
  if (out.fixture && out.adapter) throw new Error("pass --fixture or --adapter, not both");
  if (!out.out) throw new Error("--out <dir> is required");
  out.chrome = out.chrome ?? CHROME_DEFAULT;
  return out as Args;
}

function readCss(rel: string): string {
  return readFileSync(resolve(UI, rel), "utf8");
}

/** Read the paper adapter's output directory: portfolio.json + books/*.json. */
function readAdapterDir(dir: string): TearsheetDocumentPayload {
  const root = resolve(dir);
  const portfolio = JSON.parse(
    readFileSync(join(root, "portfolio.json"), "utf8"),
  ) as PaperPortfolioJson;
  const booksDir = join(root, "books");
  const books = readdirSync(booksDir)
    .filter((f) => f.endsWith(".json"))
    .sort()
    .map((f) => JSON.parse(readFileSync(join(booksDir, f), "utf8")) as PaperBookJson);
  if (books.length === 0) {
    throw new Error(`adapter dir has no books/*.json: ${booksDir}`);
  }
  return fromTearsheetData({ portfolio, books });
}

function main(): void {
  const args = parseArgs(process.argv.slice(2));
  const payload = args.adapter
    ? readAdapterDir(args.adapter)
    : (JSON.parse(readFileSync(args.fixture!, "utf8")) as TearsheetDocumentPayload);

  // Optional page filter: the payload carries every book; an update may
  // render a subset (the 2-page evidence render is portfolio + one book).
  const filtered: TearsheetDocumentPayload = args.strategies
    ? { ...payload, strategies: payload.strategies.filter((s) => args.strategies!.includes(s.strategy)) }
    : payload;
  if (args.strategies && filtered.strategies.length !== args.strategies.length) {
    const missing = args.strategies.filter(
      (id) => !filtered.strategies.some((s) => s.strategy === id),
    );
    throw new Error(`unknown strategies in payload: ${missing.join(", ")}`);
  }

  const model = buildTearsheetDocument(filtered);
  const markup = renderToStaticMarkup(createElement(TearsheetDocument, { model }));

  // One standalone HTML document: the swappable token file first, then the
  // adopted family sheet + its overlay sheet (the reference-line grammar —
  // .ts-ref-line/.ts-ref-dashed/.ts-ref-tone-* — lives there), then the
  // document sheet.
  const css =
    readCss("src/styles/tearsheet-document-tokens.css") +
    "\n" +
    readCss("src/styles/finance-tearsheet.css") +
    "\n" +
    readCss("src/styles/finance-tearsheet-overlay.css") +
    "\n" +
    readCss("src/styles/tearsheet-document.css");

  const html =
    `<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">` +
    `<title>${model.title} · ${model.asOf}</title>` +
    `<style>${css}</style></head>\n<body>${markup}</body></html>\n`;

  mkdirSync(args.out, { recursive: true });
  const htmlPath = resolve(args.out, `${args.name}.html`);
  const pdfPath = resolve(args.out, `${args.name}.pdf`);
  writeFileSync(htmlPath, html);

  const chrome = spawnSync(
    args.chrome,
    [
      "--headless=new",
      "--disable-gpu",
      "--no-pdf-header-footer",
      `--print-to-pdf=${pdfPath}`,
      htmlPath,
    ],
    { stdio: "inherit" },
  );
  if (chrome.error) throw chrome.error;
  if (chrome.status !== 0) throw new Error(`chrome --print-to-pdf exited ${chrome.status}`);

  const pages = model.pages.length;
  console.log(
    `rendered ${pages} page${pages === 1 ? "" : "s"} -> ${pdfPath} (html: ${htmlPath})`,
  );
}

main();
