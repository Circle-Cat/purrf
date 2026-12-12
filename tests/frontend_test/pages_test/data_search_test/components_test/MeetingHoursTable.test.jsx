import { act, render, screen } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";

import { MeetingHoursTable } from "@/pages/DataSearch/components/MeetingHoursTable";
import {
  getGoogleCalendarHours,
  getGoogleCalendars,
} from "@/api/dataSearchApi";

vi.mock("@/api/dataSearchApi", () => ({
  getGoogleCalendarHours: vi.fn(),
  getGoogleCalendars: vi.fn(),
}));

vi.mock("@/components/common/Table", () => ({
  default: vi.fn((props) => (
    <div data-testid="mock-table">
      <div data-testid="table-columns">
        {JSON.stringify(props.columns.map((col) => col.header))}
      </div>
      <div data-testid="table-data">
        {JSON.stringify(
          props.data.map((row) => [row.ldap, row.calendarName, row.hours]),
        )}
      </div>
      <button data-testid="sort-hours" onClick={() => props.onSort("hours")}>
        sort
      </button>
    </div>
  )),
}));

const searchParams = {
  startDate: "2026-08-05",
  endDate: "2026-12-10",
  timeZone: "Asia/Shanghai",
  calendarIds: ["personal", "shared"],
  ldaps: ["alice", "bob"],
};

// The days picked, from 00:00 on Aug 5 in Shanghai to the end of Dec 10.
const PICKED_START = "2026-08-05T00:00:00+08:00";
// Older weeks counted whole from 00:00 UTC on Mon Aug 3.
const UTC_WEEK_START = "2026-08-03T00:00:00+00:00";

const hoursResponse = (start) => ({
  data: {
    start_date: start,
    end_date: "2026-12-10T23:59:59.999999+08:00",
    result: {
      alice: { personal: 42.5, shared: 12 },
      bob: { personal: 30.25, shared: 0 },
    },
  },
});

/** A promise with its resolve handle, to answer requests out of order. */
const deferred = () => {
  let resolve;
  const promise = new Promise((r) => {
    resolve = r;
  });
  return { promise, resolve };
};

describe("MeetingHoursTable", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getGoogleCalendars.mockResolvedValue({
      data: [
        { id: "personal", name: "Personal Calendars" },
        { id: "shared", name: "Volunteer" },
      ],
    });
  });

  it("lists hours per person and calendar, by calendar name", async () => {
    getGoogleCalendarHours.mockResolvedValue(hoursResponse(PICKED_START));

    render(<MeetingHoursTable searchParams={searchParams} />);

    expect(await screen.findByTestId("table-data")).toHaveTextContent(
      JSON.stringify([
        ["alice", "Personal Calendars", 42.5],
        ["alice", "Volunteer", 12],
        ["bob", "Personal Calendars", 30.25],
        ["bob", "Volunteer", 0],
      ]),
    );
    expect(screen.getByTestId("table-columns")).toHaveTextContent(
      JSON.stringify(["LDAP", "CALENDAR", "HOURS"]),
    );
    expect(getGoogleCalendarHours).toHaveBeenCalledWith(searchParams);
  });

  it("says which days the hours cover when older weeks move the start", async () => {
    getGoogleCalendarHours.mockResolvedValue(hoursResponse(UTC_WEEK_START));

    render(<MeetingHoursTable searchParams={searchParams} />);

    expect(await screen.findByTestId("meeting-hours-note")).toHaveTextContent(
      "Meeting hours cover Aug 3, 2026 08:00 – Dec 11, 2026 00:00 (Asia/Shanghai), where some weeks can only be counted whole.",
    );
  });

  it("says nothing about weeks when the hours cover the range picked", async () => {
    getGoogleCalendarHours.mockResolvedValue(hoursResponse(PICKED_START));

    render(<MeetingHoursTable searchParams={searchParams} />);

    await screen.findByTestId("mock-table");
    expect(screen.queryByTestId("meeting-hours-note")).not.toBeInTheDocument();
  });

  it("labels rows by calendar ID when the names cannot be read", async () => {
    getGoogleCalendarHours.mockResolvedValue(hoursResponse(PICKED_START));
    getGoogleCalendars.mockRejectedValue(new Error("down"));

    render(<MeetingHoursTable searchParams={searchParams} />);

    expect(await screen.findByTestId("table-data")).toHaveTextContent(
      '["alice","shared",12]',
    );
  });

  it("says the hours failed to load", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    getGoogleCalendarHours.mockRejectedValue(new Error("boom"));

    render(<MeetingHoursTable searchParams={searchParams} />);

    expect(
      await screen.findByText("Failed to fetch meeting hours."),
    ).toBeInTheDocument();
    console.error.mockRestore();
  });

  it("sorts by hours", async () => {
    getGoogleCalendarHours.mockResolvedValue(hoursResponse(PICKED_START));
    render(<MeetingHoursTable searchParams={searchParams} />);
    await screen.findByTestId("mock-table");

    act(() => {
      screen.getByTestId("sort-hours").click();
    });

    expect(screen.getByTestId("table-data")).toHaveTextContent(
      JSON.stringify([
        ["bob", "Volunteer", 0],
        ["alice", "Volunteer", 12],
        ["bob", "Personal Calendars", 30.25],
        ["alice", "Personal Calendars", 42.5],
      ]),
    );
  });

  it("keeps the newer search's answer when an older one arrives last", async () => {
    const older = deferred();
    const newer = deferred();
    getGoogleCalendarHours
      .mockReturnValueOnce(older.promise)
      .mockReturnValueOnce(newer.promise);

    const { rerender } = render(
      <MeetingHoursTable searchParams={searchParams} />,
    );
    rerender(
      <MeetingHoursTable
        searchParams={{ ...searchParams, ldaps: ["alice"] }}
      />,
    );
    await act(async () => {
      newer.resolve({
        data: {
          start_date: PICKED_START,
          end_date: "2026-12-10T23:59:59+08:00",
          result: { alice: { personal: 1 } },
        },
      });
    });
    await act(async () => {
      older.resolve(hoursResponse(UTC_WEEK_START));
    });

    expect(screen.getByTestId("table-data")).toHaveTextContent(
      '[["alice","Personal Calendars",1]]',
    );
    expect(screen.queryByTestId("meeting-hours-note")).not.toBeInTheDocument();
  });
});
