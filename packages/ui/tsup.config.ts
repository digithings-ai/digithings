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
});
