import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  getTaskBrief,
  getTaskDetails,
  getGoogleCalendarEvents,
  getGoogleCalendarHours,
  getGoogleChatMessagesCount,
  getMicrosoftChatMessagesCount,
  getCodeStats,
  getMicrosoftChatTopics,
  getGoogleChatSpaces,
  getGoogleCalendars,
  getTaskProjects,
  getCodeRepos,
} from "@/api/dataSearchApi";
import request from "@/utils/request";

vi.mock("@/utils/request", () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

describe("dataSearchApi", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // The browser's zone, which the zone passed in must win over.
    vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
      timeZone: "Asia/Shanghai",
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  describe("getTaskBrief", () => {
    it("should call request.post with the correct URL and body", async () => {
      const params = {
        startDate: "2024-01-01",
        endDate: "2024-01-31",
        projectIds: ["PROJ1"],
        statusList: ["Done"],
        ldaps: ["user1"],
        timeZone: "America/Los_Angeles",
      };
      const mockResponse = { data: { success: true } };
      request.post.mockResolvedValue(mockResponse);

      await getTaskBrief(params);

      expect(request.post).toHaveBeenCalledTimes(1);
      expect(request.post).toHaveBeenCalledWith("/tasks/brief", {
        ...params,
        timeZone: "America/Los_Angeles",
      });
    });

    it("should return the data from the response on success", async () => {
      const params = { ldaps: ["user1"] };
      const mockResponse = { data: { user1: { done: [] } } };
      request.post.mockResolvedValue(mockResponse);

      const result = await getTaskBrief(params);

      expect(result).toEqual(mockResponse);
    });

    it("should throw an error if the request fails", async () => {
      const params = { ldaps: ["user1"] };
      const errorMessage = "Network Error";
      request.post.mockRejectedValue(new Error(errorMessage));

      await expect(getTaskBrief(params)).rejects.toThrow(errorMessage);
    });
  });

  describe("getTaskDetails", () => {
    it("should call request.post with the correct URL and body", async () => {
      const params = { issueIds: ["JIRA-1", "JIRA-2"] };
      const mockResponse = { data: { "JIRA-1": {} } };
      request.post.mockResolvedValue(mockResponse);

      await getTaskDetails(params);

      expect(request.post).toHaveBeenCalledTimes(1);
      expect(request.post).toHaveBeenCalledWith("/tasks/detail/batch", params);
    });

    it("should throw an error if the request fails", async () => {
      const params = { issueIds: ["JIRA-1"] };
      const errorMessage = "API failure";
      request.post.mockRejectedValue(new Error(errorMessage));

      await expect(getTaskDetails(params)).rejects.toThrow(errorMessage);
    });
  });

  describe("getGoogleCalendarEvents", () => {
    it("should call request.post with the correct URL and body", async () => {
      const params = {
        startDate: "2024-03-01",
        endDate: "2024-03-31",
        calendarIds: ["calendar1", "calendar2"],
        ldaps: ["userA", "userB"],
        timeZone: "America/Los_Angeles",
      };
      const mockResponse = { data: { events: [] } };
      request.post.mockResolvedValue(mockResponse);

      await getGoogleCalendarEvents(params);

      expect(request.post).toHaveBeenCalledTimes(1);
      expect(request.post).toHaveBeenCalledWith("/calendar/events", {
        ...params,
        timeZone: "America/Los_Angeles",
      });
    });

    it("should return the data from the response on success", async () => {
      const params = {
        startDate: "2024-03-01",
        endDate: "2024-03-01",
        calendarIds: ["test_calendar"],
        ldaps: ["test_user"],
      };
      const mockEvents = [
        { id: "event1", summary: "Meeting" },
        { id: "event2", summary: "Appointment" },
      ];
      const mockResponse = { data: { events: mockEvents } };
      request.post.mockResolvedValue(mockResponse);

      const result = await getGoogleCalendarEvents(params);

      expect(result).toEqual(mockResponse);
    });

    it("should throw an error if the request fails", async () => {
      const params = {
        startDate: "2024-03-01",
        endDate: "2024-03-01",
        calendarIds: ["calendar_error"],
        ldaps: ["error_user"],
      };
      const errorMessage = "Failed to fetch calendar events";
      request.post.mockRejectedValue(new Error(errorMessage));

      await expect(getGoogleCalendarEvents(params)).rejects.toThrow(
        errorMessage,
      );
    });
  });
  describe("getGoogleChatMessagesCount", () => {
    const mockGoogleParams = {
      startDate: "2024-05-01",
      endDate: "2024-05-07",
      spaceIds: ["SPACE123", "SPACE456"],
      ldaps: ["user1", "user2"],
      timeZone: "America/Los_Angeles",
    };

    it("should call request.post with the correct URL and body", async () => {
      const mockResponse = { data: { success: true, result: {} } };
      request.post.mockResolvedValue(mockResponse);

      await getGoogleChatMessagesCount(mockGoogleParams);

      expect(request.post).toHaveBeenCalledTimes(1);
      expect(request.post).toHaveBeenCalledWith("/google/chat/count", {
        ...mockGoogleParams,
        timeZone: "America/Los_Angeles",
      });
    });

    it("should return the data from the response on success", async () => {
      const mockSuccessResponse = {
        data: {
          result: {
            user1: { SPACE123: 10, SPACE456: 5 },
            user2: { SPACE123: 0, SPACE456: 20 },
          },
        },
      };
      request.post.mockResolvedValue(mockSuccessResponse);

      const result = await getGoogleChatMessagesCount(mockGoogleParams);

      expect(result).toEqual(mockSuccessResponse);
    });

    it("should throw an error if the request fails", async () => {
      const errorMessage = "Google Chat API Error";

      request.post.mockRejectedValue(new Error(errorMessage));

      await expect(
        getGoogleChatMessagesCount(mockGoogleParams),
      ).rejects.toThrow(errorMessage);
    });
  });

  describe("getMicrosoftChatMessagesCount", () => {
    const mockMicrosoftParams = {
      ldaps: ["userA", "userB"],
      startDate: "2024-06-01",
      endDate: "2024-06-30",
      timeZone: "America/Los_Angeles",
    };

    it("should call request.post with the correct URL and body", async () => {
      const mockResponse = { data: { success: true, result: {} } };
      request.post.mockResolvedValue(mockResponse);

      await getMicrosoftChatMessagesCount(mockMicrosoftParams);

      expect(request.post).toHaveBeenCalledTimes(1);

      expect(request.post).toHaveBeenCalledWith("/microsoft/chat/count", {
        ...mockMicrosoftParams,
        timeZone: "America/Los_Angeles",
      });
    });

    it("should return the data from the response on success", async () => {
      const mockSuccessResponse = {
        data: {
          result: {
            userA: 50,
            userB: 75,
          },
        },
      };
      request.post.mockResolvedValue(mockSuccessResponse);

      const result = await getMicrosoftChatMessagesCount(mockMicrosoftParams);

      expect(result).toEqual(mockSuccessResponse);
    });

    it("should throw an error if the request fails", async () => {
      const errorMessage = "Microsoft Chat API Failure";
      request.post.mockRejectedValue(new Error(errorMessage));

      await expect(
        getMicrosoftChatMessagesCount(mockMicrosoftParams),
      ).rejects.toThrow(errorMessage);
    });
  });

  describe("getGoogleCalendarHours", () => {
    it("should send the zone it is given", async () => {
      const params = {
        startDate: "2024-03-01",
        endDate: "2024-03-31",
        calendarIds: ["calendar1"],
        ldaps: ["userA"],
        timeZone: "America/Los_Angeles",
      };
      request.post.mockResolvedValue({ data: {} });

      await getGoogleCalendarHours(params);

      expect(request.post).toHaveBeenCalledWith("/calendar/hours", {
        ...params,
        timeZone: "America/Los_Angeles",
      });
    });
  });

  describe("getCodeStats", () => {
    it("should call request.post with the correct URL and body", async () => {
      const input = {
        ldaps: ["alice", "bob"],
        startDate: "2024-05-01",
        endDate: "2024-05-31",
        repos: ["purrf/backend", "circlecat/purrf"],
        timeZone: "America/Los_Angeles",
      };
      const mockResponse = { data: {} };
      request.post.mockResolvedValue(mockResponse);

      await getCodeStats(input);

      expect(request.post).toHaveBeenCalledTimes(1);
      expect(request.post).toHaveBeenCalledWith("/code/stats", {
        ...input,
        timeZone: "America/Los_Angeles",
      });
    });

    it("should send only ldaps, dates, the zone and repos", async () => {
      request.post.mockResolvedValue({ data: {} });

      await getCodeStats({
        ldaps: ["alice"],
        startDate: "2024-05-01",
        endDate: "2024-05-31",
        project: ["legacy"],
        includeAllProjects: true,
        timeZone: "America/Los_Angeles",
      });

      expect(request.post).toHaveBeenCalledWith("/code/stats", {
        ldaps: ["alice"],
        startDate: "2024-05-01",
        endDate: "2024-05-31",
        timeZone: "America/Los_Angeles",
        repos: undefined,
      });
    });

    it("should allow being called with an empty object", async () => {
      const mockResponse = { data: { ok: true } };
      request.post.mockResolvedValue(mockResponse);

      await getCodeStats({});

      expect(request.post).toHaveBeenCalledTimes(1);
      expect(request.post).toHaveBeenCalledWith("/code/stats", {
        ldaps: undefined,
        startDate: undefined,
        endDate: undefined,
        timeZone: undefined,
        repos: undefined,
      });
    });

    it("should return the response on success", async () => {
      const mockResponse = {
        data: {
          alice: {
            merged: 3,
            loc_merged: 120,
            reviewed: 5,
            closed: 1,
            under_review: null,
          },
        },
      };
      request.post.mockResolvedValue(mockResponse);

      const result = await getCodeStats({
        ldaps: ["alice"],
        startDate: "2024-06-01",
        endDate: "2024-06-30",
      });

      expect(result).toEqual(mockResponse);
    });

    it("should throw an error if the request fails", async () => {
      const errorMessage = "Code API Error";
      request.post.mockRejectedValue(new Error(errorMessage));

      await expect(
        getCodeStats({
          ldaps: ["u1"],
          startDate: "2024-01-01",
          endDate: "2024-01-07",
        }),
      ).rejects.toThrow(errorMessage);
    });
  });
});

