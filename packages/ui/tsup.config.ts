import { readFile, writeFile } from "node:fs/promises";

import { defineConfig } from "tsup";

export default defineConfig({
  entry: [
    "src/index.ts",
    "src/hero-banner/index.ts",
    "src/hero-banner/definitions/index.ts",
    "src/hero-banner/web.tsx",
  ],
  format: ["esm"],
  dts: true,
  clean: true,
  treeshake: true,
  external: ["react", "react-dom"],
  async onSuccess() {
    // Bundling strips module-level directives. Restore the client boundary
    // marker on the built web entry only; source subpaths already carry it.
    const file = "dist/hero-banner/web.js";
    const code = await readFile(file, "utf8");
    if (!code.startsWith('"use client";')) {
      await writeFile(file, `"use client";\n${code}`);
    }
  },
});
