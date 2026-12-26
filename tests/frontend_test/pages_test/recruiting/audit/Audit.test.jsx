import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Audit from "@/pages/Recruiting/audit/Audit";
import * as api from "@/api/recruitingApi";

vi.mock("@/api/recruitingApi");

const viewer = vi.hoisted(() => ({ zone: "Asia/Shanghai" }));
vi.mock("@/hooks/useViewerTimezone", () => ({
  useViewerTimezone: () => viewer.zone,
}));

const OVERVIEW = {
  openPositionsCount: 2,
  earliestApplicationDate: "2025-03-05",
  publiclyVisibleJobStatuses: [
    "published",
    "published_pending_revision",
    "pending_close",
  ],
  jobs: [
    {
      id: 1,
      title: "Backend Engineer",
      status: "published",
      kind: "employment",
    },
    {
      id: 2,
      title: "Frontend Engineer",
      status: "published",
      kind: "employment",
    },
    { id: 3, title: "Old Posting", status: "closed", kind: "employment" },
    { id: 4, title: "Mentor", status: "published", kind: "activity" },
  ],
  stageBreakdown: [
    {
      jobId: 1,
      jobTitle: "Backend Engineer",
      stage: "recruiter_screening",
      count: 3,
    },
    { jobId: 1, jobTitle: "Backend Engineer", stage: "hired", count: 1 },
    { jobId: 2, jobTitle: "Frontend Engineer", stage: "tech", count: 2 },
    { jobId: 4, jobTitle: "Mentor", stage: "hired", count: 5 },
  ],
};

