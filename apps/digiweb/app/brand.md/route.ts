import { MARKDOWN } from "@/lib/markdown";

/** Static markdown twin of /brand — emitted beside the HTML by `output: "export"`. */
export const dynamic = "force-static";

export function GET() {
  return new Response(MARKDOWN["/brand"].body, {
    headers: {
      "content-type": "text/markdown; charset=utf-8",
      "cache-control": "public, max-age=0, must-revalidate",
    },
  });
}
