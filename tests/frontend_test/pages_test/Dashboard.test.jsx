import {
  act,
  render,
  screen,
  fireEvent,
  cleanup,
} from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { useState } from "react";
import "@testing-library/jest-dom/vitest";

import Dashboard from "@/pages/Dashboard";
import DateRangePicker from "@/components/common/DateRangePicker";

import { Group } from "@/constants/Groups";
import { getSummary, getLdapsAndDisplayNames } from "@/api/dashboardApi";

vi.mock("@/components/common/DateRangePicker", () => {
  return {
    default: vi.fn(({ onChange, defaultStartDate, defaultEndDate }) => {
      const [startDate, setStartDate] = useState(defaultStartDate);
      const [endDate, setEndDate] = useState(defaultEndDate);

      const handleDateChange = (newDate) => {
        const updatedStartDate = newDate.startDate ?? startDate;
        const updatedEndDate = newDate.endDate ?? endDate;

        setStartDate(updatedStartDate);
        setEndDate(updatedEndDate);

        onChange({ startDate: updatedStartDate, endDate: updatedEndDate });
      };

      return (
        <div data-testid="mock-date-range-picker">
          <input
            data-testid="start-date-input"
            defaultValue={startDate}
            onChange={(e) => handleDateChange({ startDate: e.target.value })}
          />
          <input
            data-testid="end-date-input"
            defaultValue={endDate}
            onChange={(e) => handleDateChange({ endDate: e.target.value })}
          />
        </div>
      );
    }),
  };
});