describe("Audit", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    viewer.zone = "Asia/Shanghai";
    api.getAuditOverview.mockResolvedValue({ data: OVERVIEW });
  });

  it("says the audit could not be loaded instead of loading forever, and retries", async () => {
    const user = userEvent.setup();
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    api.getAuditOverview.mockRejectedValueOnce(new Error("boom"));
    render(<Audit />);

    expect(
      await screen.findByText("Couldn't load the recruiting audit."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText(/Open positions: 2/)).toBeInTheDocument();
    expect(api.getAuditOverview.mock.calls[1][0].jobIds).toEqual([]);
    consoleSpy.mockRestore();
  });

  it("does not show the earlier selection's figures when a re-fetch fails, and retries it", async () => {
    const user = userEvent.setup();
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    render(<Audit />);
    await screen.findAllByRole("table");

    api.getAuditOverview.mockRejectedValueOnce(new Error("boom"));
    await user.click(screen.getByRole("checkbox", { name: "Old Posting" }));

    expect(
      await screen.findByText(
        "Couldn't load the figures for this range and these jobs.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryAllByRole("table")).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findAllByRole("table")).toHaveLength(2);
    expect(api.getAuditOverview.mock.calls.at(-1)[0].jobIds.sort()).toEqual([
      1, 2, 3, 4,
    ]);
    consoleSpy.mockRestore();
  });

  it("shows the open-positions KPI independent of filters", async () => {
    render(<Audit />);
    await waitFor(() =>
      expect(screen.getByText(/Open positions: 2/)).toBeInTheDocument(),
    );
  });

  it("fetches this month so far in the profile time zone on load, and shows it", async () => {
    // Today in Shanghai, worked out apart from the page's own helper.
    const today = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Shanghai",
    }).format(new Date());
    const monthStart = `${today.slice(0, 8)}01`;
    render(<Audit />);
    await waitFor(() => expect(api.getAuditOverview).toHaveBeenCalled());
    const call = api.getAuditOverview.mock.calls[0][0];
    expect(call.startDate).toBe(monthStart);
    expect(call.endDate).toBe(today);
    expect(call.timeZone).toBe("Asia/Shanghai");
    expect(await screen.findByTestId("start-date-input")).toHaveValue(
      monthStart,
    );
    expect(screen.getByTestId("end-date-input")).toHaveValue(today);
    expect(screen.getByRole("button", { name: "All time" })).toBeEnabled();
    // The first call is an unfiltered discovery fetch (job statuses are
    // only known once its response arrives); the published-only default
    // selection is derived client-side from that response and is verified
    // via checkbox state in the "lists every job..." test below.
    expect(call.jobIds).toEqual([]);
  });

  it("lists every job in the selector regardless of status, checked state matching defaults", async () => {
    render(<Audit />);
    // The selector does not exist until the response lands and the component
    // re-renders out of its loading state. Waiting on the call alone races
    // that: the call is made synchronously inside the mount effect, so the
    // condition is already true on the first check, before the mocked
    // promise has resolved. findByRole polls until the selector is there.
    expect(
      await screen.findByRole("checkbox", { name: "Backend Engineer" }),
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Frontend Engineer" }),
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Old Posting" }),
    ).not.toBeChecked();
  });

  it("checks publicly visible jobs by default, including pending revision/close but not closed/pending reopen", async () => {
    api.getAuditOverview.mockResolvedValueOnce({
      data: {
        ...OVERVIEW,
        jobs: [
          {
            id: 1,
            title: "Published",
            status: "published",
            kind: "employment",
          },
          {
            id: 2,
            title: "Revision pending",
            status: "published_pending_revision",
            kind: "employment",
          },
          {
            id: 3,
            title: "Close pending",
            status: "pending_close",
            kind: "employment",
          },
          { id: 4, title: "Closed", status: "closed", kind: "employment" },
          {
            id: 5,
            title: "Reopen pending",
            status: "pending_reopen",
            kind: "employment",
          },
        ],
        stageBreakdown: [],
      },
    });

    render(<Audit />);

    expect(
      await screen.findByRole("checkbox", { name: "Published" }),
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Revision pending" }),
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Close pending" }),
    ).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Closed" })).not.toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Reopen pending" }),
    ).not.toBeChecked();
  });

  it("re-fetches with the updated job selection when a checkbox is toggled", async () => {
    const user = userEvent.setup();
    render(<Audit />);
    // Same race: the checkbox to click only exists once the first response
    // has landed, which the call count does not tell us.
    await user.click(
      await screen.findByRole("checkbox", { name: "Old Posting" }),
    );

    await waitFor(() => expect(api.getAuditOverview).toHaveBeenCalledTimes(2));
    const lastCall =
      api.getAuditOverview.mock.calls[
        api.getAuditOverview.mock.calls.length - 1
      ][0];
    expect(lastCall.jobIds.sort()).toEqual([1, 2, 3, 4]);
  });

  it("waits for the profile time zone before fetching", () => {
    viewer.zone = null;
    render(<Audit />);
    expect(api.getAuditOverview).not.toHaveBeenCalled();
  });

  it("says what the counts mean and which zone the dates are in", async () => {
    render(<Audit />);
    expect(
      await screen.findByText(
        /counted by the stage each one is in now\. Dates are in Asia\/Shanghai\./,
      ),
    ).toBeInTheDocument();
  });

  it("fetches the chosen range, then all time from the All time button", async () => {
    const user = userEvent.setup();
    render(<Audit />);
    const allTime = await screen.findByRole("button", { name: "All time" });

    fireEvent.change(screen.getByTestId("start-date-input"), {
      target: { value: "2026-11-02" },
    });
    await waitFor(() => expect(api.getAuditOverview).toHaveBeenCalledTimes(2));
    expect(api.getAuditOverview.mock.calls[1][0]).toMatchObject({
      startDate: "2026-11-02",
      timeZone: "Asia/Shanghai",
    });

    await user.click(allTime);
    await waitFor(() => expect(api.getAuditOverview).toHaveBeenCalledTimes(3));
    expect(api.getAuditOverview.mock.calls[2][0]).toMatchObject({
      startDate: undefined,
      endDate: undefined,
    });
    // The first application's day through today, for show only.
    const today = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Shanghai",
    }).format(new Date());
    expect(screen.getByTestId("start-date-input")).toHaveValue("2025-03-05");
    expect(screen.getByTestId("end-date-input")).toHaveValue(today);
    expect(allTime).toBeDisabled();
  });

  it("keeps asking for all time without dates when the job selection changes", async () => {
    const user = userEvent.setup();
    render(<Audit />);
    await user.click(await screen.findByRole("button", { name: "All time" }));
    await user.click(screen.getByRole("checkbox", { name: "Old Posting" }));

    await waitFor(() => expect(api.getAuditOverview).toHaveBeenCalledTimes(3));
    const call = api.getAuditOverview.mock.calls[2][0];
    expect(call.jobIds.sort()).toEqual([1, 2, 3, 4]);
    expect(call.startDate).toBeUndefined();
    expect(call.endDate).toBeUndefined();
    expect(screen.getByTestId("start-date-input")).toHaveValue("2025-03-05");
  });

  it("retries a failed all time read without dates", async () => {
    const user = userEvent.setup();
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    render(<Audit />);
    const allTime = await screen.findByRole("button", { name: "All time" });
    api.getAuditOverview.mockRejectedValueOnce(new Error("boom"));
    await user.click(allTime);
    await user.click(await screen.findByRole("button", { name: "Retry" }));

    await waitFor(() => expect(api.getAuditOverview).toHaveBeenCalledTimes(3));
    const call = api.getAuditOverview.mock.calls[2][0];
    expect(call.startDate).toBeUndefined();
    expect(call.endDate).toBeUndefined();
    consoleSpy.mockRestore();
  });

  it("leaves all time for the dates shown once one of them is changed", async () => {
    const user = userEvent.setup();
    render(<Audit />);
    const allTime = await screen.findByRole("button", { name: "All time" });
    await user.click(allTime);
    fireEvent.change(screen.getByTestId("end-date-input"), {
      target: { value: "2026-01-31" },
    });

    await waitFor(() => expect(api.getAuditOverview).toHaveBeenCalledTimes(3));
    expect(api.getAuditOverview.mock.calls[2][0]).toMatchObject({
      startDate: "2025-03-05",
      endDate: "2026-01-31",
    });
    expect(allTime).toBeEnabled();
  });

  it("leaves both dates empty on all time when there are no applications", async () => {
    const user = userEvent.setup();
    api.getAuditOverview.mockResolvedValue({
      data: { ...OVERVIEW, earliestApplicationDate: null, stageBreakdown: [] },
    });
    render(<Audit />);
    await user.click(await screen.findByRole("button", { name: "All time" }));

    expect(screen.getByTestId("start-date-input")).toHaveValue("");
    expect(screen.getByTestId("end-date-input")).toHaveValue("");
  });

  it("stays on all time when the day changes while the page is open", async () => {
    vi.useFakeTimers({
      toFake: ["Date"],
      now: new Date("2026-05-31T15:00:00Z"),
    });
    try {
      const user = userEvent.setup();
      render(<Audit />);
      await user.click(await screen.findByRole("button", { name: "All time" }));
      // 01:00 on 06-01 in Shanghai.
      vi.setSystemTime(new Date("2026-05-31T17:00:00Z"));
      await user.click(screen.getByRole("checkbox", { name: "Old Posting" }));

      await waitFor(() =>
        expect(screen.getByTestId("end-date-input")).toHaveValue("2026-06-01"),
      );
      expect(screen.getByTestId("start-date-input")).toHaveValue("2025-03-05");
      expect(api.getAuditOverview).toHaveBeenCalledTimes(3);
      expect(
        screen.getByRole("checkbox", { name: "Old Posting" }),
      ).toBeChecked();
    } finally {
      vi.useRealTimers();
    }
  });

  it("lays out each kind's table as a row per job and a column per stage, with a total", async () => {
    render(<Audit />);
    const [employmentTable, activityTable] =
      await screen.findAllByRole("table");
    const texts = (els) => els.map((el) => el.textContent);

    expect(texts(within(employmentTable).getAllByRole("columnheader"))).toEqual(
      [
        "Job",
        "Recruiter screening",
        "Behavioral",
        "Tech",
        "Board review",
        "Offer",
        "Hired",
        "Rejected",
        "Offer declined",
        "Blacklisted",
        "Total",
      ],
    );
    const [, backend, frontend] = within(employmentTable).getAllByRole("row");
    expect(texts(within(backend).getAllByRole("cell"))).toEqual([
      "Backend Engineer",
      "3",
      "0",
      "0",
      "0",
      "0",
      "1",
      "0",
      "0",
      "0",
      "4",
    ]);
    expect(texts(within(frontend).getAllByRole("cell"))).toEqual([
      "Frontend Engineer",
      "0",
      "0",
      "2",
      "0",
      "0",
      "0",
      "0",
      "0",
      "0",
      "2",
    ]);

    // Activity postings have no offer step and call `hired` Admitted.
    expect(texts(within(activityTable).getAllByRole("columnheader"))).toEqual([
      "Job",
      "Recruiter screening",
      "Behavioral",
      "Tech",
      "Board review",
      "Admitted",
      "Rejected",
      "Blacklisted",
      "Total",
    ]);
    const [, mentor] = within(activityTable).getAllByRole("row");
    expect(texts(within(mentor).getAllByRole("cell"))).toEqual([
      "Mentor",
      "0",
      "0",
      "0",
      "0",
      "5",
      "0",
      "0",
      "5",
    ]);
  });

  it("drops a posting kind with no selected rows instead of drawing it empty", async () => {
    const user = userEvent.setup();
    render(<Audit />);
    await screen.findByRole("img", {
      name: /stage breakdown chart — activity/i,
    });

    await user.click(screen.getByRole("checkbox", { name: "Mentor" }));

    await waitFor(() =>
      expect(
        screen.queryByRole("img", {
          name: /stage breakdown chart — activity/i,
        }),
      ).not.toBeInTheDocument(),
    );
    expect(screen.getAllByRole("table")).toHaveLength(1);
  });

  it("says there are no applications when no selected job has any", async () => {
    api.getAuditOverview.mockResolvedValue({
      data: { ...OVERVIEW, stageBreakdown: [] },
    });
    render(<Audit />);

    expect(
      await screen.findByText(
        "No applications from the selected jobs in this range.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryAllByRole("table")).toHaveLength(0);
  });

  it("renders one stage breakdown chart per posting kind", async () => {
    render(<Audit />);
    // Waiting only for the API call to have fired races the mocked
    // response's resolution -- the charts themselves don't exist until the
    // response lands and the component re-renders out of its loading state
    // (same class of race as the table assertion above). findByRole polls
    // until each chart actually appears.
    //
    // Recharts renders SVG <rect> elements per bar segment inside the
    // chart's data-slot="chart" container — assert the containers render
    // rather than asserting on SVG internals, which is brittle.
    expect(
      await screen.findByRole("img", {
        name: /stage breakdown chart — employment/i,
      }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("img", {
        name: /stage breakdown chart — activity/i,
      }),
    ).toBeInTheDocument();
  });
});
