// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

import { ComposerMenuRow } from "./composer-menu";

afterEach(cleanup);

describe("ComposerMenuRow detail disclosure", () => {
  it("shows the description only on the selected row by default", () => {
    render(
      <>
        <ComposerMenuRow label="One" detail="first detail" selected />
        <ComposerMenuRow label="Two" detail="second detail" />
      </>,
    );
    expect(screen.queryByText("first detail")).not.toBeNull();
    expect(screen.queryByText("second detail")).toBeNull();
  });

  it("deprecated alwaysShowDetail keeps descriptions visible on unselected rows", () => {
    render(<ComposerMenuRow label="Two" detail="second detail" alwaysShowDetail />);
    const detail = screen.getByText("second detail");
    expect(detail).toBeTruthy();
    expect(detail.className).toContain("break-words");
  });

  it("an explicit detailVisible still wins over alwaysShowDetail", () => {
    render(<ComposerMenuRow label="Two" detail="second detail" alwaysShowDetail detailVisible={false} />);
    expect(screen.queryByText("second detail")).toBeNull();
  });
});
