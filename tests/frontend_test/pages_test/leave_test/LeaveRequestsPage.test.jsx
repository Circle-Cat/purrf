import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import LeaveRequestsPage from "@/pages/Leave/RequestsPage";
import * as api from "@/api/leaveApi";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { FEATURE_FLAGS } from "@/constants/FeatureFlags";
import { FlagsContext } from "@/context/flags";

vi.mock("@/api/leaveApi");
vi.mock("@/hooks/useFeatureFlags", () => ({ useFeatureFlags: vi.fn() }));

const row = (overrides = {}) => ({
  requestId: 1,
  type: "paid",
  status: "pending",
  startDate: "2026-08-25",
  endDate: "2026-08-27",
  startTime: null,
  endTime: null,
  hours: "24.00",
  isLateNotice: false,
  requiredNoticeWorkdays: 6,
  reason: "Family trip",
  ...overrides,
});

const envelope = (data) => ({ success: true, message: "ok", data });

const renderPage = () =>
  render(
    <MemoryRouter initialEntries={["/leave/requests"]}>
      <Routes>
        <Route path="/leave/requests" element={<LeaveRequestsPage />} />
        <Route path="/dashboard/me" element={<p>Personal dashboard</p>} />
      </Routes>
    </MemoryRouter>,
  );

const pageWithFlags = (ready) => (
  <FlagsContext.Provider value={{ flags: {}, setFlags: () => {}, ready }}>
    <MemoryRouter initialEntries={["/leave/requests"]}>
      <Routes>
        <Route path="/leave/requests" element={<LeaveRequestsPage />} />
        <Route path="/dashboard/me" element={<p>Personal dashboard</p>} />
      </Routes>
    </MemoryRouter>
  </FlagsContext.Provider>
);

