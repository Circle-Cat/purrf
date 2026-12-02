import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";

import GitHubSection from "@/pages/Profile/components/GitHubSection";

describe("GitHubSection Component", () => {
  it("links to the GitHub profile in a new tab", () => {
    render(
      <GitHubSection info={{ github: "https://github.com/octo-alice" }} />,
    );

    const link = screen.getByRole("link", {
      name: "https://github.com/octo-alice",
    });
    expect(link).toHaveAttribute("href", "https://github.com/octo-alice");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  it('says "Not provided" when no account is linked', () => {
    render(<GitHubSection info={{ github: "" }} />);

    expect(screen.getByRole("heading", { name: "GitHub" })).toBeInTheDocument();
    expect(screen.getByText("Not provided")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("does not render a javascript: URL as a link", () => {
    render(<GitHubSection info={{ github: "javascript:alert(1)" }} />);

    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
