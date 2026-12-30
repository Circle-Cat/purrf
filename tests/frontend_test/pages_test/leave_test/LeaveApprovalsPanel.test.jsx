import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";

import LeaveApprovalsPanel from "@/pages/Leave/ApprovalsPage";
import * as api from "@/api/leaveApi";

vi.mock("@/api/leaveApi");

const row = (overrides = {}) => ({
  requestId: 1,
  userId: 10,
  region: "CN",
  employeeName: "Ann Employee",
  employeeLdap: "aemployee",
  requiredNoticeWorkdays: 6,
  balanceBefore: "88.25",
  balanceAfter: "80.25",
  type: "paid",
  status: "pending",
  startDate: "2026-08-13",
  endDate: "2026-08-15",
  startTime: null,
  endTime: null,
  hours: "24.00",
  isOverdraft: false,
  isLateNotice: false,
  reason: "Holiday",
  approverUserId: 20,
  decidedBy: null,
  decidedAt: null,
  ...overrides,
});

const envelope = (rows) => ({ success: true, message: "ok", data: rows });

describe("LeaveApprovalsPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("separates what is waiting from what was decided", async () => {
    api.getLeaveApprovals.mockResolvedValue(
      envelope([
        row({ requestId: 1, employeeName: "Ann Employee" }),
        row({
          requestId: 2,
          employeeName: "Bob Report",
          status: "rejected",
          decidedBy: 20,
        }),
      ]),
    );

    render(<LeaveApprovalsPanel />);

    await waitFor(() =>
      expect(screen.getByText("Waiting on you")).toBeInTheDocument(),
    );
    expect(screen.getByText("Decided")).toBeInTheDocument();
    expect(screen.getByText(/Ann Employee/)).toBeInTheDocument();
    expect(screen.getByText("Rejected")).toBeInTheDocument();
  });

  it("says so when nothing was filed against the viewer", async () => {
    api.getLeaveApprovals.mockResolvedValue(envelope([]));

    render(<LeaveApprovalsPanel />);

    await waitFor(() =>
      expect(
        screen.getByText(/nothing is waiting on you/i),
      ).toBeInTheDocument(),
    );
    expect(screen.getByText(/nothing decided yet/i)).toBeInTheDocument();
  });

  it("offers a retry when the list will not load", async () => {
    api.getLeaveApprovals.mockRejectedValueOnce(new Error("network error"));
    api.getLeaveApprovals.mockResolvedValue(envelope([row()]));

    render(<LeaveApprovalsPanel />);

    await waitFor(() =>
      expect(
        screen.getByText(/couldn't load your approvals/i),
      ).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() =>
      expect(screen.getByText(/Ann Employee/)).toBeInTheDocument(),
    );
  });

  it("says a failed decision recorded nothing", async () => {
    api.getLeaveApprovals.mockResolvedValue(envelope([row()]));
    api.decideLeaveRequest.mockRejectedValue(new Error("network error"));

    render(<LeaveApprovalsPanel />);
    await waitFor(() =>
      expect(screen.getByText(/Ann Employee/)).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.change(screen.getByLabelText(/Reason/), {
      target: { value: "Team is short that week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));

    await waitFor(() =>
      expect(screen.getByText(/nothing was recorded/i)).toBeInTheDocument(),
    );
  });

  it("keeps the reason typed when a rejection fails", async () => {
    // The queue is re-read after a failure. Dropping to "Loading…" while it
    // did would unmount the row and throw away what the approver wrote. The
    // re-read is held open so the test sees the page while it is in flight.
    let finishReload;
    api.getLeaveApprovals
      .mockResolvedValueOnce(envelope([row()]))
      .mockReturnValueOnce(
        new Promise((resolve) => {
          finishReload = resolve;
        }),
      );
    api.decideLeaveRequest.mockRejectedValue(new Error("network error"));

    render(<LeaveApprovalsPanel />);
    await waitFor(() =>
      expect(screen.getByText(/Ann Employee/)).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.change(screen.getByLabelText(/Reason/), {
      target: { value: "Team is short that week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));

    await waitFor(() => expect(api.getLeaveApprovals).toHaveBeenCalledTimes(2));
    expect(screen.getByLabelText(/Reason/)).toHaveValue(
      "Team is short that week",
    );

    finishReload(envelope([row()]));

    await waitFor(() =>
      expect(screen.getByText(/nothing was recorded/i)).toBeInTheDocument(),
    );
    expect(screen.getByLabelText(/Reason/)).toHaveValue(
      "Team is short that week",
    );
  });

  it("names the calendar the dates belong to", async () => {
    api.getLeaveApprovals.mockResolvedValue(envelope([]));

    render(<LeaveApprovalsPanel />);

    await waitFor(() =>
      expect(screen.getByText(/Shanghai/)).toBeInTheDocument(),
    );
  });

  it("shows one region at a time and says what waits in the other", async () => {
    api.getLeaveApprovals.mockResolvedValue(
      envelope([
        row({ requestId: 1, employeeName: "Ann Employee" }),
        row({ requestId: 2, employeeName: "Uma Stone", region: "US" }),
        row({ requestId: 3, employeeName: "Vic Stone", region: "US" }),
      ]),
    );

    render(<LeaveApprovalsPanel />);

    expect(await screen.findByText("Ann Employee")).toBeInTheDocument();
    expect(screen.queryByText("Uma Stone")).not.toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "2 waiting in United States" }),
    );

    expect(screen.getByText("Uma Stone")).toBeInTheDocument();
    expect(screen.queryByText("Ann Employee")).not.toBeInTheDocument();
    expect(
      screen.getByText("Dates in America/Los_Angeles"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "1 waiting in China" }),
    ).toBeInTheDocument();
  });

  it("opens where something is waiting and stays there once it is decided", async () => {
    const china = row({ requestId: 1, status: "rejected" });
    const us = { requestId: 2, employeeName: "Uma Stone", region: "US" };
    api.getLeaveApprovals
      .mockResolvedValueOnce(envelope([china, row(us)]))
      .mockResolvedValue(envelope([china, row({ ...us, status: "approved" })]));
    api.decideLeaveRequest.mockResolvedValue(envelope({}));

    render(<LeaveApprovalsPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, approve" }));

    expect(
      await screen.findByText("Nothing is waiting on you."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Region")).toHaveValue("US");
    expect(screen.getByText("Uma Stone")).toBeInTheDocument();
  });

  it("marks sick leave that was approved automatically", async () => {
    api.getLeaveApprovals.mockResolvedValue(
      envelope([
        row({
          requestId: 2,
          type: "sick",
          status: "approved",
          startDate: "2026-08-13",
          endDate: "2026-08-13",
          hours: "8.00",
          balanceBefore: null,
          balanceAfter: null,
          isAutoApproved: true,
        }),
        row({
          requestId: 3,
          employeeName: "Cat Colleague",
          status: "approved",
          balanceBefore: null,
          balanceAfter: null,
          decidedBy: 20,
          isAutoApproved: false,
        }),
      ]),
    );

    render(<LeaveApprovalsPanel />);

    await waitFor(() =>
      expect(screen.getByText("Approved automatically")).toBeInTheDocument(),
    );
    expect(screen.getByText(/needs nobody's decision/i)).toBeInTheDocument();
    expect(screen.getByText("Approved")).toBeInTheDocument();
  });

  it("lists decided requests in the order the server sends", async () => {
    // The server puts the latest leave first; re-sorting here would put a
    // second ordering rule on the page.
    api.getLeaveApprovals.mockResolvedValue(
      envelope([
        row({
          requestId: 4,
          employeeName: "Later Leave",
          status: "rejected",
          startDate: "2026-09-01",
          endDate: "2026-09-01",
        }),
        row({
          requestId: 5,
          employeeName: "Earlier Leave",
          status: "rejected",
          startDate: "2026-08-04",
          endDate: "2026-08-04",
        }),
      ]),
    );

    render(<LeaveApprovalsPanel />);

    await waitFor(() =>
      expect(screen.getByText(/Later Leave/)).toBeInTheDocument(),
    );
    const names = screen
      .getAllByText(/^(Later|Earlier) Leave$/)
      .map((node) => node.textContent);
    expect(names[0]).toMatch(/Later Leave/);
    expect(names[1]).toMatch(/Earlier Leave/);
  });

  it("shows the working days and the days not counted", async () => {
    api.getLeaveApprovals.mockResolvedValue(
      envelope([
        row({
          endDate: "2026-08-18",
          hours: "32.00",
          workdays: 4,
          daysNotCounted: [
            { date: "2026-08-16", holidayName: null },
            { date: "2026-08-17", holidayName: null },
          ],
        }),
      ]),
    );

    render(<LeaveApprovalsPanel />);

    await waitFor(() =>
      expect(screen.getByText(/4 working days · 32\.00 h/)).toBeInTheDocument(),
    );
    expect(
      screen.getByText("Not counted: Aug 16 (weekend), Aug 17 (weekend)"),
    ).toBeInTheDocument();
  });
});
