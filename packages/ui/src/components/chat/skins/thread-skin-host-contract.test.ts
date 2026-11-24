import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { DIGICHAT_SKIN_HOST_CONTRACT as contract } from "./thread-skin-host-contract";

const here = dirname(fileURLToPath(import.meta.url));
const read = (rel: string) => readFileSync(join(here, rel), "utf8");

/**
 * The skin host contract stays honest: every descriptor item must still be
 * implemented by the cited source file. If a host drops an accommodation,
 * this test — not a user screenshot — says so.
 */
describe("skin host contract matches the sources", () => {
  it("hosts set the scope marker per skin", () => {
    for (const file of contract.scopeMarker.setBy) {
      const src = read(`../../../../../../apps/digichat/${file}`);
      expect(src).toMatch(/data-thread-skin=\{/);
    }
  });

  it("the host stylesheet scans the kit", () => {
    const css = read(`../../../../../../apps/digichat/${contract.tailwindSources.hostStylesheet}`);
    expect(css).toContain(contract.tailwindSources.sourceDirective);
  });

  it("the host font config provides the mono face variable and the layout applies it", () => {
    // digithings#370: the host config re-exports the shared design loader, so the
    // variable is declared once, in `packages/ui/design/fonts.ts`, and named
    // nowhere else.
    const config = read(`../../../../../../apps/digichat/${contract.fontVariables.hostFontConfig}`);
    expect(config).toMatch(/fontVariables/);
    expect(config).toMatch(/from\s*["']@digithings-ai\/ui\/design\/fonts["']/);
    expect(config).not.toMatch(/next\/font/);
    const loader = read("../../../../../../packages/ui/design/fonts.ts");
    expect(loader).toMatch(
      new RegExp(`variable:\\s*"${contract.fontVariables.variable}"`),
    );
    const layout = read(`../../../../../../apps/digichat/${contract.fontVariables.hostLayout}`);
    expect(layout).not.toMatch(/next\/font/);
    expect(layout).toMatch(/from\s*["']@\/app\/fonts["']/);
    expect(layout).toMatch(/fontVariables/);
  });

  it("the retired-name font alias is a CSS alias, not a second loader", () => {
    // The alias lives beside its readers: chat-aui.css is the only sheet that
    // asks for it, and it is mounted by surfaces that load the app font config
    // without digichat-app-theme.css.
    const sheet = read("../../../styles/chat-aui.css");
    expect(sheet).toMatch(
      new RegExp(`${contract.fontVariables.alias}:\\s*var\\(${contract.fontVariables.variable}`),
    );
    const config = read(`../../../../../../apps/digichat/${contract.fontVariables.hostFontConfig}`);
    expect(config).not.toMatch(new RegExp(contract.fontVariables.alias));
  });

  it("the host client drives the theme dataset and classes", () => {
    const client = read(`../../../../../../apps/digichat/${contract.themeRoot.hostClient}`);
    expect(client).toContain(`dataset.${contract.themeRoot.dataset}`);
    for (const cls of contract.themeRoot.classes) {
      expect(client).toContain(`"${cls}"`);
    }
  });

  it("the host client mounts the prefs host", () => {
    const client = read(`../../../../../../apps/digichat/${contract.prefsHost.hostClient}`);
    expect(client).toContain(contract.prefsHost.hook);
  });

  it("the contract names the package stylesheets (WS1)", () => {
    expect(contract.stylesheets).toContain(
      "@digithings-ai/ui/styles/digichat-app-theme.css",
    );
    expect(contract.stylesheets).toContain(
      "@digithings-ai/ui/styles/chat-digichat.css",
    );
  });
});
