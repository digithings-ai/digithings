import { expect, test } from "bun:test";
import { endpoint } from "./endpoints";

test("local chat defaults to the published port :3005", () => {
  expect(endpoint("chat", {})).toBe("http://127.0.0.1:3005");
});

test("DIGI_CHAT_URL wins over aliases and defaults", () => {
  expect(
    endpoint("chat", {
      DIGI_CHAT_URL: "http://127.0.0.1:3005/",
      DIGICHAT_DEVKIT_URL: "http://127.0.0.1:3999",
    }),
  ).toBe("http://127.0.0.1:3005");
});

test("DIGICHAT_DEVKIT_URL is a deprecated chat alias", () => {
  expect(endpoint("chat", { DIGICHAT_DEVKIT_URL: "http://127.0.0.1:3005" })).toBe(
    "http://127.0.0.1:3005",
  );
});

test("DQ_API_URL is desk-only and does not set chat", () => {
  expect(endpoint("chat", { DQ_API_URL: "http://127.0.0.1:8788" })).toBe("http://127.0.0.1:3005");
  expect(endpoint("desk", { DQ_API_URL: "http://127.0.0.1:8788/" })).toBe("http://127.0.0.1:8788");
});

test("cloud chat uses digithings.ai; cloud mcp stays unset", () => {
  expect(endpoint("chat", { DIGI_ENV: "cloud" })).toBe("https://digithings.ai");
  expect(() => endpoint("mcp", { DIGI_ENV: "cloud" })).toThrow(/unset/);
});

test("cloud desk and graph use the product defaults", () => {
  expect(endpoint("desk", { DIGI_ENV: "cloud" })).toBe(
    "https://dashboard-api.example.workers.dev",
  );
  expect(endpoint("graph", { DIGI_ENV: "cloud" })).toBe("https://graph.digithings.ai");
});

test("DIGI_DESK_URL wins over the cloud desk default", () => {
  expect(endpoint("desk", { DIGI_ENV: "cloud", DIGI_DESK_URL: "https://desk.example/" })).toBe(
    "https://desk.example",
  );
});

