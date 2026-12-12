import { renderHook, waitFor, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { useWorkActivityData } from "@/pages/PersonalDashboard/hooks/useWorkActivityData";
import { getMySummary } from "@/api/dashboardApi";

vi.mock("@/api/dashboardApi", () => ({
  getMySummary: vi.fn(),
}));

// The viewer's profile zone; null while the profile loads.
const viewerTimezone = vi.hoisted(() => vi.fn());
vi.mock("@/hooks/useViewerTimezone", () => ({
  useViewerTimezone: () => viewerTimezone(),
}));

/** A promise with its resolve handle, to answer requests out of order. */
const deferred = () => {
  let resolve;
  const promise = new Promise((r) => {
    resolve = r;
  });
  return { promise, resolve };
};

describe("useWorkActivityData Hook", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // Not the runner's UTC, so a range in the browser's zone shows.
    viewerTimezone.mockReturnValue("Asia/Shanghai");
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("fetches nothing until the zone is known, then this month in it", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    // Apr 1 04:00 in Shanghai, still Mar 31 in the runner's UTC.
    vi.setSystemTime(new Date("2026-03-31T20:00:00Z"));
    getMySummary.mockResolvedValue({ data: { taskDone: 3 } });
    viewerTimezone.mockReturnValue(null);

    const { result, rerender } = renderHook(() => useWorkActivityData());

    expect(result.current.today).toBe("");
    // Loading while the zone loads, so no counts show as if they were real.
    expect(result.current.isPersonalSummaryLoading).toBe(true);
    await act(async () => {
      await result.current.fetchPersonalSummary("2026-03-01", "2026-03-31");
    });
    expect(getMySummary).not.toHaveBeenCalled();

    viewerTimezone.mockReturnValue("Asia/Shanghai");
    rerender();

    await waitFor(() => {
      expect(result.current.isPersonalSummaryLoading).toBe(false);
    });
    expect(getMySummary).toHaveBeenCalledTimes(1);
    expect(getMySummary).toHaveBeenCalledWith({
      startDate: "2026-04-01",
      endDate: "2026-04-01",
      timeZone: "Asia/Shanghai",
    });
    expect(result.current.today).toBe("2026-04-01");
    expect(result.current.summary.startDate).toBe("2026-04-01");
    expect(result.current.summary.endDate).toBe("2026-04-01");
    expect(result.current.summary.timeZone).toBe("Asia/Shanghai");
  });

  it("asks for this month so far in the profile zone", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    // Dec 31 21:00 in Los Angeles, already Jan 1 in the runner's UTC.
    vi.setSystemTime(new Date("2027-01-01T05:00:00Z"));
    viewerTimezone.mockReturnValue("America/Los_Angeles");
    getMySummary.mockResolvedValue({ data: {} });

    const { result } = renderHook(() => useWorkActivityData());

    await waitFor(() => {
      expect(result.current.isPersonalSummaryLoading).toBe(false);
    });
    expect(getMySummary).toHaveBeenCalledWith({
      startDate: "2026-12-01",
      endDate: "2026-12-31",
      timeZone: "America/Los_Angeles",
    });
  });

  it("keeps the newer search's answer when an older one arrives last", async () => {
    const older = deferred();
    const newer = deferred();
    getMySummary
      .mockReturnValueOnce(older.promise)
      .mockReturnValueOnce(newer.promise);
    const { result } = renderHook(() =>
      useWorkActivityData({ enabled: false }),
    );

    act(() => {
      result.current.fetchPersonalSummary("2026-01-01", "2026-01-31");
      result.current.fetchPersonalSummary("2026-02-01", "2026-02-28");
    });
    await act(async () => {
      newer.resolve({ data: { taskDone: 2 } });
    });
    await act(async () => {
      older.resolve({ data: { taskDone: 1 } });
    });

    expect(result.current.summary.startDate).toBe("2026-02-01");
    expect(result.current.summary.summary.tasksDone).toBe(2);
    expect(result.current.isPersonalSummaryLoading).toBe(false);
  });

  it("should NOT fetch data when enabled is false", async () => {
    const { result } = renderHook(() =>
      useWorkActivityData({ enabled: false }),
    );

    expect(getMySummary).not.toHaveBeenCalled();
    expect(result.current.isPersonalSummaryLoading).toBe(false);
  });

  it("should fetch data on mount when enabled is true", async () => {
    const mockData = {
      data: {
        taskDone: 5,
        clMerged: 3,
        locMerged: 100,
        meetingHours: 2,
        chatCount: 10,
      },
    };

    getMySummary.mockResolvedValue(mockData);

    const { result } = renderHook(() => useWorkActivityData());

    await waitFor(() => {
      expect(result.current.isPersonalSummaryLoading).toBe(false);
    });

    expect(getMySummary).toHaveBeenCalledTimes(1);

    expect(result.current.summary.summary).toEqual({
      tasksDone: 5,
      mergedCLs: 3,
      mergedLOC: 100,
      meetingHours: 2,
      chatMessages: 10,
    });
  });

  it("should set loading state correctly during fetch", async () => {
    let resolveFn;
    const promise = new Promise((res) => {
      resolveFn = res;
    });

    getMySummary.mockReturnValue(promise);

    const { result } = renderHook(() => useWorkActivityData());

    // loading should be true initially
    expect(result.current.isPersonalSummaryLoading).toBe(true);

    act(() => {
      resolveFn({
        data: {
          taskDone: 1,
          clMerged: 1,
          locMerged: 1,
          meetingHours: 1,
          chatCount: 1,
        },
      });
    });

    await waitFor(() => {
      expect(result.current.isPersonalSummaryLoading).toBe(false);
    });
  });

  it("should handle API failure gracefully", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});

    getMySummary.mockRejectedValue(new Error("API Error"));

    const { result } = renderHook(() => useWorkActivityData());

    await waitFor(() => {
      expect(result.current.isPersonalSummaryLoading).toBe(false);
    });

    expect(consoleSpy).toHaveBeenCalledWith(
      "Failed to fetch summary",
      expect.any(Error),
    );

    consoleSpy.mockRestore();
  });

  it("flags a failed search and clears the flag on the next answer", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    getMySummary.mockRejectedValueOnce(new Error("API Error"));

    const { result } = renderHook(() => useWorkActivityData());

    await waitFor(() => {
      expect(result.current.loadError).toBe(true);
    });

    getMySummary.mockResolvedValueOnce({ data: { taskDone: 4 } });
    await act(async () => {
      await result.current.fetchPersonalSummary("2026-02-01", "2026-02-10");
    });

    expect(result.current.loadError).toBe(false);
    expect(result.current.summary.summary.tasksDone).toBe(4);

    consoleSpy.mockRestore();
  });

  it("does not flag an older search that failed after a newer one", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    getMySummary.mockResolvedValueOnce({ data: {} });
    const { result } = renderHook(() => useWorkActivityData());
    await waitFor(() => {
      expect(result.current.isPersonalSummaryLoading).toBe(false);
    });

    const older = deferred();
    getMySummary
      .mockReturnValueOnce(older.promise)
      .mockResolvedValueOnce({ data: { taskDone: 7 } });

    let olderSearch;
    await act(async () => {
      olderSearch = result.current.fetchPersonalSummary(
        "2026-01-01",
        "2026-01-31",
      );
      await result.current.fetchPersonalSummary("2026-02-01", "2026-02-10");
    });
    await act(async () => {
      older.resolve(Promise.reject(new Error("late failure")));
      await olderSearch;
    });

    expect(result.current.loadError).toBe(false);
    expect(result.current.summary.summary.tasksDone).toBe(7);

    consoleSpy.mockRestore();
  });

  it("should allow manual fetch via fetchPersonalSummary", async () => {
    const mockData = {
      data: {
        taskDone: 2,
        clMerged: 2,
        locMerged: 200,
        meetingHours: 4,
        chatCount: 20,
      },
    };

    getMySummary.mockResolvedValue(mockData);

    const { result } = renderHook(() =>
      useWorkActivityData({ enabled: false }),
    );

    await act(async () => {
      await result.current.fetchPersonalSummary("2024-01-01", "2024-01-31");
    });

    expect(getMySummary).toHaveBeenCalledWith({
      startDate: "2024-01-01",
      endDate: "2024-01-31",
      timeZone: "Asia/Shanghai",
    });

    expect(result.current.summary.summary).toEqual({
      tasksDone: 2,
      mergedCLs: 2,
      mergedLOC: 200,
      meetingHours: 4,
      chatMessages: 20,
    });
  });

  it("keeps the moments the counts cover and the zone they were asked in", async () => {
    // January 2024 reads as 00:00 UTC Mon 1 Jan to the end of Sun 4 Feb.
    getMySummary.mockResolvedValue({
      data: {
        codeCoveredStart: "2024-01-01T00:00:00+00:00",
        codeCoveredEnd: "2024-02-04T23:59:59.999999+00:00",
      },
    });

    const { result } = renderHook(() =>
      useWorkActivityData({ enabled: false }),
    );

    await act(async () => {
      await result.current.fetchPersonalSummary("2024-01-01", "2024-01-31");
    });

    expect(result.current.summary.codeCoveredStart).toBe(
      "2024-01-01T00:00:00+00:00",
    );
    expect(result.current.summary.codeCoveredEnd).toBe(
      "2024-02-04T23:59:59.999999+00:00",
    );
    expect(result.current.summary.timeZone).toBe("Asia/Shanghai");
  });

  it("should fallback to 0 when API returns undefined fields", async () => {
    getMySummary.mockResolvedValue({
      data: {},
    });

    const { result } = renderHook(() => useWorkActivityData());

    await waitFor(() => {
      expect(result.current.isPersonalSummaryLoading).toBe(false);
    });

    expect(result.current.summary.summary).toEqual({
      tasksDone: 0,
      mergedCLs: 0,
      mergedLOC: 0,
      meetingHours: 0,
      chatMessages: 0,
    });
    expect(result.current.summary.codeCoveredStart).toBeNull();
    expect(result.current.summary.codeCoveredEnd).toBeNull();
  });
});
