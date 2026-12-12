import { useState, useEffect } from "react";
import { getTaskDetails, getTaskBrief } from "@/api/dataSearchApi";
import { TaskStatus } from "@/constants/Groups";
import { useViewerTimezone } from "@/hooks/useViewerTimezone";
import { codeWeeksRange, tasksReportNote } from "@/utils/codeWeeks";

/** Status indicator dot color, keyed by display status name. */
const STATUS_DOT_CLASS = {
  "To Do": "bg-[#f39c12]",
  "In Progress": "bg-primary",
  Done: "bg-[#27ae60]",
};

const LOADING_OR_EMPTY = "p-5 text-center text-[0.9rem] text-gray-400";

/**
 * @typedef {Object} StatusData
 * @property {string} status - The status name (e.g., "To Do", "In Progress", "Done").
 * @property {number} count - Number of issues in this status, Jira's and
 *   Linear's, as the API counts them. A finished count over whole weeks can be
 *   larger than `issueIds`, which lists only issues still held in detail.
 * @property {string|number} storyPoints - Total story points for this status.
 * @property {Array<string>} issueIds - List of issue IDs.
 */

/**
 * @typedef {Object} User
 * @property {string} name - User display name.
 *   If `ldapsAndDisplayNames` has a mapping for the LDAP, format as "ldap (displayName)", otherwise just "ldap".
 * @property {Array<StatusData>} statusData - Array of status data for the user.
 */

/**
 * Mapping API status keys to user-friendly display names
 */
const statusDisplayNamesMap = {
  [TaskStatus.TODO]: "To Do",
  [TaskStatus.IN_PROGRESS]: "In Progress",
  [TaskStatus.DONE]: "Done",
};

/**
 * Format task brief data into a structured format for rendering.
 *
 * For each user:
 * - "To Do" and "In Progress" will always have `storyPoints` set to "-"
 * - "Done" will include a numeric story points value formatted to one decimal place (e.g., "0.0")
 * - Counts come from the API's `<status>_count` fields, not the list lengths
 * - User name will use the LDAP displayName if provided, otherwise fallback to LDAP
 * - Displays only the statuses present in the `statusList` parameter.
 *
 * @param {Object} taskBriefs - Raw task briefs data.
 * @param {Object} ldapsAndDisplayNames - Optional mapping from LDAP to display name.
 * @param {string[]} statusList - List of status keys (e.g., "todo", "in_progress", "done") to display.
 * @returns {Array<User>} - Formatted user data with status breakdown.
 */
const formatTaskBriefsData = (taskBriefs, ldapsAndDisplayNames, statusList) => {
  if (!taskBriefs || !statusList) {
    return [];
  }
  const users = [];
  for (const userLdap in taskBriefs) {
    if (userLdap === "time_range") {
      continue;
    }
    const userData = taskBriefs[userLdap];
    const displayName = ldapsAndDisplayNames?.[userLdap] ?? null;

    const userStatusData = [];
    statusList.forEach((statusKey) => {
      const displayStatusName = statusDisplayNamesMap[statusKey] || statusKey;
      const issueIds = userData[statusKey] ?? [];
      const count = userData[`${statusKey}_count`] ?? issueIds.length;

      let storyPoints = "-";
      if (statusKey === TaskStatus.DONE) {
        storyPoints = (userData.done_story_points_total ?? 0).toFixed(1);
      }

      userStatusData.push({
        status: displayStatusName,
        count: count,
        storyPoints: storyPoints,
        issueIds: issueIds,
      });
    });

    users.push({
      name: displayName ? `${userLdap} (${displayName})` : userLdap,
      statusData: userStatusData,
    });
  }
  return users;
};

/**
 * Render a single task detail row.
 *
 * @param {Object} props
 * @param {Object} props.task - Task object containing issue details.
 * @param {string} props.task.issue_key - Unique key of the issue.
 * @param {string} props.task.issue_title - Title/summary of the issue.
 * @param {number|string|null} props.task.story_point - Story point value of
 *   the issue; null for Linear issues, which have none, shown as `-`.
 * @param {string} [props.task.issue_id] - The id asked for; shown when
 *   `issue_key` is missing.
 * @param {string|null} [props.task.url] - Link to the issue on Jira or
 *   Linear; null for a Jira issue stored without its key. Only an https link
 *   is followed.
 * @param {string} [props.task.finish_date] - Date string in `YYYYMMDD` format.
 *   If provided, it will be parsed into `YYYY/MM/DD`.
 *   If missing or invalid, a hyphen (`-`) will be displayed instead.
 * @returns {JSX.Element} Table row element representing task details.
 */
