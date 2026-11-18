/**
 * digichat deploy-config document migrations (one-config epic, studio leaf S1).
 *
 * A complete document may declare its format with a top-level
 * `schema_version` marker. `parseDigichatConfig` runs
 * `migrateDocumentSchemaVersion` BEFORE the Zod parse, so every load path
 * (file, `DIGICHAT_CONFIG_YAML`, defaults, devkit save) brings a known
 * version forward to the current one and refuses an unknown version
 * fail-closed — a config written for a newer digichat never silently loads
 * as something else.
 *
 * The ladder:
 *   v1 → v2   identity. S1 adds the marker itself and nothing else, so a v1
 *             document is already a valid v2 document; only the marker
 *             moves.
 *
 * A document with NO marker is a legacy v1 document and is returned
 * untouched: it keeps today's parse, byte for byte.
 */
import { z } from "zod";

/** Document format versions this loader understands. */
export const KNOWN_SCHEMA_VERSIONS = [1, 2] as const;

/** The version a migrated document is brought forward to. */
export const LATEST_SCHEMA_VERSION = 2;

/**
 * `schema_version` as a document may declare it. The clear message matters:
 * this is the one field whose failure means "wrong format version", not
 * "wrong value".
 */
export const schemaVersionSchema = z.union(
  [
    z.literal(KNOWN_SCHEMA_VERSIONS[0]),
    z.literal(KNOWN_SCHEMA_VERSIONS[1]),
  ],
  {
    errorMap: () => ({
      message: `unsupported schema_version — expected 1 or 2, or omit the field for a legacy v1 document`,
    }),
  },
);

function isPlainRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/**
 * Validate + migrate a document's `schema_version` before the schema parse.
 *
 * - absent / undefined → returned unchanged (legacy v1: today's behaviour).
 * - current version    → returned unchanged.
 * - older known        → migrated forward; the marker moves to the current
 *                       version and the content is untouched (identity).
 * - anything else      → throws naming the source, so an unknown version
 *                       fails closed with a readable message.
 */
export function migrateDocumentSchemaVersion(input: unknown, ctx: string): unknown {
  if (!isPlainRecord(input)) return input;
  const declared = input.schema_version;
  if (declared === undefined) return input;
  if (!schemaVersionSchema.safeParse(declared).success) {
    throw new Error(
      `${ctx}: unsupported schema_version ${JSON.stringify(declared)} — expected 1 or 2, or omit the field for a legacy v1 document`,
    );
  }
  return declared === LATEST_SCHEMA_VERSION
    ? input
    : { ...input, schema_version: LATEST_SCHEMA_VERSION };
}
