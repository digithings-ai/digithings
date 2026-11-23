import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { execSync } from "node:child_process";

const here = dirname(fileURLToPath(import.meta.url));
// Repo root — the narrowest dir that holds both apps/digiweb and the shared
// packages (@digithings-ai/ui, including ./design/*) it transpiles.
const monorepoRoot = join(here, "..", "..");

/** Short commit for the footer's status line. Cloudflare Pages passes its own
 *  variable; local builds and `next dev` fall back to git, then "dev". */
function buildSha() {
  const fromEnv =
    process.env.CF_PAGES_COMMIT_SHA ??
    process.env.GIT_COMMIT_SHA ??
    process.env.NEXT_PUBLIC_BUILD_SHA;
  if (fromEnv) return fromEnv.slice(0, 7);
  try {
    return execSync("git rev-parse --short=7 HEAD", {
      cwd: here,
      stdio: ["ignore", "pipe", "ignore"],
    })
      .toString()
      .trim();
  } catch {
    return "dev";
  }
}

/** @type {import('next').NextConfig} */
const nextConfig = {
  experimental: { agentUpgrade: "security" },
  // The repo has a root AGENTS.md; a generated app-local copy is noise.
  agentRules: false,
  output: "export",
  images: { unoptimized: true },
  // One root layout now, so `app/not-found.tsx` is a page body under the
  // shared document. `output: "export"` emits out/404.html from it.
  trailingSlash: true,
  transpilePackages: ["@digithings-ai/ui", "@digithings-ai/perf-math"],
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  env: { NEXT_PUBLIC_BUILD_SHA: buildSha() },
  turbopack: {
    root: monorepoRoot,
  },
  webpack: (config, { dev }) => {
    if (dev) {
      config.watchOptions = {
        ...config.watchOptions,
        followSymlinks: false,
        ignored: [
          "**/node_modules/**",
          "**/.git/**",
          "**/.next/**",
          "**/.worktrees/**",
          "**/.venv/**",
          "**/__pycache__/**",
        ],
      };
    }
    return config;
  },
};

export default nextConfig;