describe("LeaveRequestsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useFeatureFlags.mockReturnValue({ [FEATURE_FLAGS.LEAVE_MANAGEMENT]: true });
    api.getLeaveCoverage.mockResolvedValue(envelope({ isCovered: true }));
    api.getMyLeaveRequests.mockResolvedValue(envelope([row()]));
  });

  it("sends somebody away when the feature is switched off", () => {
    useFeatureFlags.mockReturnValue({
      [FEATURE_FLAGS.LEAVE_MANAGEMENT]: false,
    });

    renderPage();

    expect(screen.getByText("Personal dashboard")).toBeInTheDocument();
    expect(api.getMyLeaveRequests).not.toHaveBeenCalled();
  });

  it("stays put while flags load, then sends somebody away once they load as off", () => {
    // A bookmark or email link lands here before LaunchDarkly has answered;
    // the empty flag map then must not be read as "switched off".
    useFeatureFlags.mockReturnValue({});
    const { rerender } = render(pageWithFlags(false));

    expect(screen.queryByText("Personal dashboard")).not.toBeInTheDocument();
    expect(api.getMyLeaveRequests).not.toHaveBeenCalled();

    useFeatureFlags.mockReturnValue({
      [FEATURE_FLAGS.LEAVE_MANAGEMENT]: false,
    });
    rerender(pageWithFlags(true));

    expect(screen.getByText("Personal dashboard")).toBeInTheDocument();
  });

  it("shows the page once flags load as on", async () => {
    useFeatureFlags.mockReturnValue({});
    const { rerender } = render(pageWithFlags(false));

    useFeatureFlags.mockReturnValue({ [FEATURE_FLAGS.LEAVE_MANAGEMENT]: true });
    rerender(pageWithFlags(true));

    await waitFor(() =>
      expect(screen.getByText(/24\.00 h/)).toBeInTheDocument(),
    );
    expect(screen.queryByText("Personal dashboard")).not.toBeInTheDocument();
  });

  it("says leave is not tracked rather than showing an empty list", async () => {
    // An empty list reads as "you have never taken leave", which is a
    // different statement from "this does not apply to you".
    api.getLeaveCoverage.mockResolvedValue(envelope({ isCovered: false }));

    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText(/isn't tracked for your account/i),
      ).toBeInTheDocument(),
    );
    expect(
      screen.queryByText(/haven't asked for any leave/i),
    ).not.toBeInTheDocument();
  });

  it("waits for coverage rather than bouncing while it loads", () => {
    // Coverage fails closed, so acting on it before it has answered would turn
    // every covered employee away for a moment.
    api.getLeaveCoverage.mockReturnValue(new Promise(() => {}));

    renderPage();

    expect(screen.queryByText(/isn't tracked/i)).not.toBeInTheDocument();
    expect(screen.getByText(/loading/i)).toBeInTheDocument();
  });

  it("tells the employee why their manager decided as they did", async () => {
    api.getMyLeaveRequests.mockResolvedValue(
      envelope([
        row({ status: "rejected", decisionComment: "Team is short that week" }),
      ]),
    );
    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText("Your manager's reason: Team is short that week"),
      ).toBeInTheDocument(),
    );
  });

  it("lists what has been asked for, with the hours the server computed", async () => {
    renderPage();

    await waitFor(() =>
      expect(screen.getByText(/Aug 25 – Aug 27, 2026/)).toBeInTheDocument(),
    );
    expect(screen.getByText(/24\.00 h/)).toBeInTheDocument();
  });

  it("says so when nothing has been asked for", async () => {
    api.getMyLeaveRequests.mockResolvedValue(envelope([]));

    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText(/haven't asked for any leave/i),
      ).toBeInTheDocument(),
    );
  });

  it("says leave did not load, rather than that it is not tracked", async () => {
    api.getLeaveCoverage.mockRejectedValueOnce(new Error("network error"));

    renderPage();

    await waitFor(() =>
      expect(screen.getByText("Couldn't load your leave.")).toBeInTheDocument(),
    );
    expect(screen.queryByText(/isn't tracked/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() =>
      expect(screen.getByText(/24\.00 h/)).toBeInTheDocument(),
    );
  });

  it("offers a retry when the list will not load", async () => {
    api.getMyLeaveRequests.mockRejectedValueOnce(new Error("network error"));
    api.getMyLeaveRequests.mockResolvedValue(envelope([row()]));

    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText(/couldn't load your requests/i),
      ).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() =>
      expect(screen.getByText(/24\.00 h/)).toBeInTheDocument(),
    );
  });

  it("offers no company holidays here; they stay on the card", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("My requests")).toBeInTheDocument(),
    );

    expect(
      screen.queryByRole("button", { name: "Company holidays" }),
    ).not.toBeInTheDocument();
  });

  it("starts a new request here, offering every kind of request China has", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "New request" }));

    expect(
      screen.getByRole("heading", { name: "New request" }),
    ).toBeInTheDocument();
    const types = Array.from(screen.getByLabelText("Type").options).map(
      (option) => option.value,
    );
    expect(types).toEqual(["paid", "sick", "unpaid", "exchange"]);
  });

  it("follows the United States rules for somebody there", async () => {
    api.getLeaveCoverage.mockResolvedValue(
      envelope({ isCovered: true, region: "US" }),
    );
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "New request" }));

    expect(
      screen.getByText("Dates in America/Los_Angeles"),
    ).toBeInTheDocument();
    const types = Array.from(screen.getByLabelText("Type").options).map(
      (option) => option.value,
    );
    expect(types).toEqual(["paid", "unpaid"]);
  });

  it("tells the request form who will approve it", async () => {
    api.getLeaveCoverage.mockResolvedValue(
      envelope({
        isCovered: true,
        approverName: "Imogen Hart",
        approverLdap: "ihart",
      }),
    );
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "New request" }));

    expect(
      screen.getByText(
        "Your request goes to Imogen Hart (ihart) for approval.",
      ),
    ).toBeInTheDocument();
  });

  const fileOneDay = () => {
    fireEvent.change(screen.getByLabelText("First day"), {
      target: { value: "2026-08-25" },
    });
    fireEvent.change(screen.getByLabelText("Last day"), {
      target: { value: "2026-08-25" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit" }));
  };

  it("adds a filed request to the list and closes the form", async () => {
    api.submitLeaveRequest.mockResolvedValue(envelope(row({ requestId: 9 })));
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "New request" }));
    api.getMyLeaveRequests.mockResolvedValue(
      envelope([
        row(),
        row({
          requestId: 9,
          type: "sick",
          startDate: "2026-09-08",
          endDate: "2026-09-08",
          hours: "8.00",
          reason: "Dentist",
        }),
      ]),
    );

    fileOneDay();

    await waitFor(() =>
      expect(
        screen.queryByRole("heading", { name: "New request" }),
      ).not.toBeInTheDocument(),
    );
    expect(await screen.findByText("Dentist")).toBeInTheDocument();
    expect(api.getMyLeaveRequests).toHaveBeenCalledTimes(2);
  });

  it("keeps a refused request in the form, not above the list", async () => {
    const refused = new Error("Request failed");
    refused.response = { data: { message: "These days are already covered" } };
    api.submitLeaveRequest.mockRejectedValue(refused);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "New request" }));

    fileOneDay();

    expect(
      await screen.findByText("These days are already covered"),
    ).toBeInTheDocument();
    expect(screen.getAllByText("These days are already covered")).toHaveLength(
      1,
    );
    expect(
      screen.getByRole("heading", { name: "New request" }),
    ).toBeInTheDocument();
  });

  it("does not leave a refused filing on the page once the form is closed", async () => {
    const refused = new Error("Request failed");
    refused.response = { data: { message: "These days are already covered" } };
    api.submitLeaveRequest.mockRejectedValue(refused);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "New request" }));
    fileOneDay();
    await screen.findByText("These days are already covered");

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() =>
      expect(
        screen.queryByRole("heading", { name: "New request" }),
      ).not.toBeInTheDocument(),
    );
    expect(
      screen.queryByText("These days are already covered"),
    ).not.toBeInTheDocument();
  });

  it("shows a refused withdrawal and the request as it now stands", async () => {
    const refused = new Error("Request failed");
    refused.response = {
      data: { message: "This request was already approved." },
    };
    api.withdrawLeaveRequest.mockRejectedValue(refused);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw" }));
    api.getMyLeaveRequests.mockResolvedValue(
      envelope([row({ status: "approved" })]),
    );

    expect(
      await screen.findByText("This request was already approved."),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "Withdraw" }),
      ).not.toBeInTheDocument(),
    );
  });

  it("says when sick leave was approved automatically, and why", async () => {
    api.getMyLeaveRequests.mockResolvedValue(
      envelope([
        row({
          type: "sick",
          status: "approved",
          startDate: "2026-08-25",
          endDate: "2026-08-25",
          hours: "8.00",
          isAutoApproved: true,
        }),
      ]),
    );

    renderPage();

    await waitFor(() =>
      expect(screen.getByText("Approved automatically")).toBeInTheDocument(),
    );
    expect(screen.getByText(/needs nobody's decision/i)).toBeInTheDocument();
    expect(screen.queryByText("Approved")).not.toBeInTheDocument();
  });

  it("explains the hours of a range with the days it did not count", async () => {
    api.getMyLeaveRequests.mockResolvedValue(
      envelope([
        row({
          startDate: "2026-06-18",
          endDate: "2026-06-22",
          hours: "16.00",
          workdays: 2,
          daysNotCounted: [
            { date: "2026-06-19", holidayName: "Dragon Boat Festival" },
            { date: "2026-06-21", holidayName: null },
            { date: "2026-06-22", holidayName: null },
          ],
        }),
      ]),
    );

    renderPage();

    await waitFor(() =>
      expect(screen.getByText(/2 working days · 16\.00 h/)).toBeInTheDocument(),
    );
    expect(
      screen.getByText(
        "Not counted: Jun 19 (Dragon Boat Festival), Jun 21 (weekend), Jun 22 (weekend)",
      ),
    ).toBeInTheDocument();
  });
});
