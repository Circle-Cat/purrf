import { useState, useMemo, useEffect, useRef } from "react";
import { todayYmdInTz } from "@/utils/dateTime";
import { Group } from "@/constants/Groups";
import DateRangePicker from "@/components/common/DateRangePicker";
import {
  CODE_WEEKS_MARK,
  coveredRange,
  activityCountsNote,
} from "@/utils/codeWeeks";
import { useViewerTimezone } from "@/hooks/useViewerTimezone";
import Table from "@/components/common/Table";
import { getSummary } from "@/api/dashboardApi";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardContent, CardTitle } from "@/components/ui/card";

/**
 * @typedef {Object} SummaryData
 * @property {number} totalMembers - The total number of members.
 * @property {number} totalCompletedTickets - The total count of finished Jira and Linear tasks.
 * @property {number} totalMergedCls - The total count of merged pull requests, Gerrit changes included.
 * @property {number} totalMergedLoc - The total count of merged LOCs (Lines of Code).
 * @property {number} totalMeetingHours - The total hours of Google meetings attended.
 * @property {number} totalMessagesSent - The total count of chat messages sent (Google Chat and Teams Chat).
 */

/**
 * @typedef {Object} TableMemberData
 * @property {string} ldap - The LDAP of the member.
 * @property {number} tasksDone - Number of Jira and Linear tasks finished.
 * @property {number} mergedCls - Number of pull requests merged, Gerrit changes included.
 * @property {number} mergedLoc - Number of LOCs merged.
 * @property {number} meetingHours - Total duration (in hours) of meetings attended.
 * @property {number} chatMessagesSent - Number of chat messages sent.
 */

const EMPTY_SUMMARY = {
  totalMembers: 0,
  totalCompletedTickets: 0,
  totalMergedCls: 0,
  totalMergedLoc: 0,
  totalMeetingHours: 0,
  totalMessagesSent: 0,
};

/**
 * Dashboard Component
 *
 * Provides a comprehensive overview of team activities and key metrics,
 * offering interactive filtering options. It fetches and displays summary data
 * and a detailed table of member-specific metrics.
 *
 * Features:
 * - Filter data by a selectable date range.
 * - Filter by team groups (Interns, Employees, Volunteers, etc.).
 * - Optionally include or exclude terminated members.
 * - Trigger data fetch with a search button.
 *
 * State:
 * - `selectedStartDate` (string): The start date of the range filter in `YYYY-MM-DD` format.
 * - `selectedEndDate` (string): The end date of the range filter in `YYYY-MM-DD` format.
 * - `groups` (Group[]): Currently selected team groups for filtering.
 * - `includeTerminated` (boolean): Whether terminated members are included in results.
 * - `summaryData` (SummaryData): The fetched summary data from the API.
 * - `tableData` (TableMemberData[]): The detailed member data for the table.
 *
 * Default Behavior:
 * - Date range defaults from the first day of the current month to today (in browser local time).
 * - Initial group selection defaults to `[Group.Interns]`.
 * - Initial `includeTerminated` state is set to `false`.
 * - `summaryData` is initialized with all-zero values.
 * - `tableData` is initialized as an empty array `[]`.
 *
 * Component Props:
 * - None.
 *
 * Handlers:
 * - `handleGroupChange(groupName: Group)`: Toggles selection of a group.
 * - `handleDateChange({ startDate, endDate }: { startDate: string; endDate: string })`: Updates selected date range.
 * - `handleSearch()`: Fetches summary data using current filters and updates state.
 *
 * Notes:
 * - The `getSummary` API is asynchronous and updates `summaryData` and `tableData` on success.
 *   On failure both are cleared and the reason is shown instead.
 * - Date values are managed in browser local time to avoid UTC/local date boundary inconsistencies.
 *
 *
 * @component
 * @returns {JSX.Element} The rendered Dashboard page.
 */
