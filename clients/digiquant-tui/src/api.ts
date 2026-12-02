// Shared base URL for the digiquant API used by the TUI pages and probe.
// REF-3400 S01: was copy-pasted in 7 files with two different const names.
// Read on each call. A const taken at import stays on :8788 when another test
// file loads the desk before capture points DQ_API_URL at the fixture.
export function apiBase(): string {
  return (process.env.DQ_API_URL ?? "http://127.0.0.1:8788").replace(/\/+$/, "");
}
