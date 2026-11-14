// Synthetic loopback tests only; never deployed or imported by product code.
const CAP = 1024 * 1024;
const SAFE_INT = 9007199254740991n;
const failure = (status) => Response.json({ success: false }, { status });

// JSON.parse drops token form. `1e+20` becomes an integral Number and
// `9007199254740993` rounds. Classify the raw body before prepare.bind.
function assertNumericTokens(text) {
  const length = text.length;
  let index = 0;
  while (index < length) {
    const char = text[index];
    if (char === '"') {
      index += 1;
      while (index < length) {
        if (text[index] === "\\") {
          index += 2;
          continue;
        }
        if (text[index] === '"') {
          index += 1;
          break;
        }
        index += 1;
      }
      continue;
    }
    if (char !== "-" && (char < "0" || char > "9")) {
      index += 1;
      continue;
    }
    const start = index;
    if (text[index] === "-") index += 1;
    if (index >= length || text[index] < "0" || text[index] > "9") {
      throw new Error("invalid parameter");
    }
    if (text[index] === "0") index += 1;
    else while (index < length && text[index] >= "0" && text[index] <= "9") index += 1;
    let real = false;
    if (index < length && text[index] === ".") {
      real = true;
      index += 1;
      const fraction = index;
      while (index < length && text[index] >= "0" && text[index] <= "9") index += 1;
      if (index === fraction) throw new Error("invalid parameter");
    }
    if (index < length && (text[index] === "e" || text[index] === "E")) {
      real = true;
      index += 1;
      if (index < length && (text[index] === "+" || text[index] === "-")) index += 1;
      const exponent = index;
      while (index < length && text[index] >= "0" && text[index] <= "9") index += 1;
      if (index === exponent) throw new Error("invalid parameter");
    }
    const token = text.slice(start, index);
    if (!real) {
      const big = BigInt(token);
      if (big > SAFE_INT || big < -SAFE_INT) throw new Error("invalid parameter");
    } else if (!Number.isFinite(Number(token))) {
      throw new Error("invalid parameter");
    }
  }
}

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
      const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      assertNumericTokens(text);
      const payload = JSON.parse(text);
      const statements = Array.isArray(payload) ? payload : [payload];
      if (!statements.length || statements.length > 100) return failure(400);
      const prepared = statements.map(({ sql, params }) => {
        if (typeof sql !== "string" || !Array.isArray(params) || params.length > 100) {
          throw new Error("invalid statement");
        }
        // Unsafe integer tokens never reach this check. A finite number is a
        // safe integer token or a real-form token bound as a JavaScript number.
        if (!params.every((value) => value === null || typeof value === "string" ||
          (typeof value === "number" && Number.isFinite(value)) ||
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
