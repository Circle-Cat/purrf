import { act, render, screen, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ChatReportTable } from "@/pages/DataSearch/components/ChatReportTable";
import {
  getMicrosoftChatMessagesCount,
  getGoogleChatMessagesCount,
} from "@/api/dataSearchApi";
import { ChatProvider } from "@/constants/Groups";
import {
  flattenMicrosoftChatData,
  flattenGoogleChatData,
} from "@/utils/flattenScheduleData";
import userEvent from "@testing-library/user-event";
import Table from "@/components/common/Table";

vi.mock("@/api/dataSearchApi", () => ({
  getMicrosoftChatMessagesCount: vi.fn(),
  getGoogleChatMessagesCount: vi.fn(),
}));

vi.mock("@/utils/flattenScheduleData", () => ({
  flattenMicrosoftChatData: vi.fn(),
  flattenGoogleChatData: vi.fn(),
}));

vi.mock("@/components/common/Table", () => ({
  default: vi.fn((props) => (
    <div data-testid="mock-table">
      <div data-testid="table-columns">
        {JSON.stringify(props.columns.map((col) => col.header))}
      </div>
      <div data-testid="table-data">
        {JSON.stringify(props.data.map((row) => row.ldap))}
      </div>
      {props.columns.map(
        (col) =>
          col.sortable && (
            <button
              key={col.accessor}
              data-testid={`sort-button-${col.accessor}`}
              onClick={() => props.onSort(col.accessor)}
            >
              Sort by {col.header}
            </button>
          ),
      )}
      <div data-testid="sort-config">{`${props.sortColumn}-${props.sortDirection}`}</div>
    </div>
  )),
}));

/** A promise with its resolve handle, to answer requests out of order. */
const deferred = () => {
  let resolve;
  const promise = new Promise((r) => {
    resolve = r;
  });
  return { promise, resolve };
};

