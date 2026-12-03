import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";

import { useOnboardingTraining } from "@/pages/PersonalDashboard/hooks/useOnboardingTraining";
import { getMyProfile } from "@/api/profileApi";

vi.mock("@/api/profileApi", () => ({ getMyProfile: vi.fn() }));

// Shaped like GET /profiles/me?fields=training,isIntern.
const profile = (fields) => ({ data: { profile: fields } });

describe("useOnboardingTraining", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("loads the training section and whether the viewer is an intern", async () => {
    const rows = [
      { id: 7, category: "mentorship_mentee_onboarding", status: "done" },
    ];
    getMyProfile.mockResolvedValue(profile({ training: rows, isIntern: true }));

    const { result } = renderHook(() => useOnboardingTraining());

    expect(result.current.isLoading).toBe(true);
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(getMyProfile).toHaveBeenCalledWith({
      fields: ["training", "isIntern"],
    });
    expect(result.current.training).toEqual(rows);
    expect(result.current.isIntern).toBe(true);
  });

  it("reads a missing isIntern as not an intern", async () => {
    getMyProfile.mockResolvedValue(profile({ training: [] }));

    const { result } = renderHook(() => useOnboardingTraining());

    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.isIntern).toBe(false);
  });

  it("settles with no rows and not an intern when the fetch fails", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    getMyProfile.mockRejectedValue(new Error("boom"));

    const { result } = renderHook(() => useOnboardingTraining());

    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.training).toEqual([]);
    expect(result.current.isIntern).toBe(false);
  });
});
