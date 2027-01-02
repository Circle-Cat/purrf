import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import LeaveBalancesPage from "@/pages/Leave/BalancesPage";
import * as api from "@/api/leaveApi";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { FEATURE_FLAGS } from "@/constants/FeatureFlags";

vi.mock("@/api/leaveApi");
vi.mock("@/hooks/useFeatureFlags", () => ({ useFeatureFlags: vi.fn() }));

const envelope = (data) => ({ success: true, message: "ok", data });

const person = (overrides = {}) => ({
  userId: 10,
  ldap: "ann",
  name: "Ann Employee",
  region: "CN",
  level: "L3",
  annualHours: 80,
  balanceHours: "72.00",
  pendingHours: "0.00",
  availableHours: "72.00",
  problems: [],
  ...overrides,
});

const overview = (overrides = {}) => ({
  people: [person()],
  excluded: {
    left: [],
    noHireDate: [],
    unreadable: [],
    unresolved: [],
    notInternal: [],
  },
  profileCount: 1,
  ...overrides,
});

const renderPage = (props = {}) =>
  render(
    <MemoryRouter initialEntries={["/leave/balances"]}>
      <Routes>
        <Route
          path="/leave/balances"
          element={<LeaveBalancesPage {...props} />}
        />
        <Route path="/dashboard/me" element={<p>Personal dashboard</p>} />
      </Routes>
    </MemoryRouter>,
  );

