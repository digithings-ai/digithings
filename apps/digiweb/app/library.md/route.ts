import { MARKDOWN } from "@/lib/markdown";

/**
 * Static markdown twin of the design library index.
 *
 * `/library` has no HTML page: the library is a folder of documents, and this
 * route is the way to read its index without a checkout. Emitted beside the
 * HTML pages by `output: "export"`.
 */
export const dynamic = "force-static";

export function GET() {
  return new Response(MARKDOWN["/library"].body, {
    headers: {
      "content-type": "text/markdown; charset=utf-8",
      "cache-control": "public, max-age=0, must-revalidate",
    },
  });
}
