import { MARKDOWN } from "@/lib/markdown";

/** Static markdown twin of /rtl — emitted beside the HTML by `output: "export"`. */
export const dynamic = "force-static";

export function GET() {
  return new Response(MARKDOWN["/rtl"].body, {
    headers: {
      "content-type": "text/markdown; charset=utf-8",
      "cache-control": "public, max-age=0, must-revalidate",
    },
  });
}