describe("LeaveBalancesPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useFeatureFlags.mockReturnValue({ [FEATURE_FLAGS.LEAVE_MANAGEMENT]: true });
    api.getLeaveBalances.mockResolvedValue(envelope(overview()));
  });

  it("counts who is accruing against the profiles considered", async () => {
    // So a reader does not have to add the exclusion lists up and hope the
    // total matches.
    api.getLeaveBalances.mockResolvedValue(
      envelope(overview({ profileCount: 5 })),
    );

    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText(/Covered: 1 of 5 directory profiles/),
      ).toBeInTheDocument(),
    );
  });

  it("keeps each way of being left out apart, with what fixes it", async () => {
    // One list would hide that a missing hire date is an Azure fix while an
    // unresolved ldap is a purrf account that does not exist.
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          excluded: {
            left: ["zoe"],
            noHireDate: ["carol"],
            unreadable: [],
            unresolved: ["dave"],
            notInternal: [],
          },
        }),
      ),
    );

    renderPage();

    await waitFor(() =>
      expect(screen.getByText(/No purrf account — 1/)).toBeInTheDocument(),
    );
    expect(screen.getByText(/No hire date in Azure — 1/)).toBeInTheDocument();
    expect(screen.getByText(/Left — 1/)).toBeInTheDocument();
    expect(screen.queryByText(/Unreadable profile/)).not.toBeInTheDocument();
  });

  it("flags somebody who accrues normally and still cannot file", async () => {
    // Absent from every exclusion list, because the run pays them. That is
    // exactly why nothing else reports them.
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [person({ problems: ["missing_manager"] })],
        }),
      ),
    );

    renderPage();

    await waitFor(() =>
      expect(screen.getByText(/No manager in Azure — 1/)).toBeInTheDocument(),
    );
    expect(
      screen.getByText(/cannot file a single request/i),
    ).toBeInTheDocument();
  });

  it("separates a broken job title from a legitimate L1", async () => {
    // Both accrue zero hours a year, so the figure says nothing. Only the
    // recorded problem tells them apart.
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [
            person({ ldap: "ann", level: "L1", annualHours: 0 }),
            person({
              userId: 11,
              ldap: "bob",
              name: "Bob Report",
              level: null,
              annualHours: 0,
              problems: ["unparseable_job_title"],
            }),
          ],
          profileCount: 2,
        }),
      ),
    );

    renderPage();

    await waitFor(() =>
      expect(screen.getByText(/carries no level — 1/i)).toBeInTheDocument(),
    );
    expect(screen.getByText(/Accruing zero hours a year/i)).toBeInTheDocument();
  });

  it("splits the negative balances by level", async () => {
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [
            person({ ldap: "ann", level: "L1", balanceHours: "-24.00" }),
            person({
              userId: 11,
              ldap: "bob",
              name: "Bob Report",
              level: "L3",
              balanceHours: "-8.00",
            }),
          ],
          profileCount: 2,
        }),
      ),
    );

    renderPage();

    await waitFor(() =>
      expect(screen.getByText("Below zero")).toBeInTheDocument(),
    );
    expect(screen.getByText(/no annual entitlement/i)).toBeInTheDocument();
    expect(screen.getByText(/L3 — 1/)).toBeInTheDocument();
  });

  it("says so when nobody is accruing, and names the likely cause", async () => {
    api.getLeaveBalances.mockResolvedValue(
      envelope(overview({ people: [], profileCount: 0 })),
    );

    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText(/nightly sync may not have run/i),
      ).toBeInTheDocument(),
    );
  });

  it("asks once more before writing a correction, because it cannot be undone", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Ann Employee")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Correct" }));
    fireEvent.change(screen.getByLabelText("Hours"), {
      target: { value: "-8.00" },
    });
    fireEvent.change(screen.getByLabelText("Effective date"), {
      target: { value: "2026-08-20" },
    });
    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "  Leave taken in March  " },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Write the correction" }),
    );

    expect(screen.getByText(/cannot be undone/i)).toBeInTheDocument();
    expect(api.adjustLeaveBalance).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Yes, write it" }));

    await waitFor(() => expect(api.adjustLeaveBalance).toHaveBeenCalled());
    expect(api.adjustLeaveBalance.mock.calls[0][0]).toEqual({
      userId: 10,
      hours: "-8.00",
      effectiveDate: "2026-08-20",
      note: "Leave taken in March",
    });
  });

  it("shows the balance the server computed, not one added up here", async () => {
    api.adjustLeaveBalance.mockResolvedValue(
      envelope({
        userId: 10,
        hours: "-8.00",
        effectiveDate: "2026-08-20",
        note: "Leave taken in March",
        balanceHours: "64.00",
      }),
    );

    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Ann Employee")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Correct" }));
    fireEvent.change(screen.getByLabelText("Hours"), {
      target: { value: "-8.00" },
    });
    fireEvent.change(screen.getByLabelText("Effective date"), {
      target: { value: "2026-08-20" },
    });
    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "Leave taken in March" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Write the correction" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Yes, write it" }));

    await waitFor(() =>
      expect(screen.getByText(/balance is now 64\.00 h/)).toBeInTheDocument(),
    );
  });

  it("disables Write the correction until hours, date, and note are filled", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Ann Employee")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Correct" }));
    const write = screen.getByRole("button", { name: "Write the correction" });

    expect(write).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Hours"), {
      target: { value: "-1" },
    });
    expect(write).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Effective date"), {
      target: { value: "2026-08-20" },
    });
    expect(write).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "   " },
    });
    expect(write).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "manual correction" },
    });
    expect(write).toBeEnabled();
  });

  it("does not show a late correction result under a different person", async () => {
    let release;
    api.adjustLeaveBalance.mockReturnValue(
      new Promise((resolve) => {
        release = resolve;
      }),
    );
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [
            person({ userId: 10, ldap: "ann", name: "Ann Employee" }),
            person({ userId: 11, ldap: "bob", name: "Bob Report" }),
          ],
          profileCount: 2,
        }),
      ),
    );

    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Ann Employee")).toBeInTheDocument(),
    );

    const correctButtons = screen.getAllByRole("button", { name: "Correct" });
    fireEvent.click(correctButtons[0]);
    fireEvent.change(screen.getByLabelText("Hours"), {
      target: { value: "-1" },
    });
    fireEvent.change(screen.getByLabelText("Effective date"), {
      target: { value: "2026-08-20" },
    });
    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "A correction" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Write the correction" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Yes, write it" }));

    fireEvent.keyDown(document, { key: "Escape", code: "Escape" });
    await waitFor(() =>
      expect(
        screen.queryByText("Correct Ann Employee's balance"),
      ).not.toBeInTheDocument(),
    );
    release(
      envelope({
        userId: 10,
        hours: "-1.00",
        effectiveDate: "2026-08-20",
        note: "A correction",
        balanceHours: "71.00",
      }),
    );
    await waitFor(() => expect(api.getLeaveBalances).toHaveBeenCalledTimes(2));

    const correctButtonsAfter = screen.getAllByRole("button", {
      name: "Correct",
    });
    fireEvent.click(correctButtonsAfter[1]);

    expect(
      screen.getByText("Correct Bob Report's balance"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/balance is now/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Wrote -1.00 h/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Hours")).toHaveValue("");
    expect(screen.getByLabelText("Effective date")).toHaveValue("");
    expect(screen.getByLabelText("Note")).toHaveValue("");
  });

  it("shows the server's refusal", async () => {
    api.adjustLeaveBalance.mockRejectedValue(
      Object.assign(new Error("Request failed"), {
        response: {
          data: { message: "A leave adjustment needs a note saying why." },
        },
      }),
    );

    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Ann Employee")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Correct" }));
    fireEvent.change(screen.getByLabelText("Hours"), {
      target: { value: "8.00" },
    });
    fireEvent.change(screen.getByLabelText("Effective date"), {
      target: { value: "2026-08-20" },
    });
    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "manual correction" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Write the correction" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Yes, write it" }));

    await waitFor(() =>
      expect(
        screen.getByText("A leave adjustment needs a note saying why."),
      ).toBeInTheDocument(),
    );
  });

  it("does not carry one person's refusal into the next correction", async () => {
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [
            person(),
            person({ userId: 11, name: "Bo Second", ldap: "bsecond" }),
          ],
        }),
      ),
    );
    api.adjustLeaveBalance.mockRejectedValue(
      Object.assign(new Error("Request failed"), {
        response: {
          data: { message: "A leave adjustment needs a note saying why." },
        },
      }),
    );

    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Ann Employee")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getAllByRole("button", { name: "Correct" })[0]);
    fireEvent.change(screen.getByLabelText("Hours"), {
      target: { value: "8.00" },
    });
    fireEvent.change(screen.getByLabelText("Effective date"), {
      target: { value: "2026-08-20" },
    });
    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "manual correction" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Write the correction" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Yes, write it" }));
    await waitFor(() =>
      expect(
        screen.getByText("A leave adjustment needs a note saying why."),
      ).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    fireEvent.click(screen.getAllByRole("button", { name: "Correct" })[1]);

    expect(
      screen.queryByText("A leave adjustment needs a note saying why."),
    ).not.toBeInTheDocument();
  });

  it("corrects the person whose row was clicked, with no id to mistype", async () => {
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [
            person(),
            person({ userId: 11, ldap: "bob", name: "Bob Report" }),
          ],
          profileCount: 2,
        }),
      ),
    );
    api.adjustLeaveBalance.mockResolvedValue(
      envelope({
        userId: 11,
        hours: "8.00",
        effectiveDate: "2026-08-20",
        note: "",
        balanceHours: "80.00",
      }),
    );

    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Bob Report")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getAllByRole("button", { name: "Correct" })[1]);
    expect(
      screen.getByText(/Correct Bob Report's balance/),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Hours"), {
      target: { value: "8.00" },
    });
    fireEvent.change(screen.getByLabelText("Effective date"), {
      target: { value: "2026-08-20" },
    });
    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "manual correction" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Write the correction" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Yes, write it" }));

    await waitFor(() => expect(api.adjustLeaveBalance).toHaveBeenCalled());
    expect(api.adjustLeaveBalance.mock.calls[0][0].userId).toBe(11);
  });

  it("hides the pending breakdown when nothing is pending, while keeping the balance visible", async () => {
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [
            person({
              balanceHours: "72.00",
              pendingHours: "0.00",
              availableHours: "72.00",
            }),
          ],
        }),
      ),
    );

    renderPage();

    await waitFor(() =>
      expect(screen.getByText("Ann Employee")).toBeInTheDocument(),
    );

    expect(screen.getByText(/72\.00 h/)).toBeInTheDocument();
    expect(screen.queryByText(/h pending/)).not.toBeInTheDocument();
  });

  it("shows pending and available hours, highlighting negative availability in rose", async () => {
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [
            person({
              userId: 10,
              ldap: "ann",
              name: "Ann Employee",
              balanceHours: "40.00",
              pendingHours: "16.00",
              availableHours: "24.00",
            }),
            person({
              userId: 11,
              ldap: "bob",
              name: "Bob Report",
              balanceHours: "4.00",
              pendingHours: "8.00",
              availableHours: "-4.00",
            }),
          ],
          profileCount: 2,
        }),
      ),
    );

    renderPage();

    await waitFor(() =>
      expect(screen.getByText("Ann Employee")).toBeInTheDocument(),
    );

    expect(screen.getByText(/16\.00 h pending/)).toBeInTheDocument();

    const positiveAvailable = screen.getByText(/24\.00 h available/);
    expect(positiveAvailable).toBeInTheDocument();
    expect(positiveAvailable).toHaveClass("text-muted-foreground");

    const bobPending = screen.getByText(/8\.00 h pending/);
    expect(bobPending).toBeInTheDocument();
    expect(bobPending).toHaveClass("text-muted-foreground");
    expect(bobPending).not.toHaveClass("text-rose-600");
    expect(bobPending.parentElement).not.toHaveClass("text-rose-600");

    const negativeAvailable = screen.getByText(/-4\.00 h available/);
    expect(negativeAvailable).toBeInTheDocument();
    expect(negativeAvailable).toHaveClass("text-rose-600");
  });

  it("lists one region at a time beside the total for both", async () => {
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [
            person(),
            person({ userId: 11, name: "Uma Stone", region: "US" }),
          ],
          profileCount: 3,
        }),
      ),
    );

    renderPage({ region: "US" });

    expect(await screen.findByText("Uma Stone")).toBeInTheDocument();
    expect(screen.queryByText("Ann Employee")).not.toBeInTheDocument();
    expect(screen.getByText("United States — 1")).toBeInTheDocument();
    expect(screen.getByText(/Covered: 2 of 3/)).toBeInTheDocument();
  });

  it("says a region is empty without blaming the sync", async () => {
    renderPage({ region: "US" });

    expect(
      await screen.findByText("Nobody in United States is covered."),
    ).toBeInTheDocument();
  });

  it("shows and corrects somebody in the United States in days only", async () => {
    api.getLeaveBalances.mockResolvedValue(
      envelope(
        overview({
          people: [
            person({
              region: "US",
              level: null,
              annualHours: 48,
              balanceHours: "32.00",
            }),
          ],
        }),
      ),
    );
    api.adjustLeaveBalance.mockResolvedValue(
      envelope({
        userId: 10,
        hours: "-8.00",
        effectiveDate: "2026-08-20",
        note: "",
        balanceHours: "24.00",
      }),
    );

    renderPage({ region: "US" });

    expect(await screen.findByText("6 days a year")).toBeInTheDocument();
    expect(screen.getByText("4 days")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Correct" }));

    const write = (days) => {
      fireEvent.change(screen.getByLabelText("Days"), {
        target: { value: days },
      });
      fireEvent.change(screen.getByLabelText("Effective date"), {
        target: { value: "2026-08-20" },
      });
      fireEvent.change(screen.getByLabelText("Note"), {
        target: { value: "manual correction" },
      });
      fireEvent.click(
        screen.getByRole("button", { name: "Write the correction" }),
      );
    };

    write("-0.5");
    expect(
      screen.getByRole("button", { name: "Write the correction" }),
    ).toBeDisabled();
    expect(api.adjustLeaveBalance).not.toHaveBeenCalled();

    write("-1");
    expect(
      screen.getByText(/Write -1 day to Ann Employee/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Yes, write it" }));

    expect(
      await screen.findByText("Wrote -1 day dated 2026-08-20."),
    ).toBeInTheDocument();
    expect(screen.getByText(/balance is now 3 days/)).toBeInTheDocument();
    expect(api.adjustLeaveBalance.mock.calls[0][0].hours).toBe("-8.00");
    expect(screen.queryByText(/hours?\b| h\b/i)).not.toBeInTheDocument();
  });
});
