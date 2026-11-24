import { expect, test } from "bun:test";
import { APP_NAME, packageVersion, parseCliArgs, resolveCli, USAGE } from "./index";

test("the usage text names the app, both flags, the API variable and day-one keys", () => {
  expect(USAGE).toContain(APP_NAME);
  for (const flag of ["--help", "-h", "--version", "-V"]) expect(USAGE).toContain(flag);
  expect(USAGE).toContain("DQ_API_URL");
  for (const key of ["↑", "↓", "tab", "r", "q"]) expect(USAGE).toContain(key);
  expect(parseCliArgs(["--help"]).kind).toBe("help");
  expect(parseCliArgs(["-h"]).kind).toBe("help");
  expect(parseCliArgs(["--version"]).kind).toBe("version");
  expect(parseCliArgs(["-V"]).kind).toBe("version");
  expect(parseCliArgs(["/brief"]).kind).toBe("tui");
  expect(parseCliArgs([]).kind).toBe("tui");
});

test("--version prints this package's version on one line", async () => {
  const pkg = await Bun.file(new URL("../package.json", import.meta.url)).json();
  const out = await resolveCli(["--version"]);
  expect(out).not.toBeNull();
  expect(out?.stream).toBe("stdout");
  expect(out?.code).toBe(0);
  expect(out?.text.trim()).toBe(`${APP_NAME} ${String(pkg.version)}`);
  expect(out?.text.trim().split("\n")).toHaveLength(1);
  expect(await packageVersion()).toBe(String(pkg.version));
});

test("an unknown flag is refused with usage on stderr and exit 1", async () => {
  expect(parseCliArgs(["--bogus"])).toEqual({ kind: "error", flag: "--bogus" });
  const out = await resolveCli(["--bogus"]);
  expect(out?.stream).toBe("stderr");
  expect(out?.code).toBe(1);
  expect(out?.text).toContain('unknown flag "--bogus"');
  expect(out?.text).toContain(USAGE);
  const help = await resolveCli(["--help"]);
  expect(help?.stream).toBe("stdout");
  expect(help?.code).toBe(0);
  expect(help?.text).toContain(USAGE);
});
