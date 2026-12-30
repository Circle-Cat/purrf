import { describe, test, expect } from "vitest";

import {
  calendarZoneLabel,
  daysToHours,
  formatAmount,
  formatBusinessDate,
  formatBusinessRange,
  formatDaysNotCounted,
  formatTimeSpan,
  formatWorkdays,
  workweekLabel,
} from "@/pages/Leave/utils/leaveDates";

describe("formatBusinessDate", () => {
  test("renders the day the server sent, not the viewer's day", () => {
    // A business date is a Beijing calendar day and carries no time. Passing it
    // through the browser's clock is what turns 1 October into 30 September for
    // anybody west of UTC, so nothing here may construct a Date.
    expect(formatBusinessDate("2026-10-01")).toBe("Oct 1, 2026");
  });

  test("holds at both ends of a month", () => {
    expect(formatBusinessDate("2026-01-01")).toBe("Jan 1, 2026");
    expect(formatBusinessDate("2026-12-31")).toBe("Dec 31, 2026");
  });

  test("renders nothing for nothing", () => {
    expect(formatBusinessDate(null)).toBe("");
    expect(formatBusinessDate("")).toBe("");
  });
});

describe("formatBusinessRange", () => {
  test("a single day is shown once, not as a range of itself", () => {
    expect(formatBusinessRange("2026-08-13", "2026-08-13")).toBe(
      "Aug 13, 2026",
    );
  });

  test("a range within one year names the year once", () => {
    expect(formatBusinessRange("2026-08-13", "2026-08-15")).toBe(
      "Aug 13 – Aug 15, 2026",
    );
  });

  test("a range across new year names both years", () => {
    expect(formatBusinessRange("2026-12-30", "2027-01-02")).toBe(
      "Dec 30, 2026 – Jan 2, 2027",
    );
  });
});

describe("formatTimeSpan", () => {
  test("renders the wall clock the request carries", () => {
    expect(formatTimeSpan("09:00:00", "13:30:00")).toBe("09:00 – 13:30");
  });

  test("renders nothing when a request covers whole days", () => {
    expect(formatTimeSpan(null, null)).toBe("");
  });
});

describe("calendarZoneLabel", () => {
  test("names the zone the region's dates belong to", () => {
    expect(calendarZoneLabel("CN")).toBe("Dates in Asia/Shanghai");
    expect(calendarZoneLabel("US")).toBe("Dates in America/Los_Angeles");
  });
});

describe("daysToHours", () => {
  test("reads signed whole days", () => {
    expect(daysToHours(" -1 ")).toBe("-8.00");
    expect(daysToHours("+2")).toBe("16.00");
  });

  test("gives nothing for part days, zero or words", () => {
    for (const typed of ["", "0.5", "-8.00", "0", "-0", "two"]) {
      expect(daysToHours(typed)).toBe("");
    }
  });
});

describe("workweekLabel", () => {
  test("gives each region its own weekend", () => {
    expect(workweekLabel("CN")).toContain("Sunday and Monday are days off");
    expect(workweekLabel("US")).toContain("Saturday and Sunday are days off");
  });
});

describe("formatAmount", () => {
  test("counts days in the United States and hours in China", () => {
    expect(formatAmount("16.00", "US")).toBe("2 days");
    expect(formatAmount("-8.00", "US")).toBe("-1 day");
    expect(formatAmount("0.00", "US")).toBe("0 days");
    expect(formatAmount("16.00", "CN")).toBe("16.00 h");
    expect(formatAmount("16.00", undefined)).toBe("16.00 h");
  });
});

describe("formatWorkdays", () => {
  test("says one day in the singular", () => {
    expect(formatWorkdays(1)).toBe("1 working day");
    expect(formatWorkdays(4)).toBe("4 working days");
  });

  test("says nothing when the server sent no count", () => {
    expect(formatWorkdays(null)).toBe("");
    expect(formatWorkdays(undefined)).toBe("");
  });
});

describe("formatDaysNotCounted", () => {
  test("names each holiday and calls the rest weekend", () => {
    expect(
      formatDaysNotCounted([
        { date: "2026-06-19", holidayName: "Dragon Boat Festival" },
        { date: "2026-06-21", holidayName: null },
      ]),
    ).toBe("Jun 19 (Dragon Boat Festival), Jun 21 (weekend)");
  });

  test("reads the date without a Date, so it never shifts a day", () => {
    expect(
      formatDaysNotCounted([
        { date: "2026-10-01", holidayName: "National Day" },
      ]),
    ).toBe("Oct 1 (National Day)");
  });

  test("says nothing when nothing was skipped", () => {
    expect(formatDaysNotCounted([])).toBe("");
    expect(formatDaysNotCounted(null)).toBe("");
  });
});