describe("getMicrosoftChatTopics", () => {
  it("should call request.get with the correct URL", async () => {
    const mockResponse = { data: { topic1: "Topic A", topic2: "Topic B" } };
    request.get.mockResolvedValue(mockResponse);

    await getMicrosoftChatTopics();

    expect(request.get).toHaveBeenCalledWith("/microsoft/chat/topics");
  });

  it("should return the data from the response on success", async () => {
    const mockResponse = { data: { topic1: "Topic A" } };
    request.get.mockResolvedValue(mockResponse);

    const result = await getMicrosoftChatTopics();

    expect(result).toEqual(mockResponse);
  });

  it("should throw an error if the request fails", async () => {
    const errorMessage = "Failed to fetch Microsoft chat topics";
    request.get.mockRejectedValue(new Error(errorMessage));

    await expect(getMicrosoftChatTopics()).rejects.toThrow(errorMessage);
  });
});

describe("getGoogleChatSpaces", () => {
  it("should call request.get with the correct URL", async () => {
    const mockResponse = { data: { space1: "Space A", space2: "Space B" } };
    request.get.mockResolvedValue(mockResponse);

    await getGoogleChatSpaces();

    expect(request.get).toHaveBeenCalledWith("/google/chat/spaces");
  });

  it("should return the data from the response on success", async () => {
    const mockResponse = { data: { space1: "Space A" } };
    request.get.mockResolvedValue(mockResponse);

    const result = await getGoogleChatSpaces();

    expect(result).toEqual(mockResponse);
  });

  it("should throw an error if the request fails", async () => {
    const errorMessage = "Failed to fetch Google chat spaces";
    request.get.mockRejectedValue(new Error(errorMessage));

    await expect(getGoogleChatSpaces()).rejects.toThrow(errorMessage);
  });
});

