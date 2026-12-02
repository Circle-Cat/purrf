import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";

import { useOpenPostings } from "@/pages/PersonalDashboard/hooks/useOpenPostings";
import { listPublicJobs } from "@/api/recruitingApi";

vi.mock("@/api/recruitingApi", () => ({ listPublicJobs: vi.fn() }));

describe("useOpenPostings", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("does not fetch while disabled", () => {
    const { result } = renderHook(() => useOpenPostings({ enabled: false }));

    expect(listPublicJobs).not.toHaveBeenCalled();
    expect(result.current).toEqual({ openJobs: [], isLoading: false });
  });

  it("loads the open postings", async () => {
    const jobs = [{ id: 71, kind: "activity", mentorshipRole: "mentee" }];
    listPublicJobs.mockResolvedValue({ data: jobs });

    const { result } = renderHook(() => useOpenPostings({ enabled: true }));

    expect(result.current.isLoading).toBe(true);
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.openJobs).toEqual(jobs);
  });

  it("settles with no postings when the fetch fails", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    listPublicJobs.mockRejectedValue(new Error("boom"));

    const { result } = renderHook(() => useOpenPostings({ enabled: true }));

    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.openJobs).toEqual([]);
  });
});
