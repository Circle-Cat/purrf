import {
  act,
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";

import TaskReportTable from "@/pages/DataSearch/components/TaskReportTable";
import { getTaskDetails, getTaskBrief } from "@/api/dataSearchApi";

vi.mock("@/api/dataSearchApi", () => ({
  getTaskDetails: vi.fn(),
  getTaskBrief: vi.fn(),
}));

const mockTaskReportProps = {
  searchParams: {
    startDate: "2025-09-01",
    endDate: "2025-09-10",
    timeZone: "Asia/Shanghai",
    projectIds: ["PROJ1", "PROJ2"],
    statusList: ["todo", "done", "in_progress"],
    ldaps: ["user1", "user2"],
  },
  ldapsAndDisplayNames: {
    user1: "Test User 1",
  },
};

const mockTaskReportPropsDoneOnly = {
  searchParams: {
    startDate: "2025-09-01",
    endDate: "2025-09-10",
    timeZone: "Asia/Shanghai",
    projectIds: ["PROJ1", "PROJ2"],
    statusList: ["done"],
    ldaps: ["user1", "user2"],
  },
  ldapsAndDisplayNames: {
    user1: "Test User 1",
  },
};

const mockSummaryData = {
  user1: {
    todo: ["JIRA-101"],
    in_progress: ["JIRA-102"],
    done: ["JIRA-103"],
    done_story_points_total: 5,
  },
  user2: {
    todo: [],
    in_progress: [],
    done: [],
    done_story_points_total: 0,
  },
  time_range: {},
};

const mockDetailedTasks = [
  {
    issue_key: "JIRA-101",
    issue_title: "This is a to-do task",
    story_point: 3,
    finish_date: null,
  },
  {
    issue_key: "JIRA-102",
    issue_title: "This is an in-progress task",
    story_point: 8,
    finish_date: null,
  },
  {
    issue_key: "JIRA-103",
    issue_title: "This is a done task",
    story_point: 5,
    finish_date: "20240726",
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

describe("TaskReportTable", () => {
  beforeEach(() => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    getTaskBrief.mockResolvedValue({ data: mockSummaryData });

    getTaskDetails.mockImplementation(({ issueIds }) => {
      const filteredTasks = mockDetailedTasks.filter((task) =>
        issueIds.includes(task.issue_key),
      );
      return Promise.resolve({ data: filteredTasks });
    });
  });

  afterEach(() => {
    vi.clearAllMocks();
    console.error.mockRestore();
  });

  it("keeps the newer search's answer when an older one arrives last", async () => {
    const older = deferred();
    const newer = deferred();
    getTaskBrief
      .mockReturnValueOnce(older.promise)
      .mockReturnValueOnce(newer.promise);
    const props = (endDate) => ({
      ...mockTaskReportProps,
      searchParams: { ...mockTaskReportProps.searchParams, endDate },
    });

    const { rerender } = render(
      <TaskReportTable taskReportProps={props("2025-09-09")} />,
    );
    rerender(<TaskReportTable taskReportProps={props("2025-09-10")} />);
    await act(async () => {
      newer.resolve({ data: mockSummaryData });
    });
    await act(async () => {
      older.resolve({ data: {} });
    });

    expect(await screen.findByText("user2")).toBeInTheDocument();
  });

  it('should render "N/A" when taskReportProps.searchParams is null', () => {
    render(
      <TaskReportTable
        taskReportProps={{ searchParams: null, ldapsAndDisplayNames: {} }}
      />,
    );
    expect(screen.getByText("N/A")).toBeInTheDocument();
    expect(getTaskBrief).not.toHaveBeenCalled();
  });

  it("should render nothing if the API returns empty summary data", async () => {
    getTaskBrief.mockResolvedValueOnce({ data: {} });
    const { container } = render(
      <TaskReportTable taskReportProps={mockTaskReportProps} />,
    );

    await waitFor(() => {
      expect(getTaskBrief).toHaveBeenCalledWith(
        mockTaskReportProps.searchParams,
      );
    });

    expect(
      container.querySelector('[data-testid="tasks-table-container"]'),
    ).toBeInTheDocument();
    expect(
      container.querySelector('[data-testid="tasks-table-container"]'),
    ).toBeEmptyDOMElement();
  });

  it("should render user tables with correct names and initial status data", async () => {
    render(<TaskReportTable taskReportProps={mockTaskReportProps} />);

    await waitFor(() => {
      expect(screen.getByText("user1 (Test User 1)")).toBeInTheDocument();
      expect(screen.getByText("user2")).toBeInTheDocument();
    });

    const user1Table = screen
      .getByText("user1 (Test User 1)")
      .closest('[data-testid="user-table"]');
    const user2Table = screen
      .getByText("user2")
      .closest('[data-testid="user-table"]');

    expect(user1Table).toBeInTheDocument();
    expect(user2Table).toBeInTheDocument();

    const user1Scope = within(user1Table);

    const todoRowUser1 = user1Scope.getByText("To Do").closest("tr");
    expect(todoRowUser1).toHaveTextContent("To Do");
    expect(todoRowUser1).toHaveTextContent("1");
    expect(todoRowUser1).toHaveTextContent("-");

    const inProgressRowUser1 = user1Scope
      .getByText("In Progress")
      .closest("tr");
    expect(inProgressRowUser1).toHaveTextContent("In Progress");
    expect(inProgressRowUser1).toHaveTextContent("1");
    expect(inProgressRowUser1).toHaveTextContent("-");

    const doneRowUser1 = user1Scope.getByText("Done").closest("tr");
    expect(doneRowUser1).toHaveTextContent("Done");
    expect(doneRowUser1).toHaveTextContent("1");
    expect(doneRowUser1).toHaveTextContent("5.0");

    const user2Scope = within(user2Table);

    const todoRowUser2 = user2Scope.getByText("To Do").closest("tr");
    expect(todoRowUser2).toHaveTextContent("To Do");
    expect(todoRowUser2).toHaveTextContent("0");
    expect(todoRowUser2).toHaveTextContent("-");

    const inProgressRowUser2 = user2Scope
      .getByText("In Progress")
      .closest("tr");
    expect(inProgressRowUser2).toHaveTextContent("In Progress");
    expect(inProgressRowUser2).toHaveTextContent("0");
    expect(inProgressRowUser2).toHaveTextContent("-");

    const doneRowUser2 = user2Scope.getByText("Done").closest("tr");
    expect(doneRowUser2).toHaveTextContent("Done");
    expect(doneRowUser2).toHaveTextContent("0");
    expect(doneRowUser2).toHaveTextContent("0.0");
  });

  it("should render user tables with correct names and only 'Done' status data", async () => {
    render(<TaskReportTable taskReportProps={mockTaskReportPropsDoneOnly} />);

    await waitFor(() => {
      expect(screen.getByText("user1 (Test User 1)")).toBeInTheDocument();
      expect(screen.getByText("user2")).toBeInTheDocument();
    });

    const user1Table = screen
      .getByText("user1 (Test User 1)")
      .closest('[data-testid="user-table"]');
    const user2Table = screen
      .getByText("user2")
      .closest('[data-testid="user-table"]');

    const user1Scope = within(user1Table);
    const user2Scope = within(user2Table);

    const doneRowUser1 = user1Scope.getByText("Done").closest("tr");
    expect(doneRowUser1).toHaveTextContent("Done");
    expect(doneRowUser1).toHaveTextContent("1");
    expect(doneRowUser1).toHaveTextContent("5.0");

    expect(user1Scope.queryByText("To Do")).not.toBeInTheDocument();
    expect(user1Scope.queryByText("In Progress")).not.toBeInTheDocument();

    const doneRowUser2 = user2Scope.getByText("Done").closest("tr");
    expect(doneRowUser2).toHaveTextContent("Done");
    expect(doneRowUser2).toHaveTextContent("0");
    expect(doneRowUser2).toHaveTextContent("0.0");

    expect(user2Scope.queryByText("To Do")).not.toBeInTheDocument();
    expect(user2Scope.queryByText("In Progress")).not.toBeInTheDocument();
  });

  it("should not fetch details for a status with zero issues", async () => {
    render(<TaskReportTable taskReportProps={mockTaskReportProps} />);

    await waitFor(() => {
      expect(screen.getByText("user2")).toBeInTheDocument();
    });

    const user2Table = screen
      .getByText("user2")
      .closest('[data-testid="user-table"]');
    const user2Scope = within(user2Table);

    const todoRowUser2 = user2Scope.getByText("To Do").closest("tr");
    expect(todoRowUser2).toBeInTheDocument();
    expect(todoRowUser2).toHaveTextContent("0");

    fireEvent.click(todoRowUser2);

    expect(getTaskDetails).not.toHaveBeenCalled();

    await waitFor(() => {
      expect(user2Scope.getByText("N/A")).toBeInTheDocument();
    });
  });

  it("should fetch and display task details when a status row is clicked", async () => {
    render(<TaskReportTable taskReportProps={mockTaskReportProps} />);

    await waitFor(() => {
      expect(screen.getByText("user1 (Test User 1)")).toBeInTheDocument();
    });

    const user1Table = screen
      .getByText("user1 (Test User 1)")
      .closest('[data-testid="user-table"]');
    const user1Scope = within(user1Table);

    const todoRowUser1 = user1Scope.getByText("To Do").closest("tr");
    fireEvent.click(todoRowUser1);

    await waitFor(() => {
      expect(getTaskDetails).toHaveBeenCalledWith({
        issueIds: ["JIRA-101"],
      });
      expect(user1Scope.getByText("JIRA-101")).toBeInTheDocument();
      expect(user1Scope.getByText("This is a to-do task")).toBeInTheDocument();
      expect(user1Scope.getByText("3")).toBeInTheDocument();
      expect(user1Scope.getAllByText("-")[0]).toBeInTheDocument();
    });

    fireEvent.click(todoRowUser1);
    expect(user1Scope.queryByText("JIRA-101")).not.toBeInTheDocument();

    fireEvent.click(todoRowUser1);
    await waitFor(() => {
      expect(user1Scope.getByText("JIRA-101")).toBeInTheDocument();
    });

    expect(getTaskDetails).toHaveBeenCalledTimes(1);
  });

  it("should show the API's counts, which can exceed the issues listed", async () => {
    getTaskBrief.mockResolvedValue({
      data: {
        user1: {
          todo: [],
          in_progress: [],
          done: ["JIRA-103"],
          done_count: 9,
          in_progress_count: 0,
          todo_count: 0,
          done_story_points_total: 5,
        },
        // Older weeks whole from 00:00 UTC, the rest to the end of the
        // last day picked in Shanghai.
        time_range: {
          start_dt: "2025-09-01T00:00:00+00:00",
          end_dt: "2025-09-10T23:59:59.999999+08:00",
          whole_weeks: true,
        },
      },
    });
    render(<TaskReportTable taskReportProps={mockTaskReportPropsDoneOnly} />);

    const doneRow = (await screen.findByText("Done")).closest("tr");
    expect(within(doneRow).getByText("9")).toBeInTheDocument();
    expect(within(doneRow).getByText("(1 listed)")).toBeInTheDocument();
    expect(screen.getByTestId("tasks-weeks-note")).toHaveTextContent(
      "Done counts and story points cover Sep 1, 2025 08:00 – Sep 11, 2025 00:00 (Asia/Shanghai), where some weeks can only be counted whole and their issues are not listed.",
    );
  });

  it("should say nothing about weeks or listing when the counts match the days and lists", async () => {
    getTaskBrief.mockResolvedValue({
      data: {
        user1: {
          todo: [],
          in_progress: [],
          done: ["JIRA-103"],
          done_count: 1,
          in_progress_count: 0,
          todo_count: 0,
          done_story_points_total: 5,
        },
        time_range: {
          start_dt: "2025-09-01T00:00:00+08:00",
          end_dt: "2025-09-10T23:59:59.999999+08:00",
          whole_weeks: false,
        },
      },
    });
    render(<TaskReportTable taskReportProps={mockTaskReportPropsDoneOnly} />);

    const doneRow = (await screen.findByText("Done")).closest("tr");
    expect(within(doneRow).getByText("1")).toBeInTheDocument();
    expect(within(doneRow).queryByText(/listed/)).not.toBeInTheDocument();
    expect(screen.queryByTestId("tasks-weeks-note")).not.toBeInTheDocument();
  });

  it("should list a Linear issue with its link and no story points", async () => {
    getTaskBrief.mockResolvedValue({
      data: {
        user1: {
          todo: [],
          in_progress: [],
          done: ["CIR-7"],
          done_count: 1,
          in_progress_count: 0,
          todo_count: 0,
          done_story_points_total: 0,
        },
        time_range: {},
      },
    });
    getTaskDetails.mockResolvedValue({
      data: [
        {
          issue_id: "CIR-7",
          issue_key: "CIR-7",
          issue_title: "A Linear task",
          story_point: null,
          finish_date: "20261130",
          url: "https://linear.app/circlecat/issue/CIR-7",
          source: "linear",
        },
      ],
    });
    render(<TaskReportTable taskReportProps={mockTaskReportPropsDoneOnly} />);

    fireEvent.click((await screen.findByText("Done")).closest("tr"));

    const link = await screen.findByRole("link", { name: "CIR-7" });
    expect(link).toHaveAttribute(
      "href",
      "https://linear.app/circlecat/issue/CIR-7",
    );
    expect(link).toHaveAttribute("target", "_blank");
    const row = link.closest("tr");
    expect(within(row).getByText("-")).toBeInTheDocument();
    expect(within(row).getByText("2026/11/30")).toBeInTheDocument();
  });

  it("should show the id of an issue no longer stored, and no non-https link", async () => {
    getTaskBrief.mockResolvedValue({
      data: {
        user1: {
          todo: [],
          in_progress: [],
          done: ["CIR-5", "CIR-6"],
          done_count: 2,
          in_progress_count: 0,
          todo_count: 0,
          done_story_points_total: 0,
        },
        time_range: {},
      },
    });
    getTaskDetails.mockResolvedValue({
      data: [
        { issue_id: "CIR-5" },
        {
          issue_id: "CIR-6",
          issue_key: "CIR-6",
          issue_title: "Odd link",
          url: "javascript:alert(1)",
        },
      ],
    });
    render(<TaskReportTable taskReportProps={mockTaskReportPropsDoneOnly} />);

    fireEvent.click((await screen.findByText("Done")).closest("tr"));

    expect(await screen.findByText("CIR-5")).toBeInTheDocument();
    expect(screen.getByText("CIR-6")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("should handle API errors gracefully when fetching task details", async () => {
    getTaskDetails.mockRejectedValueOnce(new Error("API Error"));

    render(<TaskReportTable taskReportProps={mockTaskReportProps} />);

    await waitFor(() => {
      expect(screen.getByText("user1 (Test User 1)")).toBeInTheDocument();
    });

    const user1Table = screen
      .getByText("user1 (Test User 1)")
      .closest('[data-testid="user-table"]');
    const user1Scope = within(user1Table);

    const todoRowUser1 = user1Scope.getByText("To Do").closest("tr");
    fireEvent.click(todoRowUser1);

    await waitFor(() => {
      expect(console.error).toHaveBeenCalledWith(
        "Failed to fetch task details:",
        expect.any(Error),
      );
    });

    expect(await user1Scope.findByText("N/A")).toBeInTheDocument();
  });

  it("should format and display the finish date correctly", async () => {
    render(<TaskReportTable taskReportProps={mockTaskReportProps} />);

    await waitFor(() => {
      expect(screen.getByText("user1 (Test User 1)")).toBeInTheDocument();
    });

    const user1Table = screen
      .getByText("user1 (Test User 1)")
      .closest('[data-testid="user-table"]');
    const user1Scope = within(user1Table);

    const doneRowUser1 = user1Scope.getByText("Done").closest("tr");
    fireEvent.click(doneRowUser1);

    await waitFor(() => {
      expect(getTaskDetails).toHaveBeenCalledWith({
        issueIds: ["JIRA-103"],
      });
      const dateCell = user1Scope.getByText("2024/07/26");
      expect(dateCell).toBeInTheDocument();
    });
  });
});