const Dashboard = () => {
  // Every date here is taken in the viewer's profile zone: today, the
  // default range, the range asked for and the footnote. Nothing is asked
  // until it is known.
  const viewerTimezone = useViewerTimezone();
  const today = viewerTimezone ? todayYmdInTz(viewerTimezone) : "";
  // This month so far.
  const defaultStart = today ? `${today.slice(0, 8)}01` : "";
  const defaultEnd = today;

  const [selectedStartDate, setSelectedStartDate] = useState("");
  const [selectedEndDate, setSelectedEndDate] = useState("");

  const [includeTerminated, setIncludeTerminated] = useState(false);

  const [groups, setGroups] = useState([Group.Interns, Group.Employees]);
  const groupsData = Object.values(Group);

  const [error, setError] = useState("");
  // Why the last query failed. While set, the cards show no figures: the
  // previous query's numbers under the new filters would read as theirs.
  const [queryError, setQueryError] = useState("");

  const [summaryData, setSummaryData] = useState(EMPTY_SUMMARY);
  // The range last searched and the days its counts cover.
  const [codeWeekInfo, setCodeWeekInfo] = useState(null);
  // Counts the searches made, so an answer to an older one can be told apart.
  const latestRequest = useRef(0);
  const codeWeeks = codeWeekInfo && coveredRange(codeWeekInfo);
  const codeMark = codeWeeks ? CODE_WEEKS_MARK : "";

  const [sortColumn, setSortColumn] = useState(null);
  const [sortDirection, setSortDirection] = useState("asc");
  const [tableData, setTableData] = useState([]);

  /**
   * Columns configuration for the members table.
   * Must align with {@link TableMemberData}.
   */
  const tableColumns = [
    { header: "LDAP", accessor: "ldap", sortable: true },
    {
      header: `Tasks (Done)${codeMark}`,
      accessor: "tasksDone",
      sortable: true,
    },
    {
      header: `Merged PRs${codeMark}`,
      accessor: "mergedCls",
      sortable: true,
    },
    {
      header: `Merged LOC${codeMark}`,
      accessor: "mergedLoc",
      sortable: true,
    },
    {
      header: `Meeting Hours${codeMark}`,
      accessor: "meetingHours",
      sortable: true,
    },
    {
      header: `Chat Messages Sent${codeMark}`,
      accessor: "chatMessagesSent",
      sortable: true,
    },
  ];

  /**
   * Toggles the selection of a team group.
   * This function does not return a value; instead, it updates component state.
   * @param {Group} groupName - The group to add or remove from the selection.
   */
  const handleGroupChange = (groupName) => {
    setGroups((prevGroups) => {
      const updatedGroups = prevGroups.includes(groupName)
        ? prevGroups.filter((g) => g !== groupName)
        : [...prevGroups, groupName];

      if (updatedGroups.length > 0) {
        setError("");
      }

      return updatedGroups;
    });
  };

  /**
   * Updates the state with the new selected date range.
   * @param {{ startDate: string; endDate: string }} newDates
   */
  const handleDateChange = ({ startDate, endDate }) => {
    setSelectedStartDate(startDate);
    setSelectedEndDate(endDate);
  };

  /**
   * Fetches and processes data from the API based on the provided filters.
   * Updates `summaryData` and `tableData` states.
   * @param {string} startDate - The start date for the data fetch.
   * @param {string} endDate - The end date for the data fetch.
   * @param {Group[]} groups - The list of groups to filter by.
   * @param {boolean} includeTerminated - Whether to include terminated members.
   */
  const fetchDataAndRender = async ({
    startDate,
    endDate,
    groups,
    includeTerminated,
  }) => {
    const request = ++latestRequest.current;
    // The zone this search is asked in, kept with its answer.
    const timeZone = viewerTimezone;
    try {
      // The summary has one row per member of the selected groups, members
      // with no activity included, so its length is the member count.
      const { data: summaryResult } = await getSummary({
        startDate: startDate,
        endDate: endDate,
        groups: groups,
        includeTerminated: includeTerminated,
        timeZone,
      });
      // A newer search was made meanwhile; its answer is the one to show.
      if (request !== latestRequest.current) return;

      const accumulatedSummary = summaryResult.reduce(
        (acc, member) => {
          acc.totalCompletedTickets += member.task_done;
          acc.totalMergedCls += member.cl_merged;
          acc.totalMergedLoc += member.loc_merged;
          acc._totalMeetingHoursInCents += Math.round(
            member.meeting_hours * 100,
          );
          acc.totalMessagesSent += member.chat_count;
          return acc;
        },
        {
          totalCompletedTickets: 0,
          totalMergedCls: 0,
          totalMergedLoc: 0,
          _totalMeetingHoursInCents: 0,
          totalMessagesSent: 0,
        },
      );

      const finalTotalMeetingHours =
        accumulatedSummary._totalMeetingHoursInCents / 100;

      const newTableData = summaryResult.map((member) => ({
        ldap: member.ldap,
        tasksDone: member.task_done,
        mergedCls: member.cl_merged,
        mergedLoc: member.loc_merged,
        meetingHours: member.meeting_hours,
        chatMessagesSent: member.chat_count,
      }));

      setTableData(newTableData);
      setCodeWeekInfo({
        startDate,
        endDate,
        from: summaryResult[0]?.code_covered_start,
        until: summaryResult[0]?.code_covered_end,
        tz: timeZone,
      });

      setSummaryData({
        totalCompletedTickets: accumulatedSummary.totalCompletedTickets,
        totalMergedCls: accumulatedSummary.totalMergedCls,
        totalMergedLoc: accumulatedSummary.totalMergedLoc,
        totalMessagesSent: accumulatedSummary.totalMessagesSent,
        totalMeetingHours: finalTotalMeetingHours,
        totalMembers: summaryResult.length,
      });
      setQueryError("");
    } catch (err) {
      if (request !== latestRequest.current) return;
      setTableData([]);
      setSummaryData(EMPTY_SUMMARY);
      setCodeWeekInfo(null);
      setQueryError(
        err?.response?.data?.message || "Could not load the activity summary.",
      );
    }
  };

  /**
   * Handler for the initial data fetch when the component mounts.
   */
  const handleInitialLoad = () => {
    setSelectedStartDate(defaultStart);
    setSelectedEndDate(defaultEnd);
    fetchDataAndRender({
      startDate: defaultStart,
      endDate: defaultEnd,
      groups: [Group.Interns, Group.Employees],
      includeTerminated: false,
    });
  };

  /**
   * Handler for the search button click.
   */
  const handleSearchClick = () => {
    if (!viewerTimezone) return;
    if (groups.length === 0) {
      setError("Groups are required.");
    } else {
      setError("");
      fetchDataAndRender({
        startDate: selectedStartDate,
        endDate: selectedEndDate,
        groups: groups,
        includeTerminated: includeTerminated,
      });
    }
  };

  /**
   * Toggles the sorting direction or sets a new column to sort by.
   * @param {string} columnAccessor - The key of the column to sort by.
   */
  const handleSort = (columnAccessor) => {
    if (sortColumn === columnAccessor) {
      setSortDirection((prevDir) => (prevDir === "asc" ? "desc" : "asc"));
    } else {
      setSortColumn(columnAccessor);
      setSortDirection("asc");
    }
  };

  /**
   * Memoized value for the sorted table data. Recalculates only when
   * `tableData`, `sortColumn`, or `sortDirection` changes.
   * @type {TableMemberData[]}
   */
  const sortedTableData = useMemo(() => {
    if (!sortColumn || tableData.length === 0) {
      return tableData;
    }
    const sortableData = [...tableData];
    sortableData.sort((a, b) => {
      const valA = a[sortColumn];
      const valB = b[sortColumn];
      let comparison = 0;
      if (sortColumn === "ldap") {
        comparison = String(valA).localeCompare(String(valB));
      } else {
        comparison = Number(valA) - Number(valB);
      }
      return sortDirection === "asc" ? comparison : -comparison;
    });
    return sortableData;
  }, [tableData, sortColumn, sortDirection]);

  /**
   * Effect hook to trigger an initial data fetch and set the user's name from the Cloudflare JWT cookie.
   *
   * This hook runs once the viewer's zone is known. It first triggers the `handleInitialLoad` function to perform
   * the initial data fetch. Then, it checks if a Cloudflare JWT Authorization cookie (`CF_Authorization`)
   * is present. If found, it extracts the user's name and sets the greeting message accordingly.
   *
   * @hook
   * @function useEffect
   * @see getCookie
   * @see extractCloudflareUserName
   */

  useEffect(() => {
    if (!viewerTimezone) return;
    handleInitialLoad();

    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewerTimezone]);

  return (
    <div className="flex flex-col p-5">
      <div className="flex flex-row gap-3 overflow-x-auto pb-2">
        {[
          { title: "Members", value: summaryData.totalMembers },
          {
            title: "Tasks (Done)",
            value: summaryData.totalCompletedTickets,
            mark: codeMark,
          },
          {
            title: "Merged PRs",
            value: summaryData.totalMergedCls,
            mark: codeMark,
          },
          {
            title: "Merged LOC",
            value: summaryData.totalMergedLoc,
            mark: codeMark,
          },
          {
            title: "Meeting Hours",
            value: summaryData.totalMeetingHours,
            mark: codeMark,
          },
          {
            title: "Chat Messages Sent",
            value: summaryData.totalMessagesSent,
            mark: codeMark,
          },
        ].map((item, index) => (
          <Card
            key={index}
            className="flex-1 min-w-[140px] gap-0 py-3"
            data-testid={`card-${item.title.replace(/\s+/g, "-")}`}
          >
            <CardHeader className="p-3 pb-0">
              <CardTitle className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
                {item.title}
                {item.mark}
              </CardTitle>
            </CardHeader>
            <CardContent className="p-3 pt-1">
              <div className="text-lg font-bold">
                {queryError ? "—" : item.value}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
      {codeWeeks && (
        <p
          className="m-0 mb-3 text-xs text-muted-foreground"
          data-testid="code-weeks-note"
        >
          {activityCountsNote(codeWeeks)}
        </p>
      )}

      <div className="relative mb-5 flex flex-wrap items-center gap-2.5">
        <DateRangePicker
          defaultStartDate={defaultStart}
          defaultEndDate={defaultEnd}
          today={today || undefined}
          onChange={handleDateChange}
        />

        <div className="flex items-center gap-[30px]">
          {groupsData.map((group) => {
            const isRequired = [
              Group.Interns,
              Group.Employees,
              Group.Volunteers,
            ].includes(group);

            return (
              <div key={group} className="mr-[5px]">
                <label
                  className={`flex h-8 items-center whitespace-nowrap text-[0.9em]${
                    isRequired && error
                      ? " after:ml-[2px] after:text-red-500 after:content-['*']"
                      : ""
                  }`}
                >
                  <input
                    type="checkbox"
                    className="mr-[5px] h-4 w-4"
                    checked={groups.includes(group)}
                    onChange={() => handleGroupChange(group)}
                  />
                  <span className="text-black">{group}</span>
                </label>
              </div>
            );
          })}

          <label className="mr-[5px] flex h-8 items-center whitespace-nowrap text-[0.9em]">
            <input
              type="checkbox"
              className="mr-[5px] h-4 w-4"
              checked={includeTerminated}
              onChange={(e) => setIncludeTerminated(e.target.checked)}
            />
            <span className="text-black">Include Terminated Members</span>
          </label>
        </div>

        {error && (
          <div className="absolute left-[23.5%] top-[60%] mt-1 block text-xs text-destructive">
            {error}
          </div>
        )}

        <Button size="sm" onClick={handleSearchClick}>
          Search
        </Button>
      </div>

      {queryError && (
        <p role="alert" className="mb-3 text-sm text-destructive">
          {queryError}
        </p>
      )}

      <Table
        columns={tableColumns}
        data={sortedTableData}
        onSort={handleSort}
        sortColumn={sortColumn}
        sortDirection={sortDirection}
      />
    </div>
  );
};

export default Dashboard;
