import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { WorkActivityDataCard } from "@/pages/PersonalDashboard/components/WorkActivityDataCard";

// mock DateRangePicker
vi.mock("@/components/common/DateRangePicker", () => ({
  default: ({ onChange, today }) => (
    <button
      data-testid="date-picker"
      data-today={today}
      onClick={() =>
        onChange({
          startDate: "2026-01-01",
          endDate: "2026-01-31",
        })
      }
    >
      MockDatePicker
    </button>
  ),
}));

const mockData = {
  startDate: "2026-01-01",
  endDate: "2026-01-31",
  timeZone: "Asia/Shanghai",
  summary: {
    tasksDone: 5,
    mergedCLs: 3,
    mergedLOC: 1200,
    meetingHours: 10,
    chatMessages: 50,
  },
};

describe("WorkActivityDataCard", () => {
  it("should display all metrics", () => {
    render(<WorkActivityDataCard initialData={mockData} isLoading={false} />);

    expect(screen.getByText("5")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getByText("1,200")).toBeInTheDocument();
    expect(screen.getByText("10")).toBeInTheDocument();
    expect(screen.getByText("50")).toBeInTheDocument();
  });

  it("marks the merged counts and footnotes the weeks they cover", () => {
    render(
      <WorkActivityDataCard
        initialData={{
          ...mockData,
          // Older weeks whole from 00:00 UTC, the rest to the end of Jan 31
          // in Shanghai.
          codeCoveredStart: "2025-12-29T00:00:00+00:00",
          codeCoveredEnd: "2026-01-31T23:59:59.999999+08:00",
        }}
        isLoading={false}
      />,
    );

    expect(screen.getByText("Merged PRs*")).toBeInTheDocument();
    expect(screen.getByText("Merged LOC*")).toBeInTheDocument();
    expect(screen.getByText("Tasks (Done)*")).toBeInTheDocument();
    expect(screen.getByText("Meeting Hours*")).toBeInTheDocument();
    expect(screen.getByText("Chat Messages Sent*")).toBeInTheDocument();
    expect(screen.getByTestId("code-weeks-note")).toHaveTextContent(
      "* Counts cover Dec 29, 2025 08:00 – Feb 1, 2026 00:00 (Asia/Shanghai), where some weeks can only be counted whole.",
    );
  });

  it("says nothing about weeks when the counts cover the days searched", () => {
    render(
      <WorkActivityDataCard
        initialData={{
          ...mockData,
          codeCoveredStart: "2026-01-01T00:00:00+08:00",
          codeCoveredEnd: "2026-01-31T23:59:59.999999+08:00",
        }}
        isLoading={false}
      />,
    );

    expect(screen.getByText("Merged PRs")).toBeInTheDocument();
    expect(screen.queryByTestId("code-weeks-note")).not.toBeInTheDocument();
  });

  it("says nothing about weeks when the moments are not known", () => {
    render(<WorkActivityDataCard initialData={mockData} isLoading={false} />);

    expect(screen.getByText("Merged PRs")).toBeInTheDocument();
    expect(screen.queryByTestId("code-weeks-note")).not.toBeInTheDocument();
  });

  it("caps the picker at the today it is given", () => {
    render(
      <WorkActivityDataCard
        initialData={mockData}
        today="2026-01-31"
        isLoading={false}
      />,
    );

    expect(screen.getByTestId("date-picker")).toHaveAttribute(
      "data-today",
      "2026-01-31",
    );
  });

  it("searches the range last searched until another is picked", () => {
    const onSearch = vi.fn();
    const empty = { ...mockData, startDate: "", endDate: "", timeZone: null };
    const { rerender } = render(
      <WorkActivityDataCard
        initialData={empty}
        onSearch={onSearch}
        isLoading={false}
      />,
    );

    // The zone arrives and this month in it is searched.
    rerender(
      <WorkActivityDataCard
        initialData={{
          ...mockData,
          startDate: "2026-02-01",
          endDate: "2026-02-10",
        }}
        onSearch={onSearch}
        isLoading={false}
      />,
    );
    fireEvent.click(screen.getByText("Search"));

    expect(onSearch).toHaveBeenCalledWith({
      startDate: "2026-02-01",
      endDate: "2026-02-10",
    });
  });

  it("drops a range picked before the zone arrived for this month's", () => {
    const onSearch = vi.fn();
    const empty = { ...mockData, startDate: "", endDate: "", timeZone: null };
    const { rerender } = render(
      <WorkActivityDataCard
        initialData={empty}
        onSearch={onSearch}
        isLoading={true}
      />,
    );
    // Picked while the profile loads: Jan 1 to Jan 31.
    fireEvent.click(screen.getByTestId("date-picker"));

    // The zone arrives and this month in it is searched.
    rerender(
      <WorkActivityDataCard
        initialData={{
          ...mockData,
          startDate: "2026-02-01",
          endDate: "2026-02-10",
        }}
        onSearch={onSearch}
        isLoading={false}
      />,
    );
    fireEvent.click(screen.getByText("Search"));

    expect(onSearch).toHaveBeenCalledWith({
      startDate: "2026-02-01",
      endDate: "2026-02-10",
    });
  });

  it("should show loading state", () => {
    render(<WorkActivityDataCard initialData={mockData} isLoading={true} />);

    expect(screen.getByText("Loading activity data...")).toBeInTheDocument();
  });

  it("should call onSearch when clicking search button", () => {
    const onSearchMock = vi.fn();

    render(
      <WorkActivityDataCard
        initialData={mockData}
        onSearch={onSearchMock}
        isLoading={false}
      />,
    );

    fireEvent.click(screen.getByTestId("date-picker"));
    fireEvent.click(screen.getByText("Search"));

    expect(onSearchMock).toHaveBeenCalledWith({
      startDate: "2026-01-01",
      endDate: "2026-01-31",
    });
  });

  it("should disable search button when loading", () => {
    render(<WorkActivityDataCard initialData={mockData} isLoading={true} />);

    expect(screen.getByText("Search")).toBeDisabled();
  });

  it("shows no counts when the last search failed, and retries it", () => {
    const onSearch = vi.fn();
    render(
      <WorkActivityDataCard
        initialData={mockData}
        isLoading={false}
        loadError
        onSearch={onSearch}
      />,
    );

    expect(
      screen.getByText("Couldn't load your work activity."),
    ).toBeInTheDocument();
    expect(screen.queryByText("1,200")).toBeNull();

    fireEvent.click(screen.getByText("Retry"));
    expect(onSearch).toHaveBeenCalledWith({
      startDate: "2026-01-01",
      endDate: "2026-01-31",
    });
  });

  it("should display 0 when summary is empty", () => {
    render(
      <WorkActivityDataCard initialData={{ summary: {} }} isLoading={false} />,
    );

    const zeros = screen.getAllByText("0");
    expect(zeros.length).toBeGreaterThan(0);
  });
});
