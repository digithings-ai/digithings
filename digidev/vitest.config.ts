// digidev is not an npm workspace member; its only Vitest suite is the
// repo-only dashboard fixture under dashboard/. Keep theme/contrast.test.mjs
// out of it: that file is a node:test script, run with plain node (see its
// header), and Vitest reports "no test suite" for it.
export default {
  test: {
    include: ['dashboard/**/*.test.ts'],
  },
};
