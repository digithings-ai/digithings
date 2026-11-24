/**
 * Deterministic stand-in for the digivoice CLI, so a recorded frame never
 * depends on a live backend (DIG-2698, ADR D7: recorded frames, not live
 * sockets).
 *
 * The exporter points the client at this script through DIGIVOICE_BIN. The
 * client resolves its CLI prefix when it spawns (`src/read.ts`), so setting
 * DIGIVOICE_BIN before the app module loads is enough.
 */
/**
 * The settings the real CLI dumps at the top level. `settings_public_dict` in
 * digivoice/src/digivoice/settings.py returns `settings.model_dump()` with
 * `paths`, `hotkeys`, `presets` and `rewrite_model_hint` added as siblings, and
 * the client reads that flat shape (`stripMeta` in read.ts). This fixture used
 * to nest everything under a `settings` key, so every pane value read
 * "(unset)" — the golden frame only cropped the home card, which shows paths.
 */
const SETTINGS = {
  stt_model: "ggml-base.en",
  tts_voice: "auto",
  rewrite_enabled: true,
  rewrite_preset: "email",
  rewrite_model: "llama3.2",
  rewrite_runner: "auto",
  rewrite_auto_route: true,
  rewrite_app_routes: { mail: "email", messages: "sms" },
  rewrite_timeout_seconds: 30,
  paste_on_stop: true,
  word_detection: true,
  spelling_detection: false,
  live_banner: true,
  banner_position: "top-center",
  banner_animations: true,
  theme_mode: "dark",
  theme_palette: "digithings",
};

const SETUP = {
  ...SETTINGS,
  paths: {
    data_dir: "/tmp/digivoice",
    models_dir: "/tmp/digivoice/models",
    recordings_dir: "/tmp/digivoice/recordings",
    history_file: "/tmp/digivoice/history.jsonl",
    settings_file: "/tmp/digivoice/settings.json",
  },
  hotkeys: { dict_toggle: "right-option", speak_selection: "right-option+s", cancel: "escape" },
  presets: { email: "professional email", sms: "short text" },
  rewrite_model_hint: "llama3.2",
  // Mirrors `SETUP_MENU`, `MODEL_FIELDS`, `POSTPROCESS_FIELDS` and
  // `FEATURE_FIELDS` in digivoice/src/digivoice/setup.py. It had drifted: it
  // still advertised "Models (STT / TTS / rewrite)" with no Post-process entry,
  // which is the menu the old index-coupled rail mis-routed. A fixture that
  // disagrees with the CLI it stands in for bakes the bug into the golden frame.
  setup_menu: ["Models (STT / TTS)", "Post-process (rewrite + auto-route)", "Features (paste, banner, detection)", "Hotkeys (docs)", "Review & save", "Doctor (run health checks)", "Quit"],
  model_fields: ["stt_model", "tts_voice"],
  postprocess_fields: ["rewrite_enabled", "rewrite_preset", "rewrite_model", "rewrite_runner", "rewrite_auto_route", "rewrite_app_routes", "rewrite_timeout_seconds"],
  feature_fields: ["paste_on_stop", "word_detection", "spelling_detection", "live_banner", "banner_position", "banner_animations", "theme_mode", "theme_palette"],
  hardware_recommendations: {
    tiers: [{ tier: "cpu", model: "ggml-base.en", note: "default" }],
    pointer: "see epic #4939",
  },
};

const args = process.argv.slice(2);

if (args[0] === "setup" && args.includes("--json")) {
  process.stdout.write(JSON.stringify(SETUP));
  process.exit(0);
}

if (args[0] === "doctor") {
  process.stdout.write("[ok] digivoice  /tmp/digivoice\nresult: ok\n");
  process.exit(0);
}

if (args[0] === "history" && args.includes("--json")) {
  process.stdout.write(
    JSON.stringify({ file: "/tmp/digivoice/history.jsonl", present: true, count: 1, total: 1, entries: [{ ts: "2026-10-22T00:00:00Z", kind: "note", text: "hello", wav: null }] }),
  );
  process.exit(0);
}

if (args[0] === "status") {
  process.stdout.write(JSON.stringify({ session: "s", kind: "idle", state: "idle", text: "ready", detail: "", updated_ms: 0, pid: 1 }));
  process.exit(0);
}

if (args[0] === "settings" && args.includes("--json")) {
  process.stdout.write(JSON.stringify(SETTINGS));
  process.exit(0);
}

process.stderr.write(`unknown command: ${args.join(" ")}\n`);
process.exit(1);