vi.mock("@/components/common/Table", () => ({
  default: ({ columns, data, onSort, sortColumn, sortDirection }) => (
    <table data-testid="mock-table">
      <thead>
        <tr>
          {columns.map((col) => (
            <th
              key={col.accessor}
              data-testid={`table-header-${col.accessor}`}
              onClick={() => onSort(col.accessor)}
            >
              {col.header}
              {sortColumn === col.accessor && (
                <span>{sortDirection === "asc" ? " ▲" : " ▼"}</span>
              )}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {data.map((item, index) => (
          <tr key={index}>
            {columns.map((col) => (
              <td key={col.accessor}>{item[col.accessor]}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  ),
}));

// The viewer's profile zone; null while the profile loads.
const viewerTimezone = vi.hoisted(() => vi.fn());
vi.mock("@/hooks/useViewerTimezone", () => ({
  useViewerTimezone: () => viewerTimezone(),
}));

vi.mock("@/api/dashboardApi", () => ({
  getSummary: vi.fn(),
  getLdapsAndDisplayNames: vi.fn(),
}));

// Feb 16 04:00 in Shanghai, the profile zone, still Feb 15 in the runner's
// UTC.
const MOCK_NOW = new Date("2024-02-15T20:00:00Z");
// This month so far in Shanghai.
const DEFAULT_START = "2024-02-01";
const DEFAULT_END = "2024-02-16";

const mockSummaryData = [
  {
    ldap: "test.user1",
    task_done: 5,
    cl_merged: 10,
    loc_merged: 100,
    meeting_hours: 50,
    chat_count: 200,
  },
  {
    ldap: "test.user2",
    task_done: 2,
    cl_merged: 20,
    loc_merged: 200,
    meeting_hours: 20,
    chat_count: 150,
  },
  {
    ldap: "test.user3",
    task_done: 8,
    cl_merged: 5,
    loc_merged: 50,
    meeting_hours: 10,
    chat_count: 50,
  },
];

/** A promise with its resolve handle, to answer requests out of order. */
const deferred = () => {
  let resolve;
  const promise = new Promise((r) => {
    resolve = r;
  });
  return { promise, resolve };
};

describe("Dashboard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(MOCK_NOW);
    viewerTimezone.mockReturnValue("Asia/Shanghai");
    getSummary.mockResolvedValue({ data: [] }); // Default mock to prevent unwanted errors
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
    afterEach(cleanup);
  });

  it("fetches and displays summary and table data correctly on search", async () => {
    getSummary.mockResolvedValue({ data: mockSummaryData });

    render(<Dashboard />);

    await vi.waitFor(() => {
      expect(getSummary).toHaveBeenCalled();
    });
    // Dashboard needs only the summary permission, so it must not read the
    // LDAP directory (PUR-777).
    expect(getLdapsAndDisplayNames).not.toHaveBeenCalled();

    await vi.waitFor(() => {
      expect(screen.getByTestId("card-Members")).toHaveTextContent("3"); // one per summary row
      expect(screen.getByTestId("card-Tasks-(Done)")).toHaveTextContent("15"); // 5+2+8
      expect(screen.getByTestId("card-Merged-PRs")).toHaveTextContent("35"); // 10+20+5
      expect(screen.getByTestId("card-Merged-LOC")).toHaveTextContent("350"); // 100+200+50
      expect(screen.getByTestId("card-Meeting-Hours")).toHaveTextContent("80"); // 50+20+10
      expect(screen.getByTestId("card-Chat-Messages-Sent")).toHaveTextContent(
        "400",
      ); // 200+150+50
    });

    await vi.waitFor(() => {
      expect(screen.getByText("test.user1")).toBeInTheDocument();
      expect(screen.getByText("test.user2")).toBeInTheDocument();
      expect(screen.getByText("test.user3")).toBeInTheDocument();
    });
  });

  it("marks every count and footnotes the days they cover", async () => {
    // The default range, 1 to 16 Feb 2024 in Shanghai, reads from 00:00 UTC
    // on Mon 29 Jan, whole weeks, to the end of 16 Feb in Shanghai.
    getSummary.mockResolvedValue({
      data: mockSummaryData.map((row) => ({
        ...row,
        code_covered_start: "2024-01-29T00:00:00+00:00",
        code_covered_end: "2024-02-16T23:59:59.999999+08:00",
      })),
    });

    render(<Dashboard />);

    await vi.waitFor(() => {
      expect(screen.getByTestId("code-weeks-note")).toHaveTextContent(
        "* Counts cover Jan 29, 2024 08:00 – Feb 17, 2024 00:00 (Asia/Shanghai), where some weeks can only be counted whole.",
      );
    });
    expect(screen.getByTestId("card-Merged-PRs")).toHaveTextContent(
      "Merged PRs*",
    );
    expect(screen.getByTestId("card-Merged-LOC")).toHaveTextContent(
      "Merged LOC*",
    );
    for (const title of [
      "Tasks (Done)",
      "Meeting Hours",
      "Chat Messages Sent",
    ]) {
      expect(
        screen.getByTestId(`card-${title.replace(/\s+/g, "-")}`),
      ).toHaveTextContent(`${title}*`);
    }
    expect(screen.getByTestId("card-Members")).not.toHaveTextContent("*");
    expect(screen.getByTestId("table-header-mergedCls")).toHaveTextContent(
      "Merged PRs*",
    );
    expect(screen.getByTestId("table-header-mergedLoc")).toHaveTextContent(
      "Merged LOC*",
    );
    for (const [accessor, header] of [
      ["tasksDone", "Tasks (Done)*"],
      ["meetingHours", "Meeting Hours*"],
      ["chatMessagesSent", "Chat Messages Sent*"],
    ]) {
      expect(screen.getByTestId(`table-header-${accessor}`)).toHaveTextContent(
        header,
      );
    }
    expect(screen.getByTestId("table-header-ldap")).toHaveTextContent(/^LDAP$/);
  });

  it("says nothing about weeks when the counts cover the days picked", async () => {
    getSummary.mockResolvedValue({
      data: mockSummaryData.map((row) => ({
        ...row,
        code_covered_start: `${DEFAULT_START}T00:00:00+08:00`,
        code_covered_end: `${DEFAULT_END}T23:59:59.999999+08:00`,
      })),
    });

    render(<Dashboard />);

    await vi.waitFor(() => {
      expect(screen.getByTestId("card-Merged-PRs")).toHaveTextContent("35");
    });
    expect(screen.queryByTestId("code-weeks-note")).not.toBeInTheDocument();
    expect(screen.getByTestId("table-header-mergedCls")).toHaveTextContent(
      /^Merged PRs$/,
    );
  });

  it("asks for nothing until the zone is known, then this month in it", async () => {
    viewerTimezone.mockReturnValue(null);

    const { rerender } = render(<Dashboard />);
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(getSummary).not.toHaveBeenCalled();

    viewerTimezone.mockReturnValue("Asia/Shanghai");
    rerender(<Dashboard />);

    await vi.waitFor(() => expect(getSummary).toHaveBeenCalledTimes(1));
    expect(getSummary).toHaveBeenCalledWith({
      startDate: DEFAULT_START,
      endDate: DEFAULT_END,
      groups: [Group.Interns, Group.Employees],
      includeTerminated: false,
      timeZone: "Asia/Shanghai",
    });
    expect(DateRangePicker.mock.calls.at(-1)[0]).toMatchObject({
      defaultStartDate: DEFAULT_START,
      defaultEndDate: DEFAULT_END,
      today: DEFAULT_END,
    });
  });

  it("starts the month in the profile zone when it has turned there", async () => {
    // Mar 1 04:00 in Shanghai, still Feb 29 in the runner's UTC.
    vi.setSystemTime(new Date("2024-02-29T20:00:00Z"));

    render(<Dashboard />);

    await vi.waitFor(() => expect(getSummary).toHaveBeenCalled());
    expect(getSummary).toHaveBeenCalledWith(
      expect.objectContaining({
        startDate: "2024-03-01",
        endDate: "2024-03-01",
        timeZone: "Asia/Shanghai",
      }),
    );
  });

  it("handles empty API results gracefully", async () => {
    getSummary.mockResolvedValue({ data: [] });

    render(<Dashboard />);

    await vi.waitFor(() => {
      expect(getSummary).toHaveBeenCalled();

      const cards = [
        "Members",
        "Tasks-(Done)",
        "Merged-PRs",
        "Merged-LOC",
        "Meeting-Hours",
        "Chat-Messages-Sent",
      ];
      cards.forEach((id) => {
        expect(screen.getByTestId(`card-${id}`)).toHaveTextContent("0");
      });
    });

    const tableBody = screen.getByTestId("mock-table").querySelector("tbody");
    expect(tableBody).toBeEmptyDOMElement();
  });

  /** A refusal shaped like the API client's: the server's message on the response. */
  const refusal = (message) =>
    Object.assign(new Error("Request failed"), {
      response: { data: { message } },
    });

  it("says why a query failed and drops the numbers of the one before", async () => {
    // The old numbers under the new dates would read as that range's activity.
    getSummary.mockResolvedValueOnce({ data: mockSummaryData });
    render(<Dashboard />);
    await vi.waitFor(() =>
      expect(screen.getByText("test.user1")).toBeInTheDocument(),
    );

    getSummary.mockRejectedValueOnce(
      refusal("End date must not be before start date."),
    );
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await vi.waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "End date must not be before start date.",
      ),
    );
    expect(screen.queryByText("test.user1")).not.toBeInTheDocument();
    expect(screen.getByTestId("card-Members")).toHaveTextContent("—");
    expect(screen.getByTestId("card-Merged-PRs")).toHaveTextContent("—");
  });

  it("falls back to a general message when the server gives none", async () => {
    getSummary.mockRejectedValueOnce(new Error("Network Error"));

    render(<Dashboard />);

    await vi.waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Could not load the activity summary.",
      ),
    );
  });

  it("keeps the newer search's answer when an older one arrives last", async () => {
    const older = deferred();
    const newer = deferred();
    getSummary
      .mockReturnValueOnce(older.promise)
      .mockReturnValueOnce(newer.promise);

    render(<Dashboard />);
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await act(async () => {
      newer.resolve({ data: mockSummaryData });
    });
    await act(async () => {
      older.resolve({ data: [mockSummaryData[0]] });
    });

    expect(screen.getByTestId("card-Members")).toHaveTextContent("3");
    expect(screen.getByTestId("card-Tasks-(Done)")).toHaveTextContent("15");
  });

  it("ignores an older search's failure that arrives last", async () => {
    const older = deferred();
    getSummary
      .mockReturnValueOnce(older.promise)
      .mockResolvedValueOnce({ data: mockSummaryData });

    render(<Dashboard />);
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await vi.waitFor(() =>
      expect(screen.getByTestId("card-Members")).toHaveTextContent("3"),
    );
    await act(async () => {
      older.resolve(Promise.reject(refusal("Something went wrong.")));
    });

    expect(screen.getByTestId("card-Members")).toHaveTextContent("3");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("clears the failure once a query succeeds", async () => {
    getSummary.mockRejectedValueOnce(refusal("Something went wrong."));
    render(<Dashboard />);
    await vi.waitFor(() =>
      expect(screen.getByRole("alert")).toBeInTheDocument(),
    );

    getSummary.mockResolvedValueOnce({ data: mockSummaryData });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await vi.waitFor(() =>
      expect(screen.getByTestId("card-Members")).toHaveTextContent("3"),
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("sorts table data correctly by numeric column (tasksDone) in ascending and descending order", async () => {
    getSummary.mockResolvedValue({ data: mockSummaryData });

    render(<Dashboard />);

    await vi.waitFor(() => {
      expect(screen.getByText("test.user1")).toBeInTheDocument();
    });

    const tasksHeader = screen.getByTestId("table-header-tasksDone");

    let tableRows = screen
      .getByTestId("mock-table")
      .querySelectorAll("tbody tr td:first-child");
    expect(tableRows[0]).toHaveTextContent("test.user1");
    expect(tableRows[1]).toHaveTextContent("test.user2");
    expect(tableRows[2]).toHaveTextContent("test.user3");

    fireEvent.click(tasksHeader);
    tableRows = screen
      .getByTestId("mock-table")
      .querySelectorAll("tbody tr td:first-child");
    expect(tableRows[0]).toHaveTextContent("test.user2"); // 2 tickets
    expect(tableRows[1]).toHaveTextContent("test.user1"); // 5 tickets
    expect(tableRows[2]).toHaveTextContent("test.user3"); // 8 tickets

    fireEvent.click(tasksHeader);
    tableRows = screen
      .getByTestId("mock-table")
      .querySelectorAll("tbody tr td:first-child");
    expect(tableRows[0]).toHaveTextContent("test.user3"); // 8 tickets
    expect(tableRows[1]).toHaveTextContent("test.user1"); // 5 tickets
    expect(tableRows[2]).toHaveTextContent("test.user2"); // 2 tickets
  });

  it("sorts table data correctly by string column (ldap) in ascending and descending order", async () => {
    getSummary.mockResolvedValue({ data: mockSummaryData });

    render(<Dashboard />);
    await vi.waitFor(() => {
      expect(screen.getByText("test.user1")).toBeInTheDocument();
    });

    const ldapHeader = screen.getByTestId("table-header-ldap");

    // Click to sort ascending
    fireEvent.click(ldapHeader);
    const tableRowsAsc = screen
      .getByTestId("mock-table")
      .querySelectorAll("tbody tr td:first-child");
    expect(tableRowsAsc[0]).toHaveTextContent("test.user1");
    expect(tableRowsAsc[1]).toHaveTextContent("test.user2");
    expect(tableRowsAsc[2]).toHaveTextContent("test.user3");

    // Click again to sort descending
    fireEvent.click(ldapHeader);
    const tableRowsDesc = screen
      .getByTestId("mock-table")
      .querySelectorAll("tbody tr td:first-child");
    expect(tableRowsDesc[0]).toHaveTextContent("test.user3");
    expect(tableRowsDesc[1]).toHaveTextContent("test.user2");
    expect(tableRowsDesc[2]).toHaveTextContent("test.user1");
  });

  it("renders with correct initial state and default values", () => {
    getSummary.mockResolvedValue({ data: mockSummaryData });

    render(<Dashboard />);

    expect(DateRangePicker).toHaveBeenCalledWith(
      expect.objectContaining({
        defaultStartDate: DEFAULT_START,
        defaultEndDate: DEFAULT_END,
        today: DEFAULT_END,
        onChange: expect.any(Function),
      }),
      undefined,
    );

    expect(screen.getByLabelText(Group.Interns)).toBeChecked();
    expect(screen.getByLabelText(Group.Employees)).toBeChecked();
    expect(screen.getByLabelText(Group.Volunteers)).not.toBeChecked();
    expect(
      screen.getByLabelText("Include Terminated Members"),
    ).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Search" })).toBeInTheDocument();
  });

  it("updates group selection when checkboxes are clicked", () => {
    render(<Dashboard />);

    const internsCheckbox = screen.getByLabelText(Group.Interns);
    const employeesCheckbox = screen.getByLabelText(Group.Employees);
    const volunteersCheckbox = screen.getByLabelText(Group.Volunteers);

    fireEvent.click(internsCheckbox);
    fireEvent.click(employeesCheckbox);
    fireEvent.click(volunteersCheckbox);

    expect(internsCheckbox).not.toBeChecked();
    expect(employeesCheckbox).not.toBeChecked();
    expect(volunteersCheckbox).toBeChecked();
  });

  it("toggles 'Include Terminated Members' checkbox on click", () => {
    render(<Dashboard />);
    const terminatedCheckbox = screen.getByLabelText(
      "Include Terminated Members",
    );

    fireEvent.click(terminatedCheckbox);
    expect(terminatedCheckbox).toBeChecked();

    fireEvent.click(terminatedCheckbox);
    expect(terminatedCheckbox).not.toBeChecked();
  });

  it("calls search handler with default filter state when search button is clicked", () => {
    render(<Dashboard />);

    const searchButton = screen.getByRole("button", { name: "Search" });
    fireEvent.click(searchButton);

    expect(getSummary).toHaveBeenCalled();
  });

  it("updates date range via DateRangePicker and calls search with updated dates", () => {
    getSummary.mockResolvedValue({ data: "mocked data" });

    render(<Dashboard />);

    const startDateInput = screen.getByTestId("start-date-input");
    const endDateInput = screen.getByTestId("end-date-input");
    const searchButton = screen.getByRole("button", { name: "Search" });

    const newStartDate = "2023-12-01";
    const newEndDate = "2023-12-31";

    fireEvent.change(startDateInput, { target: { value: newStartDate } });
    fireEvent.change(endDateInput, { target: { value: newEndDate } });
    fireEvent.click(searchButton);

    expect(getSummary).toHaveBeenCalledWith({
      startDate: newStartDate,
      endDate: newEndDate,
      groups: [Group.Interns, Group.Employees],
      includeTerminated: false,
      timeZone: "Asia/Shanghai",
    });
  });

  it("calls search handler with updated filter state after user interaction", () => {
    getSummary.mockResolvedValue({ data: "mocked data" });

    render(<Dashboard />);

    fireEvent.click(screen.getByLabelText(Group.Volunteers));
    fireEvent.click(screen.getByLabelText("Include Terminated Members"));

    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(getSummary).toHaveBeenCalledWith({
      startDate: DEFAULT_START,
      endDate: DEFAULT_END,
      groups: [Group.Interns, Group.Employees, Group.Volunteers],
      includeTerminated: true,
      timeZone: "Asia/Shanghai",
    });
  });

  it("fetches summary data on initial render with default filters", async () => {
    getSummary.mockResolvedValue({ data: "mocked data" });
    render(<Dashboard />);

    expect(getSummary).toHaveBeenCalledWith(
      expect.objectContaining({
        startDate: DEFAULT_START,
        endDate: DEFAULT_END,
        groups: [Group.Interns, Group.Employees],
        includeTerminated: false,
        timeZone: "Asia/Shanghai",
      }),
    );
  });

  it("shows an error when no any groups are selected", async () => {
    render(<Dashboard />);

    const checkboxes = screen.getAllByRole("checkbox");

    checkboxes.forEach((checkbox) => {
      if (checkbox.checked) {
        fireEvent.click(checkbox);
      }
    });

    const searchButton = screen.getByRole("button", { name: /search/i });
    await fireEvent.click(searchButton);

    await vi.waitFor(() => {
      expect(screen.getByText(/Groups are required/i)).toBeInTheDocument();
    });
  });

  it("removes error message when a group is selected", async () => {
    render(<Dashboard />);

    const checkboxes = screen.getAllByRole("checkbox");
    checkboxes.forEach((checkbox) => {
      if (checkbox.checked) {
        fireEvent.click(checkbox);
      }
    });

    const groupCheckbox = screen.getByLabelText(/interns/i);
    await fireEvent.click(groupCheckbox);

    await vi.waitFor(() => {
      expect(
        screen.queryByText(/Groups are required/i),
      ).not.toBeInTheDocument();
    });
  });

  it("allows searching when at least one required group is selected", async () => {
    getSummary.mockResolvedValue({ data: mockSummaryData });

    render(<Dashboard />);

    const checkboxes = screen.getAllByRole("checkbox");

    checkboxes.forEach((checkbox) => {
      if (checkbox.checked) {
        fireEvent.click(checkbox);
      }
    });

    const internsCheckbox = screen.getByLabelText(/interns/i);
    await fireEvent.click(internsCheckbox);

    const searchButton = screen.getByRole("button", { name: /search/i });
    await fireEvent.click(searchButton);

    expect(getSummary).toHaveBeenCalledWith({
      startDate: expect.any(String),
      endDate: expect.any(String),
      groups: expect.arrayContaining(["interns"]),
      includeTerminated: false,
      timeZone: "Asia/Shanghai",
    });

    await vi.waitFor(() => {
      expect(screen.getByText("test.user1")).toBeInTheDocument();
      expect(screen.getByText("test.user2")).toBeInTheDocument();
      expect(screen.getByText("test.user3")).toBeInTheDocument();
    });
  });

  it("correctly sums and displays floating-point meeting hours", async () => {
    const mockDecimalSummaryData = [
      {
        ldap: "test.user1",
        task_done: 1,
        cl_merged: 1,
        loc_merged: 1,
        meeting_hours: 0.65,
        chat_count: 1,
      },
      {
        ldap: "test.user2",
        task_done: 1,
        cl_merged: 1,
        loc_merged: 1,
        meeting_hours: 0.71,
        chat_count: 1,
      },
      {
        ldap: "test.user3",
        task_done: 1,
        cl_merged: 1,
        loc_merged: 1,
        meeting_hours: 0.82,
        chat_count: 1,
      },
    ];

    getSummary.mockResolvedValue({ data: mockDecimalSummaryData });

    render(<Dashboard />);

    await vi.waitFor(() => {
      const meetingHoursCard = screen.getByTestId("card-Meeting-Hours");

      expect(meetingHoursCard).toHaveTextContent("2.18");
      expect(meetingHoursCard).not.toHaveTextContent("2.17999");
    });
  });
});
