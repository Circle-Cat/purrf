import { afterEach, describe, it, expect, vi } from "vitest";

import {
  activityWindowStart,
  calendarReportNote,
  chatReportNote,
  meetingHoursNote,
  codeReportNote,
  coveredRange,
  activityCountsNote,
  tasksReportNote,
} from "@/utils/codeWeeks";

// Tue 1 to Thu 3 Dec 2026 picked.
const PICKED = { startDate: "2026-12-01", endDate: "2026-12-03" };
// Those days read as the UTC week of Mon 30 Nov.
const UTC_WEEK = {
  from: "2026-11-30T00:00:00+00:00",
  until: "2026-12-06T23:59:59.999999+00:00",
};

describe("coveredRange", () => {
  it("is null when the moments are the days picked in the zone", () => {
    expect(
      coveredRange({
        ...PICKED,
        from: "2026-12-01T00:00:00+08:00",
        until: "2026-12-03T23:59:59.999999+08:00",
        tz: "Asia/Shanghai",
      }),
    ).toBeNull();
  });

  it("gives whole UTC weeks to the hour in the zone", () => {
    expect(coveredRange({ ...PICKED, ...UTC_WEEK, tz: "Asia/Shanghai" })).toBe(
      "Nov 30, 2026 08:00 – Dec 7, 2026 08:00 (Asia/Shanghai)",
    );
    expect(coveredRange({ ...PICKED, ...UTC_WEEK, tz: "UTC" })).toBe(
      "Nov 30, 2026 00:00 – Dec 7, 2026 00:00 (UTC)",
    );
  });

  it("ends at the zone's midnight when only the start is a UTC week", () => {
    // Older weeks counted whole from 00:00 UTC, the days in the window to
    // the end of the last day picked in Shanghai.
    expect(
      coveredRange({
        startDate: "2026-09-02",
        endDate: "2026-12-06",
        from: "2026-08-31T00:00:00+00:00",
        until: "2026-12-06T23:59:59.999999+08:00",
        tz: "Asia/Shanghai",
      }),
    ).toBe("Aug 31, 2026 08:00 – Dec 7, 2026 00:00 (Asia/Shanghai)");
  });

  it("reads an end given to the second", () => {
    expect(
      coveredRange({
        ...PICKED,
        from: "2026-12-01T00:00:00+08:00",
        until: "2026-12-03T23:59:59+08:00",
        tz: "Asia/Shanghai",
      }),
    ).toBeNull();
    expect(
      coveredRange({
        ...PICKED,
        from: "2026-11-30T00:00:00+00:00",
        until: "2026-12-06T23:59:59+00:00",
        tz: "Asia/Shanghai",
      }),
    ).toBe("Nov 30, 2026 08:00 – Dec 7, 2026 08:00 (Asia/Shanghai)");
  });

  it("moves the days too when the zone is behind UTC", () => {
    expect(
      coveredRange({ ...PICKED, ...UTC_WEEK, tz: "America/Los_Angeles" }),
    ).toBe("Nov 29, 2026 16:00 – Dec 6, 2026 16:00 (America/Los_Angeles)");
    expect(
      coveredRange({
        ...PICKED,
        from: "2026-12-01T00:00:00-08:00",
        until: "2026-12-03T23:59:59.999999-08:00",
        tz: "America/Los_Angeles",
      }),
    ).toBeNull();
  });

  it("is not the days picked when the moments are another zone's", () => {
    // Shanghai's days, shown in Los Angeles.
    expect(
      coveredRange({
        ...PICKED,
        from: "2026-12-01T00:00:00+08:00",
        until: "2026-12-03T23:59:59.999999+08:00",
        tz: "America/Los_Angeles",
      }),
    ).toBe("Nov 30, 2026 08:00 – Dec 3, 2026 08:00 (America/Los_Angeles)");
  });

  describe("at the window's start", () => {
    afterEach(() => {
      vi.useRealTimers();
    });

    it("is null when only the window's start moved the first moment up", () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      // The window then starts on Mon 21 Sep, 08:00 in Shanghai.
      vi.setSystemTime(new Date("2026-12-07T12:00:00Z"));

      expect(
        coveredRange({
          startDate: "2026-09-21",
          endDate: "2026-10-02",
          from: "2026-09-21T00:00:00+00:00",
          until: "2026-10-02T23:59:59.999999+08:00",
          tz: "Asia/Shanghai",
        }),
      ).toBeNull();
    });

    it("still shows an earlier Monday's whole week starting 08:00", () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-12-07T12:00:00Z"));

      // Mon 14 Sep picked in Shanghai, its UTC week read whole.
      expect(
        coveredRange({
          startDate: "2026-09-14",
          endDate: "2026-10-02",
          from: "2026-09-14T00:00:00+00:00",
          until: "2026-10-02T23:59:59.999999+08:00",
          tz: "Asia/Shanghai",
        }),
      ).toBe("Sep 14, 2026 08:00 – Oct 3, 2026 00:00 (Asia/Shanghai)");
    });
  });

  it("is null when any input is missing", () => {
    const full = { ...PICKED, ...UTC_WEEK, tz: "Asia/Shanghai" };
    for (const key of ["from", "until", "tz", "startDate", "endDate"]) {
      expect(coveredRange({ ...full, [key]: undefined })).toBeNull();
    }
    expect(coveredRange({ ...full, from: null, until: null })).toBeNull();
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
