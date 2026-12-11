import { useEffect, useState } from "react";
import {
  getGoogleCalendarHours,
  getGoogleCalendars,
} from "@/api/dataSearchApi";
import Table from "@/components/common/Table";
import { codeWeeksRange, meetingHoursNote } from "@/utils/codeWeeks";
import { useViewerTimezone } from "@/hooks/useViewerTimezone";

const columns = [
  { header: "LDAP", accessor: "ldap", sortable: true },
  { header: "CALENDAR", accessor: "calendarName", sortable: true },
  { header: "HOURS", accessor: "hours", sortable: true },
];

/**
 * Meeting hours per person and calendar over the range picked, at the top of
 * the Calendar report.
 *
 * Unlike the meetings listed below it, the hours reach before the last 12
 * weeks: those weeks are counted whole, and when that moves the start back
 * to a Monday a line above the table says which days the hours cover.
 *
 * @param {Object} props
 * @param {Object} props.searchParams - startDate, endDate ("yyyy-MM-dd"),
 *   calendarIds and ldaps.
 * @returns {JSX.Element}
 */
export const MeetingHoursTable = ({ searchParams }) => {
  const [rows, setRows] = useState([]);
  const [covered, setCovered] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [sortConfig, setSortConfig] = useState({ key: null, direction: "asc" });
  const viewerTimezone = useViewerTimezone();

  useEffect(() => {
    // False once a newer search replaces this one, whose answer then arrives
    // too late to show.
    let alive = true;
    const fetchHours = async () => {
      setLoading(true);
      setError(null);
      try {
        const [{ data: hours }, { data: calendars }] = await Promise.all([
          getGoogleCalendarHours({
            startDate: searchParams.startDate,
            endDate: searchParams.endDate,
            calendarIds: searchParams.calendarIds,
            ldaps: searchParams.ldaps,
          }),
          // Names only label the rows; without them the IDs do.
          getGoogleCalendars().catch(() => ({ data: [] })),
        ]);
        if (!alive) return;
        const names = Object.fromEntries(
          (calendars || []).map((c) => [c.id, c.name]),
        );
        setRows(
          Object.entries(hours?.result || {}).flatMap(([ldap, byCalendar]) =>
            Object.entries(byCalendar).map(([calendarId, value]) => ({
              ldap,
              calendarName: names[calendarId] || calendarId,
              hours: value,
            })),
          ),
        );
        setCovered({
          start: hours?.start_date?.slice(0, 10),
          end: hours?.end_date?.slice(0, 10),
        });
      } catch (err) {
        if (!alive) return;
        setError("Failed to fetch meeting hours.");
        console.error(err);
      } finally {
        if (alive) setLoading(false);
      }
    };
    fetchHours();
    return () => {
      alive = false;
    };
  }, [searchParams]);

  const handleSort = (key) => {
    let direction = "asc";
    if (sortConfig.key === key && sortConfig.direction === "asc") {
      direction = "desc";
    }
    setSortConfig({ key, direction });
  };

  const sortedRows = [...rows].sort((a, b) => {
    if (!sortConfig.key) return 0;
    const { key, direction } = sortConfig;
    const result =
      typeof a[key] === "string"
        ? a[key].localeCompare(b[key])
        : a[key] - b[key];
    return direction === "asc" ? result : -result;
  });

  if (loading) {
    return <div className="loading">Loading meeting hours...</div>;
  }

  if (error) {
    return <div className="error">{error}</div>;
  }

  const range =
    covered &&
    codeWeeksRange({
      startDate: searchParams.startDate,
      endDate: searchParams.endDate,
      weekStart: covered.start,
      weekEnd: covered.end,
      tz: viewerTimezone,
    });

  return (
    <div className="meeting-hours-container">
      {range && (
        <p
          className="m-0 mb-2 text-xs text-muted-foreground"
          data-testid="meeting-hours-note"
        >
          {meetingHoursNote(range)}
        </p>
      )}
      <Table
        columns={columns}
        data={sortedRows}
        onSort={handleSort}
        sortColumn={sortConfig.key}
        sortDirection={sortConfig.direction}
      />
    </div>
  );
};
