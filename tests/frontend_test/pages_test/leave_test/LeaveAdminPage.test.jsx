import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import LeaveAdminPage from "@/pages/Leave/AdminPage";
import * as api from "@/api/leaveApi";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { FEATURE_FLAGS } from "@/constants/FeatureFlags";
import { useLeaveBalances } from "@/pages/Leave/hooks/useLeaveBalances";
import { FlagsContext } from "@/context/flags";
import { useAuth } from "@/context/auth";
import { PERMISSIONS } from "@/constants/Permissions";

vi.mock("@/api/leaveApi");
vi.mock("@/pages/Leave/hooks/useLeaveBalances");
vi.mock("@/hooks/useFeatureFlags", () => ({ useFeatureFlags: vi.fn() }));
vi.mock("@/context/auth", () => ({ useAuth: vi.fn() }));

const envelope = (data) => ({ success: true, message: "ok", data });

const renderPage = (entry = "/leave/admin") =>
  render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/leave/admin" element={<LeaveAdminPage />} />
        <Route path="/dashboard/me" element={<p>Personal dashboard</p>} />
      </Routes>
    </MemoryRouter>,
  );

describe("LeaveAdminPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuth.mockReturnValue({ permissions: [PERMISSIONS.LEAVE_ADMIN] });

    vi.mocked(useLeaveBalances).mockReturnValue({
      people: [
        {
          userId: 42,
          name: "Alice Smith",
          ldap: "asmith",
          region: "CN",
          annualHours: 160,
          balanceHours: "40.00",
          pendingHours: "0.00",
          availableHours: "40.00",
          level: "L3",
          problems: [],
        },
      ],
      excluded: {},
      profileCount: 1,
      isLoading: false,
      loadError: false,
      isSaving: false,
      saveError: null,
      lastResult: null,
      clearResult: vi.fn(),
      load: vi.fn(),
      adjust: vi.fn(),
    });

    useFeatureFlags.mockReturnValue({ [FEATURE_FLAGS.LEAVE_MANAGEMENT]: true });
    api.getLeaveBalances.mockResolvedValue(
      envelope({
        people: [],
        excluded: {
          left: [],
          noHireDate: [],
          unreadable: [],
          unresolved: [],
          notInternal: [],
        },
        profileCount: 0,
      }),
    );
    api.getLeaveHolidayYears.mockResolvedValue(
      envelope({ years: [2026], currentYear: 2026, nextYear: 2027 }),
    );
    api.getLeaveHolidays.mockResolvedValue(
      envelope({ year: 2026, totalDays: 0, segments: [] }),
    );

    api.getLeaveLedger.mockResolvedValue(
      envelope({
        entries: [],
        totalEntries: 0,
      }),
    );
    api.getLeaveApprovals.mockResolvedValue(envelope([]));
  });

  it("does not send somebody away while flags are still loading", () => {
    useFeatureFlags.mockReturnValue({});

    render(
      <FlagsContext.Provider
        value={{ flags: {}, setFlags: () => {}, ready: false }}
      >
        <MemoryRouter initialEntries={["/leave/admin"]}>
          <Routes>
            <Route path="/leave/admin" element={<LeaveAdminPage />} />
            <Route path="/dashboard/me" element={<p>Personal dashboard</p>} />
          </Routes>
        </MemoryRouter>
      </FlagsContext.Provider>,
    );

    expect(screen.queryByText("Personal dashboard")).not.toBeInTheDocument();
  });

  it("sends somebody away when the feature is switched off", () => {
    useFeatureFlags.mockReturnValue({
      [FEATURE_FLAGS.LEAVE_MANAGEMENT]: false,
    });

    renderPage();

    expect(screen.getByText("Personal dashboard")).toBeInTheDocument();
    expect(api.getLeaveBalances).not.toHaveBeenCalled();
  });

  it("shows an admin the administrative tabs and no approvals", async () => {
    renderPage();

    await waitFor(() =>
      expect(screen.getByText("Leave management")).toBeInTheDocument(),
    );
    expect(
      screen.queryByRole("tab", { name: "Approvals" }),
    ).not.toBeInTheDocument();
    expect(api.getLeaveApprovals).not.toHaveBeenCalled();
    expect(screen.getByRole("tab", { name: "Balances" })).toBeInTheDocument();
    expect(
      screen.getByRole("tab", { name: "Yearly setup" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Ledger" })).toBeInTheDocument();
  });

  const editTheCalendar = async () => {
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
    renderPage();
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Yearly setup" }));
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );
    fireEvent.change(screen.getByDisplayValue("National Day"), {
      target: { value: "Golden Week" },
    });
  };

  it("asks before leaving the calendar with unsaved edits", async () => {
    await editTheCalendar();

    fireEvent.mouseDown(screen.getByRole("tab", { name: "Balances" }));
    expect(screen.getByText("Discard unsaved changes?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));

    expect(screen.getByDisplayValue("Golden Week")).toBeInTheDocument();
  });

  it("leaves the calendar once the edits are given up", async () => {
    await editTheCalendar();

    fireEvent.mouseDown(screen.getByRole("tab", { name: "Balances" }));
    fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));

    await waitFor(() =>
      expect(screen.getByText("Alice Smith")).toBeInTheDocument(),
    );
    expect(screen.queryByDisplayValue("Golden Week")).not.toBeInTheDocument();
  });

  it("opens on the balances, which is what an admin comes to read", async () => {
    renderPage();

    await waitFor(() => expect(useLeaveBalances).toHaveBeenCalled());
    expect(screen.getByText("Alice Smith")).toBeInTheDocument();
  });

  it("switches to Ledger tab and passes userId when 'View history' is clicked in Balances", async () => {
    api.getLeaveLedger.mockResolvedValueOnce(
      envelope({
        entries: [
          {
            leaveLedgerId: 101,
            userId: 42,
            name: "Alice Smith",
            ldap: "asmith",
            hours: "40.00",
            entryType: "weekly_accrual",
            effectiveDate: "2026-01-01",
          },
        ],
        totalEntries: 1,
        people: [{ userId: 42, name: "Alice Smith", ldap: "asmith" }],
      }),
    );

    renderPage();

    await waitFor(() => {
      expect(screen.getByText("Alice Smith")).toBeInTheDocument();
    });

    const viewHistoryButton = screen.getByRole("button", {
      name: "View history",
    });
    fireEvent.click(viewHistoryButton);

    await waitFor(() => {
      expect(api.getLeaveLedger).toHaveBeenCalledWith({
        userId: 42,
        region: "CN",
        page: 1,
        pageSize: 50,
      });
    });

    await waitFor(() => {
      const select = screen.getByLabelText(/Filter by Person/i);
      expect(select).toHaveValue("42");
    });
  });

  it("opens somebody's history in the region their balance was read in", async () => {
    useLeaveBalances.mockReturnValue({
      ...useLeaveBalances(),
      people: [
        {
          userId: 43,
          name: "Uma Stone",
          ldap: "ustone",
          region: "US",
          annualHours: 48,
          balanceHours: "32.00",
          pendingHours: "0.00",
          availableHours: "32.00",
          level: null,
          problems: [],
        },
      ],
    });
    renderPage();

    expect(screen.queryByText("Uma Stone")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Region"), {
      target: { value: "US" },
    });
    fireEvent.click(screen.getByRole("button", { name: "View history" }));

    await waitFor(() =>
      expect(api.getLeaveLedger).toHaveBeenLastCalledWith({
        userId: 43,
        region: "US",
        page: 1,
        pageSize: 50,
      }),
    );

    fireEvent.change(screen.getByLabelText("Region"), {
      target: { value: "CN" },
    });

    await waitFor(() =>
      expect(api.getLeaveLedger).toHaveBeenLastCalledWith({
        userId: null,
        region: "CN",
        page: 1,
        pageSize: 50,
      }),
    );
  });

  it("shows an approver only the approvals, open by default", async () => {
    useAuth.mockReturnValue({ permissions: [PERMISSIONS.LEAVE_APPROVE] });

    renderPage();

    await waitFor(() =>
      expect(screen.getByText("Waiting on you")).toBeInTheDocument(),
    );
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual([
      "Approvals",
    ]);
    expect(useLeaveBalances).not.toHaveBeenCalled();
    expect(api.getLeaveHolidays).not.toHaveBeenCalled();
  });

  it("opens on the approvals for somebody holding both permissions", async () => {
    useAuth.mockReturnValue({
      permissions: [PERMISSIONS.LEAVE_ADMIN, PERMISSIONS.LEAVE_APPROVE],
    });

    renderPage();

    await waitFor(() =>
      expect(screen.getByText("Waiting on you")).toBeInTheDocument(),
    );
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual([
      "Approvals",
      "Balances",
      "Yearly setup",
      "Ledger",
    ]);
  });

  it("opens the tab the address names", async () => {
    useAuth.mockReturnValue({
      permissions: [PERMISSIONS.LEAVE_ADMIN, PERMISSIONS.LEAVE_APPROVE],
    });

    renderPage("/leave/admin?tab=balances");

    await waitFor(() =>
      expect(screen.getByText("Alice Smith")).toBeInTheDocument(),
    );
    expect(api.getLeaveApprovals).not.toHaveBeenCalled();
  });

  it("falls back to the first tab the viewer has when the address names another", async () => {
    useAuth.mockReturnValue({ permissions: [PERMISSIONS.LEAVE_APPROVE] });

    renderPage("/leave/admin?tab=balances");

    await waitFor(() =>
      expect(screen.getByText("Waiting on you")).toBeInTheDocument(),
    );
    expect(useLeaveBalances).not.toHaveBeenCalled();
  });
});
