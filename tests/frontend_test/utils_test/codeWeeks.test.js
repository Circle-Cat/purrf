import { describe, it, expect } from "vitest";

import {
  activityWindowStart,
  calendarReportNote,
  chatReportNote,
  meetingHoursNote,
  codeReportNote,
  codeWeeksRange,
  activityCountsNote,
  tasksReportNote,
} from "@/utils/codeWeeks";

// Tue 1 to Thu 3 Dec 2026, read as the UTC week of Mon 30 Nov.
const RAGGED = {
  startDate: "2026-12-01",
  endDate: "2026-12-03",
  weekStart: "2026-11-30",
  weekEnd: "2026-12-06",
};

describe("codeWeeksRange", () => {
  it("gives the UTC weeks to the hour in the viewer's zone", () => {
    expect(codeWeeksRange({ ...RAGGED, tz: "Asia/Shanghai" })).toBe(
      "Nov 30, 2026 08:00 – Dec 7, 2026 08:00 (Asia/Shanghai)",
    );
    expect(codeWeeksRange({ ...RAGGED, tz: "UTC" })).toBe(
      "Nov 30, 2026 00:00 – Dec 7, 2026 00:00 (UTC)",
    );
  });

  it("moves the days too when the zone is behind UTC", () => {
    expect(codeWeeksRange({ ...RAGGED, tz: "America/Los_Angeles" })).toBe(
      "Nov 29, 2026 16:00 – Dec 6, 2026 16:00 (America/Los_Angeles)",
    );
  });

  it("names the weeks when only the end differs", () => {
    expect(
      codeWeeksRange({
        startDate: "2026-11-30",
        endDate: "2026-12-10",
        weekStart: "2026-11-30",
        weekEnd: "2026-12-13",
        tz: "Asia/Shanghai",
      }),
    ).toBe("Nov 30, 2026 08:00 – Dec 14, 2026 08:00 (Asia/Shanghai)");
  });

  it("names the days when only the start moves back to a Monday", () => {
    expect(
      codeWeeksRange({
        startDate: "2026-09-02",
        endDate: "2026-12-10",
        weekStart: "2026-08-31",
        weekEnd: "2026-12-10",
        tz: "UTC",
      }),
    ).toBe("Aug 31, 2026 00:00 – Dec 11, 2026 00:00 (UTC)");
  });

  it("is null when the range is already whole weeks", () => {
    expect(
      codeWeeksRange({
        startDate: "2026-11-30",
        endDate: "2026-12-13",
        weekStart: "2026-11-30",
        weekEnd: "2026-12-13",
        tz: "Asia/Shanghai",
      }),
    ).toBeNull();
  });

  it("is null when the weeks are not known", () => {
    expect(
      codeWeeksRange({
        ...RAGGED,
        weekStart: undefined,
        weekEnd: undefined,
        tz: "Asia/Shanghai",
      }),
    ).toBeNull();
  });
});

describe("notes", () => {
  it("words the dashboard footnote and the Code report line", () => {
    const range = "Nov 30, 2026 08:00 – Dec 7, 2026 08:00 (Asia/Shanghai)";
    expect(activityCountsNote(range)).toBe(
      `* Counts cover ${range}, where some weeks can only be counted whole.`,
    );
    expect(codeReportNote(range)).toBe(
      `Code counts cover ${range}, where some weeks can only be counted whole.`,
    );
    expect(tasksReportNote(range)).toBe(
      `Done counts and story points cover ${range}, where some weeks can only be counted whole and their issues are not listed.`,
    );
  });
});

describe("activityWindowStart", () => {
  it("is the UTC Monday 11 weeks before this week's", () => {
    // Thu 10 Dec 2026: this week from Mon 7 Dec.
    expect(activityWindowStart(new Date("2026-12-10T12:00:00Z"))).toBe(
      "2026-09-21",
    );
  });

  it("counts a Monday as the start of its own week", () => {
    expect(activityWindowStart(new Date("2026-12-07T00:00:00Z"))).toBe(
      "2026-09-21",
    );
  });

  it("goes by the UTC day, not the local one", () => {
    // Still Sunday 6 Dec in UTC, though Monday in Shanghai.
    expect(activityWindowStart(new Date("2026-12-06T23:00:00Z"))).toBe(
      "2026-09-14",
    );
  });
});

describe("data search notes", () => {
  it("words the Chat and Calendar report lines", () => {
    const range = "Nov 30, 2026 08:00 – Dec 7, 2026 08:00 (Asia/Shanghai)";
    expect(meetingHoursNote(range)).toBe(
      `Meeting hours cover ${range}, where some weeks can only be counted whole.`,
    );
    expect(chatReportNote(range)).toBe(
      `Chat counts cover ${range}, where some weeks can only be counted whole.`,
    );
    expect(calendarReportNote("2026-09-21", "Asia/Shanghai")).toBe(
      "Events are kept for the last 12 weeks, so only those from Sep 21, 2026 08:00 (Asia/Shanghai) on are listed.",
    );
  });
});
