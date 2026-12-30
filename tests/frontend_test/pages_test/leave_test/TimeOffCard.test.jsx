import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import TimeOffCard from "@/pages/PersonalDashboard/components/TimeOffCard";
import { useLeaveEnabled } from "@/pages/Leave/hooks/useLeaveEnabled";
import * as api from "@/api/leaveApi";

vi.mock("@/api/leaveApi");
vi.mock("@/pages/Leave/hooks/useLeaveEnabled", () => ({
  useLeaveEnabled: vi.fn(() => ({ isEnabled: true, isReady: true })),
}));

const envelope = (data) => ({ success: true, message: "ok", data });

const renderCard = (props = {}) =>
  render(
    <MemoryRouter initialEntries={["/dashboard/me"]}>
      <Routes>
        <Route
          path="/dashboard/me"
          element={
            <TimeOffCard
              isCovered
              availableHours="56.00"
              pendingHours="24.00"
              usedHours="8.00"
              {...props}
            />
          }
        />
        <Route path="/leave/requests" element={<p>My requests page</p>} />
        <Route
          path="/leave/balance-history"
          element={<p>Balance history page</p>}
        />
      </Routes>
    </MemoryRouter>,
  );

describe("TimeOffCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getMyLeaveRequests.mockResolvedValue(envelope([]));
  });

  it("shows the three figures the server computed", async () => {
    renderCard();

    await waitFor(() => expect(screen.getByText("56.00h")).toBeInTheDocument());
    expect(screen.getByText("24.00h")).toBeInTheDocument();
    expect(screen.getByText("8.00h")).toBeInTheDocument();
  });

  it("shows whole days in the United States", () => {
    renderCard({
      region: "US",
      availableHours: "32.00",
      pendingHours: "8.00",
      usedHours: "0.00",
    });

    expect(screen.getByText("4 days")).toBeInTheDocument();
    expect(screen.getByText("1 day")).toBeInTheDocument();
    expect(screen.getByText("0 days")).toBeInTheDocument();
  });

  it("renders the figures as they arrived, deriving only the days hint", async () => {
    // Available already has undecided requests held back, which is the same
    // definition the overdraft mark uses. Recomputing it here could tell
    // somebody they can afford leave that filing would then flag.
    renderCard({ availableHours: "56.00" });

    await waitFor(() => expect(screen.getByText("56.00h")).toBeInTheDocument());
    expect(screen.getByText("7.0 days")).toBeInTheDocument();
  });

  it("colours a negative balance without treating it as an error", async () => {
    // An L1 has no entitlement and may still take paid leave.
    renderCard({ availableHours: "-8.00" });

    await waitFor(() => expect(screen.getByText("-8.00h")).toBeInTheDocument());
  });

  it("leaves filing a request to My requests", async () => {
    renderCard();
    await waitFor(() =>
      expect(screen.getByText("Time off")).toBeInTheDocument(),
    );

    expect(
      screen.queryByRole("button", { name: /request time off|new request/i }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "My requests" }));
    expect(screen.getByText("My requests page")).toBeInTheDocument();
  });

  it("opens the company holidays on the card too", async () => {
    api.getLeaveHolidayYears.mockResolvedValue(
      envelope({ years: [2026], currentYear: 2026, nextYear: 2027 }),
    );
    api.getLeaveHolidays.mockResolvedValue(
      envelope({
        year: 2026,
        totalDays: 3,
        segments: [
          {
            name: "National Day",
            startDate: "2026-10-01",
            endDate: "2026-10-03",
            dayCount: 3,
            isExchangeable: true,
          },
        ],
      }),
    );

    renderCard();
    await waitFor(() =>
      expect(screen.getByText("Time off")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Company holidays" }));

    await waitFor(() =>
      expect(screen.getByText("National Day")).toBeInTheDocument(),
    );
    expect(api.getLeaveHolidays).toHaveBeenCalledWith("CN", 2026);
    // A Saturday counts and a Monday does not, which nobody guesses.
    expect(
      screen.getByText(
        "Dates in Asia/Shanghai · Working days are Tuesday to Saturday. Sunday and Monday are days off.",
      ),
    ).toBeInTheDocument();
  });

  it("sends the history to a page of its own", async () => {
    // A dashboard card that expands into a long list stops being a dashboard
    // card, so the list is a page and this only links to it.
    renderCard();
    await waitFor(() =>
      expect(screen.getByText("Time off")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "My requests" }));

    expect(screen.getByText("My requests page")).toBeInTheDocument();
  });

  it("offers no way into approvals; those live in Leave management", async () => {
    renderCard();
    await waitFor(() =>
      expect(screen.getByText("Time off")).toBeInTheDocument(),
    );

    expect(
      screen.queryByRole("button", { name: /^Approvals/ }),
    ).not.toBeInTheDocument();
  });
});

describe("TimeOffCard visibility", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getMyLeaveRequests.mockResolvedValue(envelope([]));
  });

  it("renders nothing, and fetches nothing, for somebody not covered", () => {
    // Most people on the dashboard are outside the leave population, and a
    // failed coverage check reads the same way.
    const { container } = renderCard({ isCovered: false });

    expect(container).toBeEmptyDOMElement();
    expect(api.getMyLeaveRequests).not.toHaveBeenCalled();
  });

  it("sends the balance history to a page of its own", async () => {
    renderCard();
    await waitFor(() =>
      expect(screen.getByText("Time off")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Balance history" }));

    expect(screen.getByText("Balance history page")).toBeInTheDocument();
  });

  it("hides balance history button when leave is disabled", async () => {
    useLeaveEnabled.mockReturnValue({ isEnabled: false, isReady: true });

    renderCard();
    await waitFor(() =>
      expect(screen.getByText("Time off")).toBeInTheDocument(),
    );

    expect(
      screen.queryByRole("button", { name: "Balance history" }),
    ).not.toBeInTheDocument();
  });
});