describe("ChatReportTable", () => {
  let expectedCombinedData;
  let expectedGoogleChatData;
  const mockProps = {
    chatReportProps: {
      searchParams: {
        startDate: "2025-01-01",
        endDate: "2025-01-31",
        timeZone: "Asia/Shanghai",
        ldaps: ["user1", "user2"],
        chatProviderList: [
          { provider: ChatProvider.Microsoft },
          {
            provider: ChatProvider.Google,
            googleChatSpaceIds: ["space1", "space2"],
          },
        ],
      },
      googleChatSpaceMap: {
        space1: "Project A",
        space2: "Team B",
      },
      microsoftChatSpaceName: "General Chat",
    },
  };

  beforeEach(() => {
    vi.clearAllMocks();
    getMicrosoftChatMessagesCount.mockResolvedValue({
      data: { result: { user1: 10, user2: 20 } },
    });
    getGoogleChatMessagesCount.mockResolvedValue({
      data: {
        result: {
          user1: { space1: 5, space2: 15 },
          user2: { space1: 8, space2: 12 },
        },
      },
    });
    const mockFlattenedMicrosoftData = [
      { ldap: "user1", chatSpace: "General Chat", counts: 10 },
      { ldap: "user2", chatSpace: "General Chat", counts: 20 },
    ];

    const mockFlattenedGoogleData = [
      { ldap: "user1", chatSpace: "Project A", counts: 5 },
      { ldap: "user1", chatSpace: "Team B", counts: 15 },
      { ldap: "user2", chatSpace: "Project A", counts: 8 },
      { ldap: "user2", chatSpace: "Team B", counts: 12 },
    ];
    flattenMicrosoftChatData.mockReturnValue(mockFlattenedMicrosoftData);
    flattenGoogleChatData.mockReturnValue(mockFlattenedGoogleData);

    expectedCombinedData = [
      ...mockFlattenedMicrosoftData,
      ...mockFlattenedGoogleData,
    ];
    expectedGoogleChatData = mockFlattenedGoogleData;
  });

  it("says which days the counts cover when they are not the range picked", async () => {
    // 1 to 31 Jan 2025 starts before the window: from Mon 30 Dec 2024 in
    // UTC, to the end of 31 Jan in Shanghai.
    const covered = {
      start_date: "2024-12-30T00:00:00+00:00",
      end_date: "2025-01-31T23:59:59.999999+08:00",
    };
    getMicrosoftChatMessagesCount.mockResolvedValue({
      data: { ...covered, result: { user1: 10, user2: 20 } },
    });
    getGoogleChatMessagesCount.mockResolvedValue({
      data: { ...covered, result: {} },
    });

    render(<ChatReportTable {...mockProps} />);

    expect(await screen.findByTestId("chat-weeks-note")).toHaveTextContent(
      "Chat counts cover Dec 30, 2024 08:00 – Feb 1, 2025 00:00 (Asia/Shanghai), where some weeks can only be counted whole.",
    );
  });

  it("says nothing about weeks when the counts cover the range picked", async () => {
    const covered = {
      start_date: "2025-01-01T00:00:00+08:00",
      end_date: "2025-01-31T23:59:59.999999+08:00",
    };
    getMicrosoftChatMessagesCount.mockResolvedValue({
      data: { ...covered, result: { user1: 10, user2: 20 } },
    });
    getGoogleChatMessagesCount.mockResolvedValue({
      data: { ...covered, result: {} },
    });

    render(<ChatReportTable {...mockProps} />);

    await screen.findByTestId("mock-table");
    expect(screen.queryByTestId("chat-weeks-note")).not.toBeInTheDocument();
  });

  it("keeps the newer search's answer when an older one arrives last", async () => {
    const older = deferred();
    const newer = deferred();
    getMicrosoftChatMessagesCount
      .mockReturnValueOnce(older.promise)
      .mockReturnValueOnce(newer.promise);
    flattenMicrosoftChatData.mockImplementation(({ data }) =>
      Object.keys(data).map((ldap) => ({ ldap })),
    );
    const props = (startDate) => ({
      chatReportProps: {
        ...mockProps.chatReportProps,
        searchParams: {
          ...mockProps.chatReportProps.searchParams,
          startDate,
          chatProviderList: [{ provider: ChatProvider.Microsoft }],
        },
      },
    });

    const { rerender } = render(<ChatReportTable {...props("2025-01-01")} />);
    rerender(<ChatReportTable {...props("2025-01-02")} />);
    await act(async () => {
      newer.resolve({
        data: {
          start_date: "2025-01-02T00:00:00+08:00",
          end_date: "2025-01-31T23:59:59+08:00",
          result: { newer: 2 },
        },
      });
    });
    await act(async () => {
      older.resolve({
        data: {
          start_date: "2024-12-30T00:00:00+00:00",
          end_date: "2025-01-31T23:59:59+00:00",
          result: { older: 1 },
        },
      });
    });

    expect(screen.getByTestId("table-data")).toHaveTextContent('["newer"]');
    expect(screen.queryByTestId("chat-weeks-note")).not.toBeInTheDocument();
  });

  it("should display loading message initially", () => {
    getMicrosoftChatMessagesCount.mockReturnValue(new Promise(() => {}));
    getGoogleChatMessagesCount.mockReturnValue(new Promise(() => {}));
    render(<ChatReportTable {...mockProps} />);
    expect(screen.getByText("Loading chat data...")).toBeInTheDocument();
  });

  it("should fetch and display combined data for multiple providers", async () => {
    render(<ChatReportTable {...mockProps} />);

    await waitFor(() => {
      expect(getMicrosoftChatMessagesCount).toHaveBeenCalledWith({
        startDate: "2025-01-01",
        endDate: "2025-01-31",
        timeZone: "Asia/Shanghai",
        ldaps: ["user1", "user2"],
      });
      expect(getGoogleChatMessagesCount).toHaveBeenCalledWith({
        startDate: "2025-01-01",
        endDate: "2025-01-31",
        timeZone: "Asia/Shanghai",
        ldaps: ["user1", "user2"],
        spaceIds: ["space1", "space2"],
      });
      expect(Table).toHaveBeenCalledWith(
        expect.objectContaining({
          columns: expect.any(Array),
          data: expect.arrayContaining(expectedCombinedData),
          onSort: expect.any(Function),
          sortColumn: null,
          sortDirection: "asc",
        }),
        undefined,
      );
    });
  });

  it("should display Google Chat data when Microsoft API failure", async () => {
    getMicrosoftChatMessagesCount.mockRejectedValue(new Error("API Error"));
    render(<ChatReportTable {...mockProps} />);

    await waitFor(() => {
      expect(getGoogleChatMessagesCount).toHaveBeenCalledWith({
        startDate: "2025-01-01",
        endDate: "2025-01-31",
        timeZone: "Asia/Shanghai",
        ldaps: ["user1", "user2"],
        spaceIds: ["space1", "space2"],
      });
      expect(Table).toHaveBeenCalledWith(
        expect.objectContaining({
          columns: expect.any(Array),
          data: expect.arrayContaining(expectedGoogleChatData),
          onSort: expect.any(Function),
          sortColumn: null,
          sortDirection: "asc",
        }),
        undefined,
      );
    });
  });

  it("says which source failed when only the others' counts are shown", async () => {
    getMicrosoftChatMessagesCount.mockRejectedValue(new Error("API Error"));
    render(<ChatReportTable {...mockProps} />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn't load the counts from Microsoft Chat. The table shows the other sources only.",
    );
    expect(screen.getByTestId("mock-table")).toBeInTheDocument();
  });

  it("says the counts could not be loaded, not that there are none, when every source fails", async () => {
    getMicrosoftChatMessagesCount.mockRejectedValue(new Error("API Error"));
    getGoogleChatMessagesCount.mockRejectedValue(new Error("API Error"));
    render(<ChatReportTable {...mockProps} />);

    expect(
      await screen.findByText("Couldn't load the chat counts."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("No chat messages found for the given parameters."),
    ).not.toBeInTheDocument();
  });

  it("should display no data message when no chat messages are found", async () => {
    getMicrosoftChatMessagesCount.mockResolvedValue({ data: { result: null } });
    getGoogleChatMessagesCount.mockResolvedValue({ data: { result: null } });
    flattenMicrosoftChatData.mockReturnValue([]);
    flattenGoogleChatData.mockReturnValue([]);

    render(<ChatReportTable {...mockProps} />);

    await waitFor(() => {
      expect(
        screen.getByText("No chat messages found for the given parameters."),
      ).toBeInTheDocument();
    });
    expect(screen.queryByTestId("mock-table")).not.toBeInTheDocument();
  });

  it("should handle sorting when a column header is clicked", async () => {
    const user = userEvent.setup();
    const mockFlattenedData = [
      { ldap: "user2", chatSpace: "General Chat", counts: 20 },
      { ldap: "user1", chatSpace: "General Chat", counts: 10 },
    ];
    flattenMicrosoftChatData.mockReturnValue(mockFlattenedData);
    flattenGoogleChatData.mockReturnValue([]);

    render(<ChatReportTable {...mockProps} />);

    await waitFor(() => {
      const dataElement = screen.getByTestId("table-data");
      expect(dataElement).toHaveTextContent('["user2","user1"]');
    });

    await user.click(screen.getByTestId("sort-button-ldap"));
    await waitFor(() => {
      const dataElement = screen.getByTestId("table-data");
      expect(dataElement).toHaveTextContent('["user1","user2"]');
      expect(screen.getByTestId("sort-config")).toHaveTextContent("ldap-asc");
    });

    await user.click(screen.getByTestId("sort-button-ldap"));
    await waitFor(() => {
      const dataElement = screen.getByTestId("table-data");
      expect(dataElement).toHaveTextContent('["user2","user1"]');
      expect(screen.getByTestId("sort-config")).toHaveTextContent("ldap-desc");
    });
  });
});
