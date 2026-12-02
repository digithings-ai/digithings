// digidev is not an npm workspace member; its only Vitest suite is the
// repo-only dashboard fixture under dashboard/. theme/contrast.test.mjs is a
// node:test script (plain node, see its header) and Vitest reports "no test
// suite" for it, so it stays out of `include` — `npm test` chains it after
// Vitest instead, so it is not a suite nothing runs.
export default {
  test: {
    include: ['dashboard/**/*.test.ts'],
  },
};
