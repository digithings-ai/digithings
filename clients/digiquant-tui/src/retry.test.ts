import { expect, test } from "bun:test";
import { shouldRetry, type RetryContext } from "./retry";

const desk: RetryContext = { typing: false, mode: "desk", deskOpen: false };

test("r retries from the desk", () => {
  expect(shouldRetry({ name: "r" }, desk)).toBe(true);
  expect(shouldRetry({ sequence: "r" }, desk)).toBe(false);
});

test("other keys never retry", () => {
  for (const name of ["q", "d", "escape", "tab", "up", "down", "left", "right", "enter"]) {
    expect(shouldRetry({ name }, desk)).toBe(false);
  }
});

test("a focused text field never retries", () => {
  expect(shouldRetry({ name: "r" }, { ...desk, typing: true })).toBe(false);
});

test("the path palette never retries", () => {
  expect(shouldRetry({ name: "r" }, { ...desk, mode: "path" })).toBe(false);
});

test("the open desk picker never retries", () => {
  expect(shouldRetry({ name: "r" }, { ...desk, deskOpen: true })).toBe(false);
});
