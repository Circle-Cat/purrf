import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import BalanceHistoryRow from "@/pages/Leave/components/BalanceHistoryRow";
import { ENTRY_TYPE_LABELS } from "@/constants/LeaveRequest";

const entry = (overrides = {}) => ({
  leaveLedgerId: 1,
  entryType: "weekly_accrual",
  hours: "40.00",
  effectiveDate: "2026-01-01",
  note: "weekly accrual for 2026",
  ...overrides,
});

describe("BalanceHistoryRow", () => {
  it("renders the entry type label the server mapped", () => {
    render(<BalanceHistoryRow entry={entry()} />);

    expect(
      screen.getByText(ENTRY_TYPE_LABELS.weekly_accrual),
    ).toBeInTheDocument();
  });

  it("falls back to raw entryType when no label mapping exists", () => {
    render(<BalanceHistoryRow entry={entry({ entryType: "unknown_type" })} />);

    expect(screen.getByText("unknown_type")).toBeInTheDocument();
  });

  it("renders the note when provided", () => {
    render(<BalanceHistoryRow entry={entry()} />);

    expect(screen.getByText("weekly accrual for 2026")).toBeInTheDocument();
  });

  it("does not render a note paragraph when note is absent", () => {
    render(<BalanceHistoryRow entry={entry({ note: null })} />);

    expect(
      screen.getByText(ENTRY_TYPE_LABELS.weekly_accrual),
    ).toBeInTheDocument();
    expect(screen.queryByText(/weekly accrual for/)).not.toBeInTheDocument();
  });

  it("prefixes positive hours with a plus sign", () => {
    render(<BalanceHistoryRow entry={entry({ hours: "40.00" })} />);

    expect(screen.getByText(/\+40\.00\s*h/)).toBeInTheDocument();
  });

  it("renders negative hours without a prefix sign", () => {
    render(<BalanceHistoryRow entry={entry({ hours: "-8.00" })} />);

    expect(screen.getByText(/-8\.00\s*h/)).toBeInTheDocument();
  });

  it("renders zero hours without a sign prefix", () => {
    render(<BalanceHistoryRow entry={entry({ hours: "0.00" })} />);

    expect(screen.getByText(/\b0\.00\s*h\b/)).toBeInTheDocument();
  });

  it("colors positive hours emerald", () => {
    render(<BalanceHistoryRow entry={entry({ hours: "40.00" })} />);

    const signSpan = screen.getByText(/\+40\.00\s*h/);
    expect(signSpan).toHaveClass("text-emerald-700");
  });

  it("colors negative hours rose", () => {
    render(<BalanceHistoryRow entry={entry({ hours: "-8.00" })} />);

    const signSpan = screen.getByText(/-8\.00\s*h/);
    expect(signSpan).toHaveClass("text-rose-600");
  });

  it("colors zero hours muted", () => {
    render(<BalanceHistoryRow entry={entry({ hours: "0.00" })} />);

    const signSpan = screen.getByText(/\b0\.00\s*h\b/);
    expect(signSpan).toHaveClass("text-muted-foreground");
  });

  it("formats the effective date through the shared formatter", () => {
    render(
      <BalanceHistoryRow entry={entry({ effectiveDate: "2026-08-15" })} />,
    );

    expect(screen.getByText(/Aug 15, 2026/)).toBeInTheDocument();
  });

  it("shows a request's days as a range", () => {
    // A request is stored a row per day and listed as one line, from its
    // first day to its last.
    render(
      <BalanceHistoryRow
        entry={entry({
          entryType: "leave_deduction",
          hours: "-24.00",
          effectiveDate: "2026-12-30",
          endDate: "2027-01-02",
          note: null,
        })}
      />,
    );

    expect(screen.getByText("Dec 30, 2026 – Jan 2, 2027")).toBeInTheDocument();
  });

  it("shows one date when the line is a single day", () => {
    render(
      <BalanceHistoryRow
        entry={entry({ effectiveDate: "2026-08-15", endDate: "2026-08-15" })}
      />,
    );

    expect(screen.getByText("Aug 15, 2026")).toBeInTheDocument();
  });

  it("renders as a list item", () => {
    const { container } = render(<BalanceHistoryRow entry={entry()} />);

    expect(container.querySelector("li")).toBeInTheDocument();
  });

  it("handles null hours gracefully", () => {
    render(<BalanceHistoryRow entry={entry({ hours: null })} />);

    const signSpan = screen.getByText(
      (_, element) => element?.textContent?.trim() === "0.00 h",
    );
    expect(signSpan).toBeInTheDocument();
    expect(signSpan).toHaveClass("text-muted-foreground");
  });

  it("handles undefined hours gracefully", () => {
    render(<BalanceHistoryRow entry={entry({ hours: undefined })} />);

    const signSpan = screen.getByText(
      (_, element) => element?.textContent?.trim() === "0.00 h",
    );
    expect(signSpan).toBeInTheDocument();
    expect(signSpan).toHaveClass("text-muted-foreground");
  });

  it("renders deduction entries with correct sign and color", () => {
    render(
      <BalanceHistoryRow
        entry={entry({
          entryType: "leave_deduction",
          hours: "-8.00",
          note: "Leave taken Aug 13-15",
        })}
      />,
    );

    expect(
      screen.getByText(ENTRY_TYPE_LABELS.leave_deduction),
    ).toBeInTheDocument();
    const signSpan = screen.getByText(
      (_, element) => element?.textContent?.trim() === "-8.00 h",
    );
    expect(signSpan).toBeInTheDocument();
    expect(signSpan).toHaveClass("text-rose-600");
    expect(screen.getByText("Leave taken Aug 13-15")).toBeInTheDocument();
  });

  it("renders exchange entries as positive credits", () => {
    render(
      <BalanceHistoryRow
        entry={entry({
          entryType: "exchange_credit",
          hours: "16.00",
          note: "Swapped National Day",
        })}
      />,
    );

    expect(
      screen.getByText(ENTRY_TYPE_LABELS.exchange_credit),
    ).toBeInTheDocument();
    expect(screen.getByText(/\+16\.00\s*h/)).toBeInTheDocument();
    expect(screen.getByText("Swapped National Day")).toBeInTheDocument();
  });

  it("renders no person info when entry has no name or userId", () => {
    render(<BalanceHistoryRow entry={entry({ name: null, userId: null })} />);

    expect(screen.queryByText(/unavailable/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/·/)).not.toBeInTheDocument();
  });

  it("renders person info directly from entry.name and entry.ldap", () => {
    render(
      <BalanceHistoryRow
        showPerson={true}
        entry={entry({
          name: "Alice Smith",
          ldap: "asmith",
        })}
      />,
    );

    expect(screen.getByText(/Alice Smith/)).toBeInTheDocument();
    expect(screen.getByText(/asmith/)).toBeInTheDocument();
    expect(screen.getByText(/·/)).toBeInTheDocument();
  });

  it("falls back to User <id> — unavailable when entry.name is null/missing", () => {
    render(
      <BalanceHistoryRow
        showPerson={true}
        entry={entry({
          userId: 42,
          name: null,
          ldap: null,
        })}
      />,
    );

    expect(screen.getByText("User 42 — unavailable")).toBeInTheDocument();
  });

  it("shows the length of leave that moves no balance, and says so", () => {
    render(
      <BalanceHistoryRow
        entry={entry({
          leaveLedgerId: null,
          entryType: "unpaid",
          region: "US",
          hours: "0.00",
          requestHours: "16.00",
          note: null,
        })}
      />,
    );

    expect(screen.getByText("Unpaid leave")).toBeInTheDocument();
    expect(screen.getByText("2 days")).toBeInTheDocument();
    expect(screen.getByText("Balance unchanged")).toBeInTheDocument();
  });

  it("names what was cleared at year end in the United States", () => {
    render(
      <BalanceHistoryRow
        entry={entry({
          entryType: "carryover_forfeit",
          region: "US",
          hours: "-16.00",
        })}
      />,
    );

    expect(
      screen.getByText("Unused days cleared at year end"),
    ).toBeInTheDocument();
    expect(screen.getByText("-2 days")).toBeInTheDocument();
  });
});