describe("getGoogleCalendars", () => {
  it("should call request.get with the correct URL", async () => {
    const mockResponse = { data: [{ id: "cal1", name: "Work" }] };
    request.get.mockResolvedValue(mockResponse);

    await getGoogleCalendars();

    expect(request.get).toHaveBeenCalledWith("/calendar/calendars");
  });

  it("should return the data from the response on success", async () => {
    const mockResponse = { data: [{ id: "cal1", name: "Work" }] };
    request.get.mockResolvedValue(mockResponse);

    const result = await getGoogleCalendars();

    expect(result).toEqual(mockResponse);
  });

  it("should throw an error if the request fails", async () => {
    const errorMessage = "Failed to fetch Google calendars";
    request.get.mockRejectedValue(new Error(errorMessage));

    await expect(getGoogleCalendars()).rejects.toThrow(errorMessage);
  });
});

describe("getTaskProjects", () => {
  it("should call request.get with the correct URL", async () => {
    const mockResponse = { data: { PROJ1: "Project Alpha" } };
    request.get.mockResolvedValue(mockResponse);

    await getTaskProjects();

    expect(request.get).toHaveBeenCalledWith("/tasks/projects");
  });

  it("should return the data from the response on success", async () => {
    const mockResponse = { data: { PROJ1: "Project Alpha" } };
    request.get.mockResolvedValue(mockResponse);

    const result = await getTaskProjects();

    expect(result).toEqual(mockResponse);
  });

  it("should throw an error if the request fails", async () => {
    const errorMessage = "Failed to fetch task projects";
    request.get.mockRejectedValue(new Error(errorMessage));

    await expect(getTaskProjects()).rejects.toThrow(errorMessage);
  });
});

describe("getCodeRepos", () => {
  it("should call request.get with the correct URL", async () => {
    const mockResponse = { data: ["circlecat/purrf", "purrf/backend"] };
    request.get.mockResolvedValue(mockResponse);

    await getCodeRepos();

    expect(request.get).toHaveBeenCalledWith("/code/repos");
  });

  it("should return the data from the response on success", async () => {
    const mockResponse = { data: ["circlecat/purrf"] };
    request.get.mockResolvedValue(mockResponse);

    const result = await getCodeRepos();

    expect(result).toEqual(mockResponse);
  });

  it("should throw an error if the request fails", async () => {
    const errorMessage = "Failed to fetch code repositories";
    request.get.mockRejectedValue(new Error(errorMessage));

    await expect(getCodeRepos()).rejects.toThrow(errorMessage);
  });
});
