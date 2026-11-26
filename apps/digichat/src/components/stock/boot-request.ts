/** `none` is the configured off value. The shell starts with the boot overlay settled. */
export function bootRequestSuppressed(requested: string | null | undefined): boolean {
  return requested === "none";
}
