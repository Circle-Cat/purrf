import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import AudiencePreviewToggle from "@/pages/Recruiting/components/AudiencePreviewToggle";

describe("AudiencePreviewToggle", () => {
  it("marks the current audience as pressed and reports a pick", () => {
    const onChange = vi.fn();
    render(<AudiencePreviewToggle value="external" onChange={onChange} />);

    expect(
      screen.getByRole("group", { name: "Preview as" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "External" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "All" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    fireEvent.click(screen.getByRole("button", { name: "Internal" }));
    expect(onChange).toHaveBeenCalledWith("internal");
  });
});
