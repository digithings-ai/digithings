import { MARKDOWN } from "@/lib/markdown";

/** Static markdown twin of /components — emitted beside the HTML by `output: "export"`. */
export const dynamic = "force-static";

export function GET() {
  return new Response(MARKDOWN["/components"].body, {
    headers: {
      "content-type": "text/markdown; charset=utf-8",
      "cache-control": "public, max-age=0, must-revalidate",
    },
  });
}