const TaskDetailRow = ({ task }) => {
  // An issue no longer stored comes back with its id alone.
  const key = task.issue_key ?? task.issue_id;
  const link = task.url?.startsWith("https://") ? task.url : null;
  const formattedDate = task.finish_date
    ? `${task.finish_date.slice(0, 4)}/${task.finish_date.slice(4, 6)}/${task.finish_date.slice(6, 8)}`
    : "-";

  return (
    <tr className="even:bg-muted hover:bg-muted [&>td]:px-[15px] [&>td]:py-2 [&>td]:text-[0.8rem]">
      <td>
        {link ? (
          <a
            href={link}
            target="_blank"
            rel="noreferrer"
            className="text-primary hover:underline"
          >
            {key}
          </a>
        ) : (
          key
        )}
      </td>
      <td>{task.issue_title}</td>
      <td>{task.story_point ?? "-"}</td>
      <td>{formattedDate}</td>
    </tr>
  );
};

/**
 * Render a collapsible row for a task status (e.g., To Do, In Progress, Done).
 * Expands to show task details on click.
 *
 * @param {Object} props
 * @param {StatusData} props.statusItem - Status data including count, story points, and issue IDs.
 * @returns {JSX.Element}
 */
const StatusRow = ({ statusItem }) => {
  const [isCollapsed, setIsCollapsed] = useState(true);
  const [tasks, setTasks] = useState(null);
  const [isLoading, setIsLoading] = useState(false);

  const { status, count, storyPoints, issueIds } = statusItem;

  const handleRowClick = async () => {
    setIsCollapsed(!isCollapsed);

    if (isCollapsed && issueIds && issueIds.length > 0 && !tasks) {
      setIsLoading(true);
      try {
        const { data: fetchedTasks } = await getTaskDetails({
          issueIds: issueIds,
        });
        setTasks(fetchedTasks);
      } catch (error) {
        console.error("Failed to fetch task details:", error);
      } finally {
        setIsLoading(false);
      }
    }
  };

  return (
    <>
      <tr
        onClick={handleRowClick}
        className="cursor-pointer transition-colors hover:bg-muted [&>td]:px-[15px] [&>td]:py-3 [&>td]:align-middle [&>td]:text-[0.9rem]"
      >
        <td>
          <span className="flex items-center gap-2 font-medium">
            <span
              className={`inline-block size-2.5 shrink-0 rounded-full ${
                STATUS_DOT_CLASS[status] ?? "bg-gray-400"
              }`}
            />
            {status}
          </span>
        </td>
        <td>
          {count}
          {count > issueIds.length && (
            <span className="ml-1 text-xs text-muted-foreground">
              ({issueIds.length} listed)
            </span>
          )}
        </td>
        <td>{storyPoints || ""}</td>
        <td className="w-5 text-right font-bold text-gray-400">
          {isCollapsed ? ">" : "v"}
        </td>
      </tr>
      {!isCollapsed && (
        <tr>
          <td colSpan="4" className="p-0">
            {isLoading && <div className={LOADING_OR_EMPTY}>Loading...</div>}
            {!isLoading && tasks && (
              <table className="w-full table-fixed border-collapse [&_thead_th]:bg-muted [&_thead_th]:px-[15px] [&_thead_th]:py-2 [&_thead_th]:text-left [&_thead_th]:text-[0.8rem] [&_thead_th]:font-semibold [&_thead_th]:text-muted-foreground">
                <thead>
                  <tr>
                    <th className="w-[15%]">Key</th>
                    <th className="w-[45%]">Title</th>
                    <th className="w-[20%]">Story Points</th>
                    <th className="w-[20%]">Finished Date</th>
                  </tr>
                </thead>
                <tbody>
                  {tasks.map((task, index) => (
                    <TaskDetailRow key={index} task={task} />
                  ))}
                </tbody>
              </table>
            )}
            {!isLoading && (!tasks || tasks.length === 0) && (
              <div className={LOADING_OR_EMPTY}>N/A</div>
            )}
          </td>
        </tr>
      )}
    </>
  );
};

/**
 * Render a table for a single user's task data.
 *
 * @param {Object} props
 * @param {User} props.user - User object with name and statusData.
 * @returns {JSX.Element}
 */
