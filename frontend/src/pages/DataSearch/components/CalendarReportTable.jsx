import { useState, useEffect } from "react";
import { getGoogleCalendarEvents } from "@/api/dataSearchApi";
import Table from "@/components/common/Table";
import { flattenGoogleCalendarScheduleData } from "@/utils/flattenScheduleData";
import { activityWindowStart, calendarReportNote } from "@/utils/codeWeeks";
import { MeetingHoursTable } from "@/pages/DataSearch/components/MeetingHoursTable";

const SECTION_TITLE = "m-0 mb-2 text-sm font-semibold";

/**
 * React component to display a report table of Google Calendar events for given Google Calendar search parameters.
 * Above the events, the meeting hours per person and calendar over the
 * whole range.
 * Events are kept for the last 12 weeks only, so when the range starts
 * earlier a line above the table says from when they are listed.
 *
 * @param {Object} props
 * @param {Object} props.googleCalendarReportProps - Props containing search parameters.
 * @param {Object} props.googleCalendarReportProps.searchParams - Search parameters object with:
 *   - startDate: string
 *   - endDate: string
 *   - calendarIds: Array<string>
 *   - ldaps: Array<string>
 * @returns {JSX.Element} Rendered calendar report table with sorting capability.
 */
export const CalendarReportTable = ({ googleCalendarReportProps }) => {
  const [flatEvents, setFlatEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const windowStart = activityWindowStart();
  const startsBeforeWindow =
    googleCalendarReportProps.searchParams.startDate < windowStart;
  const [error, setError] = useState(null);
  const [sortConfig, setSortConfig] = useState({ key: null, direction: "asc" });

  const columns = [
    { header: "LDAP", accessor: "ldap", sortable: true },
    { header: "CALENDAR", accessor: "calendarName", sortable: true },
    { header: "EVENTS", accessor: "summary", sortable: true },
    { header: "DATE", accessor: "date", sortable: true },
    { header: "START TIME", accessor: "joinTime", sortable: false },
    { header: "END TIME", accessor: "leaveTime", sortable: false },
  ];

  useEffect(() => {
    // False once a newer search replaces this one, whose answer then arrives
    // too late to show.
    let alive = true;
    /**
     * Fetches Google Calendar events from backend and flattens them for table display.
     */
    const fetchScheduleData = async () => {
      setLoading(true);
      setError(null);
      try {
        const { data: eventDetails } = await getGoogleCalendarEvents({
          startDate: googleCalendarReportProps.searchParams.startDate,
          endDate: googleCalendarReportProps.searchParams.endDate,
          timeZone: googleCalendarReportProps.searchParams.timeZone,
          calendarIds: googleCalendarReportProps.searchParams.calendarIds,
          ldaps: googleCalendarReportProps.searchParams.ldaps,
        });
        if (!alive) return;
        const flattened = flattenGoogleCalendarScheduleData(
          eventDetails,
          googleCalendarReportProps.searchParams.timeZone,
        );
        setFlatEvents(flattened);
      } catch (err) {
        if (!alive) return;
        setError("Failed to fetch data. Please check the provided parameters.");
        console.error(err);
      } finally {
        if (alive) setLoading(false);
      }
    };
    fetchScheduleData();
    return () => {
      alive = false;
    };
  }, [googleCalendarReportProps.searchParams]);

  /**
   * Handles sorting of table columns.
   * @param {string} key - Column key to sort by.
   */
  const handleSort = (key) => {
    let direction = "asc";
    if (sortConfig.key === key && sortConfig.direction === "asc") {
      direction = "desc";
    }
    setSortConfig({ key, direction });
  };

  /**
   * Sorts a flat array of event objects based on the current sort configuration.
   *
   * @param {Array<Object>} flatEvents - Array of flattened event objects.
   *   Each object should have fields like 'ldap', 'calendarName', 'summary', 'date', etc.
   * @param {Object} sortConfig - Current sorting configuration.
   * @param {string|null} sortConfig.key - Field name to sort by. If null, no sorting is applied.
   * @param {'asc'|'desc'} sortConfig.direction - Sorting direction: 'asc' for ascending, 'desc' for descending.
   * @returns {Array<Object>} A new array sorted according to the specified key and direction.
   */
  const sortedEvents = [...flatEvents].sort((a, b) => {
    if (!sortConfig.key) return 0;
    const { key, direction } = sortConfig;
    const isDate = key === "date";

    // The shown date is in the browser's format ("20/09/2025" in en-GB),
    // which Date cannot parse, so dates sort by the time each one started.
    let aValue = isDate ? new Date(a.startedAt) : a[key];
    let bValue = isDate ? new Date(b.startedAt) : b[key];

    const isString = typeof aValue === "string";

    const comparisonResult = isString
      ? aValue.localeCompare(bValue)
      : aValue - bValue;

    return direction === "asc" ? comparisonResult : -comparisonResult;
  });

  const note = startsBeforeWindow && (
    <p
      className="m-0 mb-2 text-xs text-muted-foreground"
      data-testid="calendar-window-note"
    >
      {calendarReportNote(
        windowStart,
        googleCalendarReportProps.searchParams.timeZone,
      )}
    </p>
  );

  let events;
  if (loading) {
    events = <div className="loading">Loading schedule data...</div>;
  } else if (error) {
    events = <div className="error">{error}</div>;
  } else if (flatEvents.length === 0) {
    events = (
      <>
        {note}
        <div className="no-data">No events found for the given parameters.</div>
      </>
    );
  } else {
    events = (
      <>
        {note}
        <Table
          columns={columns}
          data={sortedEvents}
          onSort={handleSort}
          sortColumn={sortConfig.key}
          sortDirection={sortConfig.direction}
        />
      </>
    );
  }

  // One shape in every state, so the hours stay mounted while the events
  // load and fetch once per search.
  return (
    <div className="schedule-container">
      <section className="mb-6">
        <h3 className={SECTION_TITLE}>Meeting hours</h3>
        <MeetingHoursTable
          searchParams={googleCalendarReportProps.searchParams}
        />
      </section>
      <h3 className={SECTION_TITLE}>Meetings</h3>
      {events}
    </div>
  );
};
