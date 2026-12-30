import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getLeaveLedger } from "@/api/leaveApi";
import { useLeaveLedger } from "@/pages/Leave/hooks/useLeaveLedger";

vi.mock("@/api/leaveApi", () => ({
  getLeaveLedger: vi.fn(),
}));

describe("useLeaveLedger", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("fetches and sets ledger data successfully on mount", async () => {
    const mockResponse = {
      data: {
        entries: [
          { entryId: 1, hours: "40.00", entryType: "weekly_accrual" },
          { entryId: 2, hours: "-8.00", entryType: "leave_deduction" },
        ],
        totalEntries: 2,
      },
    };
    getLeaveLedger.mockResolvedValueOnce(mockResponse);

    const { result } = renderHook(() => useLeaveLedger());

    expect(result.current.isLoading).toBe(true);

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    expect(getLeaveLedger).toHaveBeenCalledWith({
      userId: null,
      page: 1,
      pageSize: 50,
    });
    expect(result.current.entries).toEqual(mockResponse.data.entries);
    expect(result.current.totalEntries).toBe(2);
    expect(result.current.loadError).toBe(false);
  });

  it("handles loading state and fetch errors gracefully", async () => {
    getLeaveLedger.mockRejectedValueOnce(new Error("Network Error"));

    const { result } = renderHook(() => useLeaveLedger());

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    expect(result.current.loadError).toBe(true);
    expect(result.current.entries).toEqual([]);
    expect(result.current.totalEntries).toBe(0);
  });

  it("refetches automatically when userId, region, page, or pageSize parameters change", async () => {
    getLeaveLedger.mockResolvedValue({
      data: { entries: [], totalEntries: 0 },
    });

    const { rerender } = renderHook((props) => useLeaveLedger(props), {
      initialProps: { userId: 42, page: 1, pageSize: 20 },
    });

    await waitFor(() => {
      expect(getLeaveLedger).toHaveBeenCalledWith({
        userId: 42,
        page: 1,
        pageSize: 20,
      });
    });

    rerender({ userId: 42, page: 2, pageSize: 20 });

    await waitFor(() => {
      expect(getLeaveLedger).toHaveBeenCalledWith({
        userId: 42,
        page: 2,
        pageSize: 20,
      });
    });

    rerender({ userId: 42, region: "US", page: 2, pageSize: 20 });

    await waitFor(() => {
      expect(getLeaveLedger).toHaveBeenCalledWith({
        userId: 42,
        region: "US",
        page: 2,
        pageSize: 20,
      });
    });
  });

  it("discards out-of-order responses (prevents race conditions via isCancelled)", async () => {
    let resolveReq1, resolveReq2;
    const req1Promise = new Promise((res) => {
      resolveReq1 = res;
    });
    const req2Promise = new Promise((res) => {
      resolveReq2 = res;
    });

    getLeaveLedger
      .mockImplementationOnce(() => req1Promise)
      .mockImplementationOnce(() => req2Promise);

    const { result, rerender } = renderHook(
      (userId) => useLeaveLedger({ userId }),
      { initialProps: 1 },
    );
    rerender(2);

    await act(async () => {
      resolveReq2({ data: { entries: [{ entryId: 2 }], totalEntries: 1 } });
      resolveReq1({ data: { entries: [{ entryId: 1 }], totalEntries: 1 } });
    });

    expect(result.current.entries).toEqual([{ entryId: 2 }]);
  });
  it("loads again on request after a failure", async () => {
    getLeaveLedger.mockRejectedValueOnce(new Error("network error"));
    getLeaveLedger.mockResolvedValue({
      data: { entries: [{ leaveLedgerId: 1 }], totalEntries: 1 },
    });

    const { result } = renderHook(() => useLeaveLedger());
    await waitFor(() => expect(result.current.loadError).toBe(true));

    act(() => {
      result.current.load();
    });

    await waitFor(() => expect(result.current.totalEntries).toBe(1));
    expect(result.current.loadError).toBe(false);
  });
  it("keeps the people with history for the filter, even when a page fails", async () => {
    getLeaveLedger.mockResolvedValueOnce({
      data: {
        entries: [],
        totalEntries: 0,
        people: [{ userId: 7, name: "Zoe Wu", ldap: null }],
      },
    });
    getLeaveLedger.mockRejectedValueOnce(new Error("network error"));

    const { result, rerender } = renderHook(
      ({ page }) => useLeaveLedger({ page }),
      { initialProps: { page: 1 } },
    );
    await waitFor(() => expect(result.current.people).toHaveLength(1));

    rerender({ page: 2 });
    await waitFor(() => expect(result.current.loadError).toBe(true));

    expect(result.current.people).toEqual([
      { userId: 7, name: "Zoe Wu", ldap: null },
    ]);
  });
});
