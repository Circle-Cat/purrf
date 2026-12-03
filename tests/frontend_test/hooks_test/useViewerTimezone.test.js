import { renderHook, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";

import { useViewerTimezone } from "@/hooks/useViewerTimezone";
import { getMyProfile } from "@/api/profileApi";

vi.mock("@/api/profileApi", () => ({ getMyProfile: vi.fn() }));

const browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone;

describe("useViewerTimezone", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("gives the zone on the profile once it arrives", async () => {
    getMyProfile.mockResolvedValue({
      data: { profile: { user: { timezone: "Asia/Shanghai" } } },
    });

    const { result } = renderHook(() => useViewerTimezone());

    await waitFor(() => expect(result.current).toBe("Asia/Shanghai"));
  });

  it("falls back to the browser's zone when the profile names none", async () => {
    getMyProfile.mockResolvedValue({ data: { profile: { user: {} } } });

    const { result } = renderHook(() => useViewerTimezone());

    await waitFor(() => expect(getMyProfile).toHaveBeenCalled());
    expect(result.current).toBe(browserZone);
  });

  it("falls back to the browser's zone when the profile cannot be read", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    getMyProfile.mockRejectedValue(new Error("down"));

    const { result } = renderHook(() => useViewerTimezone());

    await waitFor(() => expect(consoleSpy).toHaveBeenCalled());
    expect(result.current).toBe(browserZone);
    consoleSpy.mockRestore();
  });
});
