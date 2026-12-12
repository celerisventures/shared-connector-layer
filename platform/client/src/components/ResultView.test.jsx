import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { ResultView } from "./ResultView.jsx";

describe("ResultView", () => {
  it("shows HTML-looking strings as literal text", () => {
    render(
      <ResultView
        result={{ text: '<img onerror="alert(1)" src=x>' }}
      />,
    );
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByText('<img onerror="alert(1)" src=x>')).toBeTruthy();
  });

  it("links web_url only when it starts with https://", () => {
    const { rerender } = render(
      <ResultView result={{ web_url: "https://example.com/file" }} />,
    );
    const link = screen.getByRole("link");
    expect(link.getAttribute("href")).toBe("https://example.com/file");

    rerender(<ResultView result={{ web_url: "javascript:alert(1)" }} />);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("javascript:alert(1)")).toBeTruthy();
  });

  it("does not render download content bytes", () => {
    render(
      <ResultView
        result={{ id: "f1", name: "a.txt", contentBase64: "AAAA" }}
      />,
    );
    expect(screen.queryByText("AAAA")).toBeNull();
    expect(screen.getByText("[file content omitted]")).toBeTruthy();
  });
});
