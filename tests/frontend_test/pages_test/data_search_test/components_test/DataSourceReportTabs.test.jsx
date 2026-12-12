import { vi, describe, it, expect, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  cleanup,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import DataSourceReportTabs from "@/pages/DataSearch/components/DataSourceReportTabs";
import { DataSourceNames, ChatProvider, TaskStatus } from "@/constants/Groups"; // Ensure these paths are correct in your project
import { CalendarReportTable } from "@/pages/DataSearch/components/CalendarReportTable";
import { ChatReportTable } from "@/pages/DataSearch/components/ChatReportTable";
import TaskReportTable from "@/pages/DataSearch/components/TaskReportTable";
import CodeReportTable from "@/pages/DataSearch/components/CodeReportTable";

// Mock the child report components
// We use vi.fn() to allow checking calls and props later.
vi.mock("@/pages/DataSearch/components/CalendarReportTable", () => ({
  CalendarReportTable: vi.fn((props) => (
    <div data-testid="CalendarReportTable-mock">
      {JSON.stringify(props, null, 2)}
    </div>
  )),
}));

vi.mock("@/pages/DataSearch/components/ChatReportTable", () => ({
  ChatReportTable: vi.fn((props) => (
    <div data-testid="ChatReportTable-mock">
      {JSON.stringify(props, null, 2)}
    </div>
  )),
}));

vi.mock("@/pages/DataSearch/components/TaskReportTable", () => ({
  default: vi.fn((props) => (
    <div data-testid="TaskReportTable-mock">
      {JSON.stringify(props, null, 2)}
    </div>
  )),
}));

vi.mock("@/pages/DataSearch/components/CodeReportTable", () => ({
  default: vi.fn((props) => (
    <div data-testid="CodeReportTable-mock">
      {JSON.stringify(props, null, 2)}
    </div>
  )),
}));

describe("DataSourceReportTabs Component", () => {
  // Common search parameters for testing
  const commonSearchParams = {
    ldaps: ["ldap1", "ldap2"],
    startDate: "2023-01-01",
    endDate: "2023-01-31",
    timeZone: "Asia/Shanghai",
  };

  beforeEach(() => {
    // Clear all mock calls before each test
    vi.clearAllMocks();
  });

  afterEach(() => {
    // Clean up the DOM after each test run
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("treats a range ending on today in the zone searched in as still open", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    // 19:00 on Mar 10 in Los Angeles, already Mar 11 in the runner's UTC.
    vi.setSystemTime(new Date("2026-03-11T02:00:00Z"));

    render(
      <DataSourceReportTabs
        committedSearchParams={{
          ...commonSearchParams,
          endDate: "2026-03-10",
          timeZone: "America/Los_Angeles",
          selectedDataSources: { [DataSourceNames.TASKS]: ["jira-project-1"] },
        }}
      />,
    );

    await waitFor(() => expect(TaskReportTable).toHaveBeenCalled());
    const props = TaskReportTable.mock.calls.at(-1)[0];
    expect(props.taskReportProps.searchParams.statusList).toEqual([
      TaskStatus.DONE,
      TaskStatus.IN_PROGRESS,
      TaskStatus.TODO,
    ]);
    expect(props.taskReportProps.searchParams.timeZone).toBe(
      "America/Los_Angeles",
    );
  });

  it("treats a range ending before today in the zone searched in as past", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    // 04:00 on Mar 11 in Shanghai, still Mar 10 in the runner's UTC.
    vi.setSystemTime(new Date("2026-03-10T20:00:00Z"));

    render(
      <DataSourceReportTabs
        committedSearchParams={{
          ...commonSearchParams,
          endDate: "2026-03-10",
          selectedDataSources: { [DataSourceNames.TASKS]: ["jira-project-1"] },
        }}
      />,
    );

    await waitFor(() => expect(TaskReportTable).toHaveBeenCalled());
    const props = TaskReportTable.mock.calls.at(-1)[0];
    expect(props.taskReportProps.searchParams.statusList).toEqual([
      TaskStatus.DONE,
    ]);
  });

  it("renders no report until the search has a zone", () => {
    render(
      <DataSourceReportTabs
        committedSearchParams={{
          ...commonSearchParams,
          timeZone: null,
          selectedDataSources: {
            [DataSourceNames.TASKS]: ["jira-project-1"],
            [DataSourceNames.CALENDAR]: ["calendar-id-1"],
          },
        }}
      />,
    );

    expect(
      screen.queryByRole("tab", { name: DataSourceNames.TASKS }),
    ).not.toBeInTheDocument();
    expect(TaskReportTable).not.toHaveBeenCalled();
    expect(CalendarReportTable).not.toHaveBeenCalled();
  });

  it("should not render tabs (no committedSearchParams)", () => {
    render(<DataSourceReportTabs committedSearchParams={null} />);

    // No report tabs should be rendered
    expect(
      screen.queryByRole("tab", { name: DataSourceNames.CHAT }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("tab", { name: DataSourceNames.TASKS }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("tab", { name: DataSourceNames.CALENDAR }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("tab", { name: DataSourceNames.CODE }),
    ).not.toBeInTheDocument();

    // No report tables should be rendered
    expect(
      screen.queryByTestId("ChatReportTable-mock"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("TaskReportTable-mock"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("CalendarReportTable-mock"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("CodeReportTable-mock"),
    ).not.toBeInTheDocument();
  });

  it("should not render any report table if essential commonParams are missing", async () => {
    const committedSearchParamsMissingLdaps = {
      ldaps: [], // Missing ldaps
      startDate: "2023-01-01",
      endDate: "2023-01-31",
      timeZone: "Asia/Shanghai",
      selectedDataSources: {
        [DataSourceNames.CHAT]: [
          { provider: ChatProvider.Google, id: "g1", name: "G1" },
        ],
      },
    };

    render(
      <DataSourceReportTabs
        committedSearchParams={committedSearchParamsMissingLdaps}
      />,
    );

    expect(
      screen.queryByRole("tab", { name: DataSourceNames.CHAT }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("ChatReportTable-mock"),
    ).not.toBeInTheDocument();

    cleanup();

    const committedSearchParamsMissingStartDate = {
      ldaps: ["ldap1"],
      startDate: "", // Missing startDate
      endDate: "2023-01-31",
      timeZone: "Asia/Shanghai",
      selectedDataSources: {
        [DataSourceNames.TASKS]: ["j1"],
      },
    };

    render(
      <DataSourceReportTabs
        committedSearchParams={committedSearchParamsMissingStartDate}
      />,
    );

    expect(
      screen.queryByRole("tab", { name: DataSourceNames.TASKS }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("TaskReportTable-mock"),
    ).not.toBeInTheDocument();
  });

  it("should render tabs and activate Chat when all sources are selected", async () => {
    const committedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.CHAT]: [
          {
            provider: ChatProvider.Google,
            id: "google-space-1",
            name: "Google Space 1",
          },
        ],
        [DataSourceNames.TASKS]: ["jira-project-1"],
        [DataSourceNames.CALENDAR]: ["calendar-id-1"],
        [DataSourceNames.CODE]: {
          projectList: ["mock/project-name"],
          includeAllProjects: false,
        },
      },
    };

    render(
      <DataSourceReportTabs committedSearchParams={committedSearchParams} />,
    );

    // All tabs should be enabled
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).not.toBeDisabled();
    expect(
      screen.getByRole("tab", { name: DataSourceNames.TASKS }),
    ).not.toBeDisabled();
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CALENDAR }),
    ).not.toBeDisabled();
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CODE }),
    ).not.toBeDisabled();

    // Chat tab should be active by default
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).toHaveAttribute("aria-selected", "true");

    // ChatReportTable should be rendered with correct props
    await waitFor(() => {
      expect(ChatReportTable).toHaveBeenCalledTimes(1);
      const props = ChatReportTable.mock.calls[0][0];
      expect(props.chatReportProps.searchParams).toEqual({
        ...commonSearchParams,
        chatProviderList: [
          {
            provider: ChatProvider.Google,
            googleChatSpaceIds: ["google-space-1"],
          },
        ],
      });
      expect(props.chatReportProps.googleChatSpaceMap).toEqual({
        "google-space-1": "Google Space 1",
      });
      expect(props.chatReportProps.microsoftChatSpaceName).toBe("");
    });

    // Other report tables should not be rendered
    expect(
      screen.queryByTestId("TaskReportTable-mock"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("CalendarReportTable-mock"),
    ).not.toBeInTheDocument();
  });

  it("should switch to Tasks tab when Chat is clicked and render TaskReportTable", async () => {
    const committedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.CHAT]: [
          {
            provider: ChatProvider.Google,
            id: "google-space-1",
            name: "Google Space 1",
          },
        ],
        [DataSourceNames.TASKS]: ["jira-project-1"],
        [DataSourceNames.CALENDAR]: ["calendar-id-1"],
      },
    };

    render(
      <DataSourceReportTabs committedSearchParams={committedSearchParams} />,
    );

    // Initially Chat is active
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).toHaveAttribute("aria-selected", "true");
    await waitFor(() => {
      expect(ChatReportTable).toHaveBeenCalledTimes(1);
    });

    // Click on Tasks tab
    await userEvent.click(
      screen.getByRole("tab", { name: DataSourceNames.TASKS }),
    );

    // Tasks tab should become active
    expect(
      screen.getByRole("tab", { name: DataSourceNames.TASKS }),
    ).toHaveAttribute("aria-selected", "true");
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).toHaveAttribute("aria-selected", "false");

    // TaskReportTable should be rendered with correct props
    await waitFor(() => {
      expect(TaskReportTable).toHaveBeenCalledTimes(1);
      const props = TaskReportTable.mock.calls[0][0];
      expect(props.taskReportProps.searchParams).toEqual({
        ...commonSearchParams,
        projectIds: ["jira-project-1"],
        statusList: [TaskStatus.DONE],
      });
    });

    // ChatReportTable should not be in the document
    expect(
      screen.queryByTestId("ChatReportTable-mock"),
    ).not.toBeInTheDocument();
  });

  it("should switch to Calendar tab when Calendar is clicked and render CalendarReportTable", async () => {
    const committedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.CHAT]: [
          {
            provider: ChatProvider.Google,
            id: "google-space-1",
            name: "Google Space 1",
          },
        ],
        [DataSourceNames.TASKS]: ["jira-project-1"],
        [DataSourceNames.CALENDAR]: ["calendar-id-1"],
      },
    };

    render(
      <DataSourceReportTabs committedSearchParams={committedSearchParams} />,
    );

    // Initially Chat is active
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).toHaveAttribute("aria-selected", "true");
    await waitFor(() => {
      expect(ChatReportTable).toHaveBeenCalledTimes(1);
    });

    // Click on Calendar tab
    await userEvent.click(
      screen.getByRole("tab", { name: DataSourceNames.CALENDAR }),
    );

    // Calendar tab should become active
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CALENDAR }),
    ).toHaveAttribute("aria-selected", "true");
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).toHaveAttribute("aria-selected", "false");

    // CalendarReportTable should be rendered with correct props
    await waitFor(() => {
      expect(CalendarReportTable).toHaveBeenCalledTimes(1);
      const props = CalendarReportTable.mock.calls[0][0];
      expect(props.googleCalendarReportProps.searchParams).toEqual({
        ...commonSearchParams,
        calendarIds: ["calendar-id-1"],
      });
    });

    // ChatReportTable should not be in the document
    expect(
      screen.queryByTestId("ChatReportTable-mock"),
    ).not.toBeInTheDocument();
  });

  it("passes the chosen repositories to CodeReportTable, or none when all are chosen", async () => {
    const codeSearchParams = (codeConfig) => ({
      ...commonSearchParams,
      selectedDataSources: { [DataSourceNames.CODE]: codeConfig },
    });

    render(
      <DataSourceReportTabs
        committedSearchParams={codeSearchParams({
          projectList: ["circlecat/purrf", "purrf/backend"],
          includeAllProjects: false,
        })}
      />,
    );

    expect(
      screen.getByRole("tab", { name: DataSourceNames.CODE }),
    ).toHaveAttribute("aria-selected", "true");
    await waitFor(() => expect(CodeReportTable).toHaveBeenCalled());
    expect(CodeReportTable.mock.calls.at(-1)[0]).toEqual({
      codeReportProps: {
        searchParams: {
          ...commonSearchParams,
          repos: ["circlecat/purrf", "purrf/backend"],
        },
      },
    });

    cleanup();
    vi.clearAllMocks();

    render(
      <DataSourceReportTabs
        committedSearchParams={codeSearchParams({
          projectList: ["circlecat/purrf", "purrf/backend"],
          includeAllProjects: true,
        })}
      />,
    );

    await waitFor(() => expect(CodeReportTable).toHaveBeenCalled());
    const allReposParams =
      CodeReportTable.mock.calls.at(-1)[0].codeReportProps.searchParams;
    expect(allReposParams).toEqual(commonSearchParams);
    expect(allReposParams.repos).toBeUndefined();
  });

  it("should disable a tab if its data source is not selected", async () => {
    const committedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.CHAT]: [
          {
            provider: ChatProvider.Google,
            id: "google-space-1",
            name: "Google Space 1",
          },
        ],
        // TASKS is missing, CALENDAR is present
        [DataSourceNames.CALENDAR]: ["calendar-id-1"],
      },
    };

    render(
      <DataSourceReportTabs committedSearchParams={committedSearchParams} />,
    );

    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).not.toBeDisabled();
    expect(
      screen.getByRole("tab", { name: DataSourceNames.TASKS }),
    ).toBeDisabled();
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CALENDAR }),
    ).not.toBeDisabled();

    // Attempting to click a disabled tab should not change the active tab
    fireEvent.click(screen.getByRole("tab", { name: DataSourceNames.TASKS }));
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).toHaveAttribute("aria-selected", "true"); // Still active
  });

  it("should switch active tab if current active tab becomes invalid due to committedSearchParams change", async () => {
    const initialSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.CHAT]: [
          {
            provider: ChatProvider.Google,
            id: "google-space-1",
            name: "Google Space 1",
          },
        ],
        [DataSourceNames.TASKS]: ["jira-project-1"],
      },
    };

    const { rerender } = render(
      <DataSourceReportTabs committedSearchParams={initialSearchParams} />,
    );

    // Initially, Chat is active
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).toHaveAttribute("aria-selected", "true");
    await waitFor(() => {
      expect(ChatReportTable).toHaveBeenCalledTimes(1);
    });

    // Update committedSearchParams: Chat is no longer selected, Tasks is still selected
    const updatedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.TASKS]: ["jira-project-1"],
        [DataSourceNames.CALENDAR]: ["calendar-id-1"],
      },
    };

    rerender(
      <DataSourceReportTabs committedSearchParams={updatedSearchParams} />,
    );

    // Expect Tasks to become active because Chat is no longer valid and Tasks is the first valid one.
    await waitFor(() => {
      expect(
        screen.getByRole("tab", { name: DataSourceNames.TASKS }),
      ).toHaveAttribute("aria-selected", "true");
      expect(
        screen.getByRole("tab", { name: DataSourceNames.CHAT }),
      ).toHaveAttribute("aria-selected", "false");
      expect(TaskReportTable).toHaveBeenCalledTimes(1); // Tasks table should now be rendered
      expect(ChatReportTable).toHaveBeenCalledTimes(1); // Chat table was called once initially, should not be called again
    });
  });

  it("should default to the first tab (Chat) if no data sources are valid", async () => {
    const initialSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.TASKS]: ["jira-project-1"],
      },
    };

    const { rerender } = render(
      <DataSourceReportTabs committedSearchParams={initialSearchParams} />,
    );

    // Initially, Tasks will be active (as it's the first valid one if Chat is not provided or invalid)
    // Let's explicitly activate Tasks first to test the scenario
    fireEvent.click(screen.getByRole("tab", { name: DataSourceNames.TASKS }));
    await waitFor(() => {
      expect(
        screen.getByRole("tab", { name: DataSourceNames.TASKS }),
      ).toHaveAttribute("aria-selected", "true");
      expect(TaskReportTable).toHaveBeenCalledTimes(1);
    });
    vi.clearAllMocks(); // Clear calls before the next rerender

    // Update committedSearchParams: no data sources are selected
    const updatedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.CHAT]: [],
        [DataSourceNames.TASKS]: [],
        [DataSourceNames.CALENDAR]: [],
      },
    };

    rerender(
      <DataSourceReportTabs committedSearchParams={updatedSearchParams} />,
    );

    // Chat tab (index 0) should become active and disabled
    await waitFor(() => {
      expect(
        screen.getByRole("tab", { name: DataSourceNames.CHAT }),
      ).toHaveAttribute("aria-selected", "true");
      expect(
        screen.getByRole("tab", { name: DataSourceNames.CHAT }),
      ).toBeDisabled();
      expect(
        screen.getByRole("tab", { name: DataSourceNames.TASKS }),
      ).toBeDisabled();
      expect(
        screen.getByRole("tab", { name: DataSourceNames.CALENDAR }),
      ).toBeDisabled();
    });

    // No report table should be rendered
    expect(
      screen.queryByTestId("ChatReportTable-mock"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("TaskReportTable-mock"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("CalendarReportTable-mock"),
    ).not.toBeInTheDocument();
  });

  it("should pass correct props to ChatReportTable with Google and Microsoft chat providers", async () => {
    const committedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.CHAT]: [
          {
            provider: ChatProvider.Google,
            id: "google-space-1",
            name: "Google Space One",
          },
          {
            provider: ChatProvider.Google,
            id: "google-space-2",
            name: "Google Space Two",
          },
          {
            provider: ChatProvider.Microsoft,
            id: "ms-chat-1",
            name: "Microsoft Teams Chat",
          },
        ],
      },
    };

    render(
      <DataSourceReportTabs committedSearchParams={committedSearchParams} />,
    );

    fireEvent.click(screen.getByRole("tab", { name: DataSourceNames.CHAT }));

    await waitFor(() => {
      expect(ChatReportTable).toHaveBeenCalledTimes(1);
      const props = ChatReportTable.mock.calls[0][0];
      expect(props.chatReportProps.searchParams.chatProviderList).toEqual([
        {
          provider: ChatProvider.Microsoft,
        },
        {
          provider: ChatProvider.Google,
          googleChatSpaceIds: ["google-space-1", "google-space-2"],
        },
      ]);
      expect(props.chatReportProps.googleChatSpaceMap).toEqual({
        "google-space-1": "Google Space One",
        "google-space-2": "Google Space Two",
      });
      expect(props.chatReportProps.microsoftChatSpaceName).toBe(
        "Microsoft Teams Chat",
      );
    });
  });

  it("should not render ChatReportTable if chatConfig is empty", async () => {
    const committedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.CHAT]: [],
      },
    };

    render(
      <DataSourceReportTabs committedSearchParams={committedSearchParams} />,
    );

    // Chat tab should be disabled
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CHAT }),
    ).toBeDisabled();

    // No ChatReportTable should be rendered
    expect(
      screen.queryByTestId("ChatReportTable-mock"),
    ).not.toBeInTheDocument();
  });

  it("should not render TaskReportTable if taskConfig is empty", async () => {
    const committedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.TASKS]: [],
      },
    };

    render(
      <DataSourceReportTabs committedSearchParams={committedSearchParams} />,
    );

    // Tasks tab should be disabled
    expect(
      screen.getByRole("tab", { name: DataSourceNames.TASKS }),
    ).toBeDisabled();

    // No TaskReportTable should be rendered
    expect(
      screen.queryByTestId("TaskReportTable-mock"),
    ).not.toBeInTheDocument();
  });

  it("should not render CalendarReportTable if calendarConfig is empty", async () => {
    const committedSearchParams = {
      ...commonSearchParams,
      selectedDataSources: {
        [DataSourceNames.CALENDAR]: [],
      },
    };

    render(
      <DataSourceReportTabs committedSearchParams={committedSearchParams} />,
    );

    // Calendar tab should be disabled
    expect(
      screen.getByRole("tab", { name: DataSourceNames.CALENDAR }),
    ).toBeDisabled();

    // No CalendarReportTable should be rendered
    expect(
      screen.queryByTestId("CalendarReportTable-mock"),
    ).not.toBeInTheDocument();
  });

  it("should pass all three Jira issue statuses when endDate is today", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    // Mar 11 in Shanghai, the zone searched in.
    vi.setSystemTime(new Date("2026-03-10T20:00:00Z"));
    const today = "2026-03-11";

    const committedSearchParamsToday = {
      ...commonSearchParams,
      endDate: today,
      selectedDataSources: {
        [DataSourceNames.TASKS]: ["jira-project-1"],
      },
    };

    render(
      <DataSourceReportTabs
        committedSearchParams={committedSearchParamsToday}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: DataSourceNames.TASKS }));

    await waitFor(() => {
      expect(TaskReportTable).toHaveBeenCalledTimes(1);
      const props = TaskReportTable.mock.calls[0][0];
      expect(props.taskReportProps.searchParams).toEqual({
        ldaps: ["ldap1", "ldap2"],
        startDate: "2023-01-01",
        endDate: today,
        timeZone: "Asia/Shanghai",
        projectIds: ["jira-project-1"],
        statusList: [TaskStatus.DONE, TaskStatus.IN_PROGRESS, TaskStatus.TODO],
      });
    });
  });
});
