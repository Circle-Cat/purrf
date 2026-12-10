import { describe, it, expect } from "vitest";

import {
  codeReportNote,
  codeWeeksRange,
  mergedCountsNote,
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
    expect(mergedCountsNote(range)).toBe(
      `* Merged PRs and Merged LOC cover ${range}, where some weeks can only be counted whole.`,
    );
    expect(codeReportNote(range)).toBe(
      `Code counts cover ${range}, where some weeks can only be counted whole.`,
    );
    expect(tasksReportNote(range)).toBe(
      `Done counts and story points cover ${range}, where some weeks can only be counted whole and their issues are not listed.`,
    );
  });
});
