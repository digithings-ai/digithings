// @vitest-environment happy-dom
import { act } from "react";
import { createElement } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";
import { ConfiguredBootAsset } from "./configured-boot-asset";

const ASSET = "https://assets.example.test/boot.svg";

afterEach(() => {
  document.documentElement.removeAttribute("data-theme");
});

describe("ConfiguredBootAsset", () => {
  it("uses the generic loader when no asset is configured", () => {
    const html = renderToStaticMarkup(
      createElement(ConfiguredBootAsset, null, createElement("span", null, "generic")),
    );
    expect(html).toContain("generic");
    expect(html).not.toContain("<img");
  });

  it("appends the painted theme fragment on the hosted SVG", async () => {
    document.documentElement.setAttribute("data-theme", "light");
    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    try {
      await act(async () => {
        root.render(
          createElement(ConfiguredBootAsset, { url: ASSET }, createElement("span", null, "generic")),
        );
      });
      const img = container.querySelector("img")!;
      expect(img.getAttribute("src")).toBe(`${ASSET}#light`);
      expect(img.getAttribute("aria-hidden")).toBe("true");
    } finally {
      await act(async () => root.unmount());
      container.remove();
    }
  });

  it("falls back to the generic loader when the hosted asset fails", async () => {
    document.documentElement.setAttribute("data-theme", "dark");
    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    try {
      await act(async () => {
        root.render(
          createElement(ConfiguredBootAsset, { url: ASSET }, createElement("span", null, "generic")),
        );
      });
      await act(async () => {
        container.querySelector("img")!.dispatchEvent(new Event("error"));
      });
      expect(container.querySelector("img")).toBeNull();
      expect(container.textContent).toContain("generic");
    } finally {
      await act(async () => root.unmount());
      container.remove();
    }
  });
});
