import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import LeaveCalendarAdminPage from "@/pages/Leave/CalendarAdminPage";
import * as api from "@/api/leaveApi";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { FEATURE_FLAGS } from "@/constants/FeatureFlags";

vi.mock("@/api/leaveApi");
vi.mock("@/hooks/useFeatureFlags", () => ({ useFeatureFlags: vi.fn() }));

const envelope = (data) => ({ success: true, message: "ok", data });

const segment = (overrides = {}) => ({
  name: "National Day",
  startDate: "2026-10-01",
  endDate: "2026-10-03",
  dayCount: 3,
  isExchangeable: true,
  ...overrides,
});

const renderPage = () =>
  render(
    <MemoryRouter initialEntries={["/leave/calendar"]}>
      <Routes>
        <Route path="/leave/calendar" element={<LeaveCalendarAdminPage />} />
        <Route path="/dashboard/me" element={<p>Personal dashboard</p>} />
      </Routes>
    </MemoryRouter>,
  );

describe("LeaveCalendarAdminPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useFeatureFlags.mockReturnValue({ [FEATURE_FLAGS.LEAVE_MANAGEMENT]: true });
    api.getLeaveHolidayYears.mockResolvedValue(
      envelope({ years: [2026], currentYear: 2026, nextYear: 2027 }),
    );
    api.getLeaveHolidays.mockResolvedValue(
      envelope({ year: 2026, totalDays: 3, segments: [segment()] }),
    );
    api.replaceLeaveHolidays.mockResolvedValue(
      envelope({ year: 2026, totalDays: 3, segments: [segment()] }),
    );
  });

  it("shows the year as entered, with its day count", async () => {
    renderPage();

    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );
    expect(screen.getByText(/2026 — 1 holidays, 3 days/)).toBeInTheDocument();
  });

  it("says which days of the week are working days", async () => {
    renderPage();

    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );
    expect(
      screen.getByText(
        "Dates in Asia/Shanghai · Working days are Tuesday to Saturday. Sunday and Monday are days off.",
      ),
    ).toBeInTheDocument();
  });

  it("says what an empty year would do, rather than looking blank", async () => {
    api.getLeaveHolidays.mockResolvedValue(
      envelope({ year: 2026, totalDays: 0, segments: [] }),
    );

    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText(/refuses every leave request dated in it/i),
      ).toBeInTheDocument(),
    );
  });

  const editName = async () => {
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );
    fireEvent.change(screen.getByDisplayValue("National Day"), {
      target: { value: "Golden Week" },
    });
  };

  it("asks before another year throws away unsaved edits", async () => {
    renderPage();
    await editName();

    fireEvent.change(screen.getByLabelText("Year"), {
      target: { value: "2027" },
    });
    expect(screen.getByText("Discard unsaved changes?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));

    expect(screen.getByDisplayValue("Golden Week")).toBeInTheDocument();
    expect(api.getLeaveHolidays).not.toHaveBeenCalledWith("CN", 2027);
  });

  it("moves to the other year once the edits are given up", async () => {
    renderPage();
    await editName();

    fireEvent.change(screen.getByLabelText("Year"), {
      target: { value: "2027" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));

    await waitFor(() =>
      expect(api.getLeaveHolidays).toHaveBeenCalledWith("CN", 2027),
    );
  });

  it("changes year without asking when nothing is unsaved", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    fireEvent.change(screen.getByLabelText("Year"), {
      target: { value: "2027" },
    });

    expect(
      screen.queryByText("Discard unsaved changes?"),
    ).not.toBeInTheDocument();
    await waitFor(() =>
      expect(api.getLeaveHolidays).toHaveBeenCalledWith("CN", 2027),
    );
  });

  it("does not save an empty year", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Remove" }));

    expect(
      screen.getByRole("button", { name: "Save the year" }),
    ).toBeDisabled();
  });

  it("marks a holiday that ends before it starts, and will not save", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    fireEvent.change(screen.getByLabelText("Last day"), {
      target: { value: "2026-09-30" },
    });

    expect(screen.getByText("It ends before it starts.")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Save the year" }),
    ).toBeDisabled();
  });

  it("can be saved again once the problem is fixed", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    fireEvent.change(screen.getByLabelText("Last day"), {
      target: { value: "2026-09-30" },
    });
    fireEvent.change(screen.getByLabelText("Last day"), {
      target: { value: "2026-10-04" },
    });

    expect(
      screen.queryByText("It ends before it starts."),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save the year" })).toBeEnabled();
  });

  it("cannot be saved until something changes", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    expect(
      screen.getByRole("button", { name: "Save the year" }),
    ).toBeDisabled();
  });

  it("says the whole year is being replaced before it happens", async () => {
    // Saving replaces the year, so a removed holiday is deleted. That is said
    // in advance rather than reported afterwards.
    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    fireEvent.change(screen.getByDisplayValue("National Day"), {
      target: { value: "Golden Week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save the year" }));

    expect(
      screen.getByText("Replace all of 2026 for China?"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Anything you removed is deleted/),
    ).toBeInTheDocument();
    expect(api.replaceLeaveHolidays).not.toHaveBeenCalled();
  });

  it("saves nothing if the confirmation is dismissed", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    fireEvent.change(screen.getByDisplayValue("National Day"), {
      target: { value: "Golden Week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save the year" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(api.replaceLeaveHolidays).not.toHaveBeenCalled();
  });

  it("saves the year once confirmed", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    fireEvent.change(screen.getByDisplayValue("National Day"), {
      target: { value: "Golden Week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save the year" }));
    fireEvent.click(screen.getByRole("button", { name: "Replace 2026" }));

    await waitFor(() => expect(api.replaceLeaveHolidays).toHaveBeenCalled());
    expect(api.replaceLeaveHolidays.mock.calls[0][2]).toEqual([
      {
        name: "Golden Week",
        startDate: "2026-10-01",
        endDate: "2026-10-03",
        isExchangeable: true,
      },
    ]);
  });

  it("shows the server's refusal if it disagrees with the checks here", async () => {
    // The browser's checks are a convenience; the server's are the ones that
    // decide, and its words are shown when it refuses.
    api.replaceLeaveHolidays.mockRejectedValue(
      Object.assign(new Error("Request failed"), {
        response: {
          data: { message: "National Day ends before it starts." },
        },
      }),
    );

    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    fireEvent.change(screen.getByDisplayValue("National Day"), {
      target: { value: "Golden Week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save the year" }));
    fireEvent.click(screen.getByRole("button", { name: "Replace 2026" }));

    await waitFor(() =>
      expect(
        screen.getByText("National Day ends before it starts."),
      ).toBeInTheDocument(),
    );
  });

  it("carries exchangeable as one flag for the whole holiday", async () => {
    // Not a choice per day. Which days somebody trades is their decision at
    // request time, and the calendar does not record it.
    renderPage();
    await waitFor(() =>
      expect(screen.getByDisplayValue("National Day")).toBeInTheDocument(),
    );

    const boxes = screen.getAllByLabelText("Exchangeable");
    expect(boxes).toHaveLength(1);
  });

  it("switches region, where nothing can be exchanged", async () => {
    renderPage();
    await screen.findByLabelText("Exchangeable");

    fireEvent.change(screen.getByLabelText("Region"), {
      target: { value: "US" },
    });

    await waitFor(() =>
      expect(api.getLeaveHolidays).toHaveBeenLastCalledWith("US", 2026),
    );
    await screen.findByDisplayValue("National Day");
    expect(screen.queryByLabelText("Exchangeable")).toBeNull();
    expect(
      screen.getByText(/Dates in America\/Los_Angeles/),
    ).toBeInTheDocument();
  });

  it("asks before unsaved changes are lost to another region", async () => {
    renderPage();
    fireEvent.change(await screen.findByDisplayValue("National Day"), {
      target: { value: "Edited" },
    });

    fireEvent.change(screen.getByLabelText("Region"), {
      target: { value: "US" },
    });

    expect(screen.getByText("Discard unsaved changes?")).toBeInTheDocument();
    expect(api.getLeaveHolidays).not.toHaveBeenCalledWith("US", 2026);
    fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));
    await waitFor(() =>
      expect(api.getLeaveHolidays).toHaveBeenCalledWith("US", 2026),
    );
  });
});
