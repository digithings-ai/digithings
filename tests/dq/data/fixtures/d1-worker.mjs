// Synthetic loopback tests only; never deployed or imported by product code.
const CAP = 1024 * 1024;
const failure = (status) => Response.json({ success: false }, { status });

export default {
  async fetch(request, env) {
    if (request.method !== "POST") return failure(405);
    const reader = request.body?.getReader();
    if (!reader) return failure(400);
    const chunks = [];
    let length = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.length;
      if (length > CAP) {
        await reader.cancel();
        return failure(413);
      }
      chunks.push(value);
    }
    try {
      const bytes = new Uint8Array(length);
      let offset = 0;
      for (const chunk of chunks) {
        bytes.set(chunk, offset);
        offset += chunk.length;
      }
      const payload = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
      const statements = Array.isArray(payload) ? payload : [payload];
      if (!statements.length || statements.length > 100) return failure(400);
      const prepared = statements.map(({ sql, params }) => {
        if (typeof sql !== "string" || !Array.isArray(params) || params.length > 100) {
          throw new Error("invalid statement");
        }
        // D1 accepts byte arrays as BLOB parameters. Other values are scalars.
        if (!params.every((value) => value === null || typeof value === "string" ||
          (typeof value === "number" && Number.isFinite(value) &&
            (!Number.isInteger(value) || Number.isSafeInteger(value))) ||
          (Array.isArray(value) && value.every((byte) => Number.isInteger(byte) && byte >= 0 && byte <= 255)))) {
          throw new Error("invalid parameter");
        }
        return env.DASHBOARD_D1.prepare(sql).bind(...params);
      });
      const result = Array.isArray(payload)
        ? await env.DASHBOARD_D1.batch(prepared)
        : await prepared[0].all();
      const body = JSON.stringify({ success: true, result });
      // A cap after dispatch cannot promise rollback. Mark unknown explicitly.
      if (new TextEncoder().encode(body).length > CAP) return failure(502);
      return new Response(body, { headers: { "content-type": "application/json" } });
    } catch {
      // D1 batch is atomic; a SQL rejection is a definitive application failure.
      return failure(200);
    }
  },
};
