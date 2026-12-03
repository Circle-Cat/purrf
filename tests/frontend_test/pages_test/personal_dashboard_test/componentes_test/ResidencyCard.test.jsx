import { describe, it, expect } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import ResidencyCard from "@/pages/PersonalDashboard/components/ResidencyCard";

const done = (category) => ({ category, status: "done" });
const menteeApp = { jobId: 31, jobKind: "activity", mentorshipRole: "mentee" };

const renderCard = (props) =>
  render(
    <MemoryRouter>
      <ResidencyCard isIntern {...props} />
    </MemoryRouter>,
  );

const row = (key) => screen.getByTestId(`residency-row-${key}`);

describe("ResidencyCard", () => {
  it("shows the three rows to an intern who has done none", () => {
    renderCard({});

    expect(screen.getByText("Residency")).toBeInTheDocument();
    expect(screen.queryByText(/of 3 done/)).toBeNull();
    expect(
      within(row("onboarding")).getByRole("link", { name: "Go to training" }),
    ).toHaveAttribute("href", "/profile#training");
    expect(
      within(row("mentee")).getByRole("link", { name: "Browse positions" }),
    ).toBeInTheDocument();
  });

  it("marks done rows and drops their button", () => {
    renderCard({ training: [done("residency_program_onboarding")] });

    expect(row("onboarding")).toHaveAttribute("data-state", "done");
    expect(within(row("onboarding")).queryByRole("link")).toBeNull();
    expect(row("culture")).toHaveAttribute("data-state", "todo");
  });

  it("hides once all three are done", () => {
    const { container } = renderCard({
      training: [
        done("residency_program_onboarding"),
        done("corporate_culture_course"),
      ],
      applications: [menteeApp],
    });

    expect(container).toBeEmptyDOMElement();
  });

  it("is not shown to someone who is not an intern", () => {
    const { container } = renderCard({ isIntern: false });

    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing while loading", () => {
    const { container } = renderCard({ isLoading: true });

    expect(container).toBeEmptyDOMElement();
  });
});
