import { describe, it, expect } from "vitest";
import { parseDates } from "@/lib/resume-parser/lib/dates";

describe("parseDates", () => {
  it("parses a month-year range", () => {
    expect(parseDates("Jan 2018 - Mar 2020")).toMatchObject({
      startDate: "2018-01",
      endDate: "2020-03",
      isCurrentJob: false,
    });
  });
  it("treats Present/Current (any case) as the current job", () => {
    expect(parseDates("2019 – PRESENT")).toMatchObject({
      startDate: "2019-01",
      endDate: null,
      isCurrentJob: true,
    });
    expect(parseDates("2021 to current")).toMatchObject({ isCurrentJob: true });
  });
  it("does not read Present or Now inside a longer word", () => {
    expect(
      parseDates("Sales Representative May 2022 – Aug 2024"),
    ).toMatchObject({
      startDate: "2022-05",
      endDate: "2024-08",
      isCurrentJob: false,
    });
    expect(parseDates("Summer 2023 Presented findings")).toMatchObject({
      startDate: "2023-06",
      isCurrentJob: false,
    });
    expect(parseDates("Jun 2023 Built a knowledge base")).toMatchObject({
      startDate: "2023-06",
      isCurrentJob: false,
    });
  });
  it("reads Present glued to the date before it", () => {
    expect(parseDates("Jan 2024Present")).toMatchObject({
      startDate: "2024-01",
      endDate: null,
      isCurrentJob: true,
    });
  });
  it("treats Currently as the current job", () => {
    expect(parseDates("2021 - Currently")).toMatchObject({
      startDate: "2021-01",
      isCurrentJob: true,
    });
  });
  it("treats a single date as start only", () => {
    expect(parseDates("2022")).toMatchObject({
      startDate: "2022-01",
      endDate: null,
      isCurrentJob: false,
    });
  });
  it("swaps a reversed range and flags low confidence", () => {
    const r = parseDates("2022 - 2018");
    expect(r.startDate).toBe("2018-01");
    expect(r.endDate).toBe("2022-01");
    expect(r.lowConfidence).toBe(true);
  });
  it("returns empty (no throw) when no date is present", () => {
    expect(parseDates("no dates here")).toEqual({
      startDate: null,
      endDate: null,
      isCurrentJob: false,
      lowConfidence: false,
    });
  });
});
