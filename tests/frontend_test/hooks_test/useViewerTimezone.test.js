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

  it("is null until the profile arrives, then gives its zone", async () => {
    let answer;
    getMyProfile.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve;
      }),
    );

    const { result } = renderHook(() => useViewerTimezone());

    expect(result.current).toBeNull();
    // A zone no test machine runs in, so the browser's cannot pass for it.
    answer({ data: { profile: { user: { timezone: "Pacific/Chatham" } } } });
    await waitFor(() => expect(result.current).toBe("Pacific/Chatham"));
  });

  it("falls back to the browser's zone when the profile names none", async () => {
    getMyProfile.mockResolvedValue({ data: { profile: { user: {} } } });

    const { result } = renderHook(() => useViewerTimezone());

    expect(result.current).toBeNull();
    await waitFor(() => expect(result.current).toBe(browserZone));
  });

  it("falls back to the browser's zone when this browser does not know the profile's", async () => {
    getMyProfile.mockResolvedValue({
      data: { profile: { user: { timezone: "Mars/Olympus_Mons" } } },
    });

    const { result } = renderHook(() => useViewerTimezone());

    await waitFor(() => expect(result.current).toBe(browserZone));
  });

  it("falls back to the browser's zone when the profile cannot be read", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    getMyProfile.mockRejectedValue(new Error("down"));

    const { result } = renderHook(() => useViewerTimezone());

    expect(result.current).toBeNull();
    await waitFor(() => expect(result.current).toBe(browserZone));
    expect(consoleSpy).toHaveBeenCalled();
    consoleSpy.mockRestore();
  });
});