const UserTable = ({ user }) => (
  <div
    className="mb-5 overflow-hidden rounded-lg border"
    data-testid="user-table"
  >
    <div className="bg-muted p-[15px]">
      <h4 className="m-0 text-[1.2rem] font-semibold text-foreground">
        {user.name}
      </h4>
    </div>
    <table className="w-full border-collapse [&_thead_th]:bg-muted [&_thead_th]:px-[15px] [&_thead_th]:py-3 [&_thead_th]:text-left [&_thead_th]:text-[0.9rem] [&_thead_th]:font-semibold [&_thead_th]:text-muted-foreground">
      <thead>
        <tr>
          <th>Status</th>
          <th>Count</th>
          <th>Story Points</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        {user.statusData.map((statusItem, index) => (
          <StatusRow key={index} statusItem={statusItem} />
        ))}
      </tbody>
    </table>
  </div>
);

/**
 * TaskReportTable component.
 *
 * Fetches task briefs based on the provided `taskReportProps` and renders a
 * table showing each user's Jira and Linear issues by status. When the
 * finished counts cover other days than picked, a line above the table says
 * which; a
 * count larger than its list says how many are listed.
 *
 * @param {Object} props
 * @param {Object} props.taskReportProps - Encapsulates all necessary props for the report.
 * @param {Object} props.taskReportProps.searchParams - Parameters for fetching tasks.
 * @param {string} props.taskReportProps.searchParams.startDate - Start date for filtering issues.
 * @param {string} props.taskReportProps.searchParams.endDate - End date for filtering issues.
 * @param {string[]} props.taskReportProps.searchParams.projectIds - List of project IDs to filter.
 * @param {string[]} props.taskReportProps.searchParams.statusList - List of task statuses to filter.
 * @param {string[]} props.taskReportProps.searchParams.ldaps - List of user LDAPs to include in the report.
 * @param {Object} [props.taskReportProps.ldapsAndDisplayNames] - Optional mapping from LDAP to display name.
 *
 * @returns {JSX.Element} A table of users and their task status breakdown,
 * or a loading / "N/A" message if data is unavailable.
 *
 * @example
 * const taskReportProps = {
 *   searchParams: {
 *     startDate: "2025-09-01",
 *     endDate: "2025-09-10",
 *     projectIds: ["PROJ1", "PROJ2"],
 *     statusList: [TaskStatus.DONE],
 *     ldaps: ["alice", "bob"]
 *   },
 *   ldapsAndDisplayNames: {
 *     alice: "Alice Zhang",
 *     bob: "Bob Li"
 *   }
 * };
 *
 * <TaskReportTable taskReportProps={taskReportProps} />
 */

const TaskReportTable = ({ taskReportProps }) => {
  const [taskSummaryData, setTaskSummaryData] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const viewerTimezone = useViewerTimezone();

  useEffect(() => {
    if (!taskReportProps.searchParams) {
      // A search still waiting is dropped, so it will not end the loading.
      setIsLoading(false);
      return;
    }
    // False once a newer search replaces this one, whose answer then arrives
    // too late to show.
    let alive = true;
    const fetchTaskSummaryData = async () => {
      setIsLoading(true);
      try {
        const { data: summary } = await getTaskBrief(
          taskReportProps.searchParams,
        );
        if (!alive) return;
        setTaskSummaryData(summary);
      } catch (err) {
        if (!alive) return;
        console.error("Failed to fetch task summary data:", err);
        setTaskSummaryData(null);
      } finally {
        if (alive) setIsLoading(false);
      }
    };

    fetchTaskSummaryData();
    return () => {
      alive = false;
    };
  }, [taskReportProps.searchParams]);

  if (isLoading) {
    return <div className={LOADING_OR_EMPTY}>Loading...</div>;
  }

  if (!taskSummaryData) {
    return <div className={LOADING_OR_EMPTY}>N/A</div>;
  }

  const { time_range: covered } = taskSummaryData;
  const doneWeeks =
    covered?.whole_weeks &&
    codeWeeksRange({
      startDate: taskReportProps.searchParams.startDate,
      endDate: taskReportProps.searchParams.endDate,
      weekStart: covered.start_dt?.slice(0, 10),
      weekEnd: covered.end_dt?.slice(0, 10),
      tz: viewerTimezone,
    });

  const formattedData = formatTaskBriefsData(
    taskSummaryData,
    taskReportProps.ldapsAndDisplayNames,
    taskReportProps.searchParams.statusList,
  );

  return (
    <div
      className="overflow-hidden rounded-lg text-foreground"
      data-testid="tasks-table-container"
    >
      {doneWeeks && (
        <p
          className="m-0 mb-2 text-xs text-muted-foreground"
          data-testid="tasks-weeks-note"
        >
          {tasksReportNote(doneWeeks)}
        </p>
      )}
      {formattedData.map((user, index) => (
        <UserTable key={index} user={user} />
      ))}
    </div>
  );
};

export default TaskReportTable;
