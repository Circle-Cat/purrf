import React from "react";
import { renderHook, waitFor, act } from "@testing-library/react";
import { FlagsProvider } from "@/context/flags";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { useMentorshipData } from "@/pages/PersonalDashboard/hooks/useMentorshipData";
import {
  getAllMentorshipRounds,
  getMentorshipRoundSlots,
  getMyMentorshipRegistration,
  getMyMentorshipPartners,
  postMyMentorshipRegistration,
  getMyMentorshipMatchResult,
  getMyMentorshipMeetingLog,
} from "@/api/mentorshipApi";
import { getMyMentorshipMeetingsV2 } from "@/api/meetingApi";
import { getMyProfile } from "@/api/profileApi";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";

vi.mock("@/api/mentorshipApi", () => ({
  getAllMentorshipRounds: vi.fn(),
  getMentorshipRoundSlots: vi.fn(),
  getMyMentorshipPartners: vi.fn(),
  getMyMentorshipRegistration: vi.fn(),
  postMyMentorshipRegistration: vi.fn(),
  getMyMentorshipMatchResult: vi.fn(),
  getMyMentorshipMeetingLog: vi.fn(),
}));
vi.mock("@/api/meetingApi", () => ({
  getMyMentorshipMeetingsV2: vi.fn(),
}));
vi.mock("@/api/profileApi", () => ({
  getMyProfile: vi.fn(),
}));

const mockProfileTimezone = (timezone = "America/Los_Angeles") =>
  getMyProfile.mockResolvedValue({ data: { profile: { user: { timezone } } } });

const EMPTY_SLOTS = {
  registrationRoundId: null,
  registrationRoundName: null,
  registrationDeadlineAt: null,
  isRegistrationOpen: false,
  canViewMatch: false,
  isFeedbackEnabled: false,
  activeRoundId: null,
};
let currentSlots = EMPTY_SLOTS;

/** Answer the slots endpoint with `overrides` on top of what is set so far. */
const mockSlots = (overrides) => {
  currentSlots = { ...currentSlots, ...overrides };
  getMentorshipRoundSlots.mockResolvedValue({ data: currentSlots });
};

beforeEach(() => {
  currentSlots = EMPTY_SLOTS;
  mockSlots({});
});

vi.mock("@/hooks/useFeatureFlags", () => ({
  useFeatureFlags: vi.fn(),
}));

describe("useMentorshipData Hook", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockProfileTimezone();
    useFeatureFlags.mockReturnValue({ "create-google-meeting": false });
  });

  it("should fetch match results if the user is registered", async () => {
    // 1. Setup Rounds and Slots
    getAllMentorshipRounds.mockResolvedValue({ data: [{ id: "round-1" }] });
    mockSlots({
      registrationRoundId: "round-1",
      canViewMatch: true,
    });

    // 2. Setup Registration (User IS registered)
    const mockRegData = { id: "reg-123", isRegistered: true };
    getMyMentorshipRegistration.mockResolvedValue({ data: mockRegData });

    // 3. Setup Match Result
    const mockMatchData = {
      currentStatus: "matched",
      partners: [{ id: "p1" }],
    };
    getMyMentorshipMatchResult.mockResolvedValue({ data: mockMatchData });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    // Verify both APIs were called
    expect(getMyMentorshipRegistration).toHaveBeenCalledWith("round-1");
    expect(getMyMentorshipMatchResult).toHaveBeenCalledWith("round-1");

    // Verify state update
    expect(result.current.matchResult).toEqual(mockMatchData);
  });

  it("should NOT fetch match results if the user is not registered", async () => {
    getAllMentorshipRounds.mockResolvedValue({ data: [{ id: "round-1" }] });
    mockSlots({ registrationRoundId: "round-1" });

    // User is NOT registered
    const mockRegData = { id: "reg-123", isRegistered: false };
    getMyMentorshipRegistration.mockResolvedValue({ data: mockRegData });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(getMyMentorshipRegistration).toHaveBeenCalled();
    // Verify match result API was skipped
    expect(getMyMentorshipMatchResult).not.toHaveBeenCalled();
    expect(result.current.matchResult).toBeNull();
  });

  it("should handle match result API failure gracefully", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});

    getAllMentorshipRounds.mockResolvedValue({ data: [{ id: "round-1" }] });
    mockSlots({ registrationRoundId: "round-1" });

    // Registration succeeds
    getMyMentorshipRegistration.mockResolvedValue({
      data: { isRegistered: true },
    });

    // Match result fails
    getMyMentorshipMatchResult.mockRejectedValue(new Error("Match API Error"));

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    // Hook should still finish loading even if match fetch fails
    expect(result.current.isLoading).toBe(false);
    expect(result.current.matchResult).toBeNull();
    expect(consoleSpy).toHaveBeenCalledWith(
      "Failed to fetch match result",
      expect.any(Error),
    );

    consoleSpy.mockRestore();
  });

  it("should fetch rounds on initial load and fetch registration data based on the result", async () => {
    const mockRounds = [{ id: "round-1" }];
    getAllMentorshipRounds.mockResolvedValue({ data: mockRounds });

    const mockStatus = {
      registrationRoundId: "round-1",
      isFeedbackEnabled: false,
    };
    mockSlots(mockStatus);

    const mockRegData = { id: "reg-123", status: "SUBMITTED" };
    getMyMentorshipRegistration.mockResolvedValue({ data: mockRegData });

    const { result } = renderHook(() => useMentorshipData());

    expect(result.current.isLoading).toBe(true);

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    expect(result.current.regRoundId).toBe("round-1");
    expect(result.current.registration).toEqual(mockRegData);
    expect(getAllMentorshipRounds).toHaveBeenCalledTimes(1);
    expect(getMyMentorshipRegistration).toHaveBeenCalledWith("round-1");
  });

  it("takes the slots, the round order and the default round from the server", async () => {
    // Listed as the server ordered them, which is not id order.
    const rounds = [
      { id: "round-2", name: "Later" },
      { id: "round-1", name: "Earlier" },
    ];
    getAllMentorshipRounds.mockResolvedValue({ data: rounds });
    mockSlots({
      registrationRoundId: "round-2",
      registrationRoundName: "Later",
      canViewMatch: true,
      isFeedbackEnabled: true,
      activeRoundId: "round-1",
    });
    getMyMentorshipRegistration.mockResolvedValue({
      data: { isRegistered: false },
    });
    getMyMentorshipPartners.mockResolvedValue({ data: [] });
    getMyMentorshipMeetingLog.mockResolvedValue({ data: { meetingInfo: [] } });

    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(getMentorshipRoundSlots).toHaveBeenCalledTimes(1);
    expect(result.current.regRoundId).toBe("round-2");
    expect(result.current.matchResultRoundName).toBe("Later");
    expect(result.current.canViewMatch).toBe(true);
    expect(result.current.isFeedbackEnabled).toBe(true);
    expect(result.current.selectedRoundId).toBe("round-1");
    expect(result.current.roundSelectionData.sortedRounds).toEqual(rounds);
  });

  it("marks an empty round as the registration round only when it is the one taking registrations", async () => {
    getAllMentorshipRounds.mockResolvedValue({
      data: [
        { id: "round-2", name: "Later" },
        { id: "round-1", name: "Earlier" },
      ],
    });
    mockSlots({
      registrationRoundId: "round-2",
      registrationRoundName: "Later",
      isRegistrationOpen: true,
      activeRoundId: "round-1",
    });
    getMyMentorshipRegistration.mockResolvedValue({
      data: { isRegistered: false },
    });
    getMyMentorshipPartners.mockResolvedValue({ data: [] });
    getMyMentorshipMeetingLog.mockResolvedValue({ data: { meetingInfo: [] } });
    getMyMentorshipMatchResult.mockResolvedValue({ data: null });

    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() =>
      expect(result.current.participantDetails?.roundInfo?.id).toBe("round-1"),
    );
    expect(result.current.participantDetails.isRegistrationRound).toBe(false);

    act(() => result.current.handleRoundChange("round-2"));
    await waitFor(() =>
      expect(result.current.participantDetails?.roundInfo?.id).toBe("round-2"),
    );
    expect(result.current.participantDetails.isRegistrationRound).toBe(true);
    expect(result.current.participantDetails.isRegistered).toBe(false);
  });

  describe("an empty round other than the registration round", () => {
    const setUp = () => {
      getAllMentorshipRounds.mockResolvedValue({
        data: [
          { id: "round-2", name: "Later" },
          { id: "round-1", name: "Earlier" },
        ],
      });
      mockSlots({
        registrationRoundId: "round-2",
        registrationRoundName: "Later",
        isRegistrationOpen: true,
        activeRoundId: "round-1",
      });
      getMyMentorshipPartners.mockResolvedValue({ data: [] });
      getMyMentorshipMeetingLog.mockResolvedValue({
        data: { meetingInfo: [] },
      });
      getMyMentorshipMatchResult.mockResolvedValue({ data: null });
    };

    // Each round answers differently, so a read of the wrong round shows.
    const matchStatusByRound = (statuses) =>
      getMyMentorshipMatchResult.mockImplementation((roundId) =>
        Promise.resolve({ data: { currentStatus: statuses[roundId] } }),
      );

    const loadEarlierRound = async () => {
      const { result } = renderHook(() => useMentorshipData());
      await waitFor(() =>
        expect(result.current.participantDetails?.roundInfo?.id).toBe(
          "round-1",
        ),
      );
      return result;
    };

    it("reports registered when the user registered for that round", async () => {
      setUp();
      getMyMentorshipRegistration.mockResolvedValue({
        data: { isRegistered: false },
      });
      matchStatusByRound({ "round-1": "unmatched", "round-2": "unregistered" });

      const result = await loadEarlierRound();

      expect(getMyMentorshipMatchResult).toHaveBeenCalledWith("round-1");
      expect(result.current.participantDetails.isRegistrationRound).toBe(false);
      expect(result.current.participantDetails.isRegistered).toBe(true);
      expect(result.current.participantDetails.matchStatus).toBe("unmatched");
    });

    it("reports not registered when the user did not register for that round", async () => {
      setUp();
      getMyMentorshipRegistration.mockResolvedValue({
        data: { isRegistered: true },
      });
      matchStatusByRound({ "round-1": "unregistered", "round-2": "pending" });

      const result = await loadEarlierRound();

      expect(getMyMentorshipMatchResult).toHaveBeenCalledWith("round-1");
      expect(result.current.participantDetails.isRegistered).toBe(false);
      expect(result.current.participantDetails.matchStatus).toBe(
        "unregistered",
      );
    });

    it("carries a withdrawal in that round", async () => {
      setUp();
      getMyMentorshipRegistration.mockResolvedValue({
        data: { isRegistered: false },
      });
      matchStatusByRound({ "round-1": "withdrawn", "round-2": "unregistered" });

      const result = await loadEarlierRound();

      expect(result.current.participantDetails.isRegistered).toBe(true);
      expect(result.current.participantDetails.matchStatus).toBe("withdrawn");
    });

    it("reports a failed load, not an unregistered user, when asking about that round fails", async () => {
      setUp();
      const consoleSpy = vi
        .spyOn(console, "error")
        .mockImplementation(() => {});
      getMyMentorshipRegistration.mockResolvedValue({
        data: { isRegistered: true },
      });
      getMyMentorshipMatchResult.mockImplementation((roundId) =>
        roundId === "round-1"
          ? Promise.reject(new Error("boom"))
          : Promise.resolve({ data: { currentStatus: "pending" } }),
      );

      const { result } = renderHook(() => useMentorshipData());

      await waitFor(() =>
        expect(result.current.participantCardLoadFailed).toBe(true),
      );
      expect(result.current.isParticipantCardLoading).toBe(false);
      expect(result.current.participantDetails.isRegistered).toBeUndefined();
      consoleSpy.mockRestore();
    });
  });

  describe("an empty registration round", () => {
    it("takes the match status already loaded for it", async () => {
      getAllMentorshipRounds.mockResolvedValue({
        data: [{ id: "round-2", name: "Later" }],
      });
      mockSlots({
        registrationRoundId: "round-2",
        registrationRoundName: "Later",
        isRegistrationOpen: false,
        activeRoundId: "round-2",
      });
      getMyMentorshipPartners.mockResolvedValue({ data: [] });
      getMyMentorshipMeetingLog.mockResolvedValue({
        data: { meetingInfo: [] },
      });
      getMyMentorshipRegistration.mockResolvedValue({
        data: { isRegistered: true },
      });
      getMyMentorshipMatchResult.mockResolvedValue({
        data: { currentStatus: "withdrawn", partners: [] },
      });

      const { result } = renderHook(() => useMentorshipData());
      await waitFor(() =>
        expect(result.current.participantDetails?.matchStatus).toBe(
          "withdrawn",
        ),
      );

      expect(result.current.participantDetails.isRegistrationRound).toBe(true);
      expect(result.current.participantDetails.isRegistered).toBe(true);
      // Fetched once, on mount, for the registration round itself.
      expect(getMyMentorshipMatchResult).toHaveBeenCalledTimes(1);
    });
  });

  it("should not call getMyMentorshipRegistration when regRoundId is null", async () => {
    getAllMentorshipRounds.mockResolvedValue({ data: [] });
    mockSlots({
      registrationRoundId: null,
    });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(getMyMentorshipRegistration).not.toHaveBeenCalled();
    expect(result.current.registration).toBeNull();
  });

  it("should fetch partners when loadPastPartners is called", async () => {
    const mockPartners = [{ name: "Mentor A" }];
    getMyMentorshipPartners.mockResolvedValue({ data: mockPartners });
    getAllMentorshipRounds.mockResolvedValue({ data: [] });
    mockSlots({});

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() => expect(result.current.isLoading).toBe(false));
    await act(async () => {
      await result.current.loadPastPartners();
    });

    expect(result.current.isPartnersLoading).toBe(false);
    expect(result.current.pastPartners).toEqual(mockPartners);
    expect(getMyMentorshipPartners).toHaveBeenCalledTimes(1);
  });

  it("should stop loading and log an error when the API request fails", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    getAllMentorshipRounds.mockRejectedValue(new Error("Network Error"));

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    expect(consoleSpy).toHaveBeenCalled();
    consoleSpy.mockRestore();
  });

  it("reports a failed load and fetches the rounds again on retry", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    getAllMentorshipRounds.mockRejectedValueOnce(new Error("Network Error"));
    getAllMentorshipRounds.mockResolvedValue({ data: [] });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() =>
      expect(result.current.participantCardLoadFailed).toBe(true),
    );
    expect(result.current.isParticipantCardLoading).toBe(false);

    act(() => result.current.retryParticipantCard());

    // The failure clears as the retry starts, before its answer is in.
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.participantCardLoadFailed).toBe(false);
    expect(getAllMentorshipRounds).toHaveBeenCalledTimes(2);
    consoleSpy.mockRestore();
  });

  it("reports a failed load when the selected round's meetings fail, and retries them", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    getAllMentorshipRounds.mockResolvedValue({
      data: [{ id: "round-1", name: "Spring", requiredMeetings: 4 }],
    });
    mockSlots({ activeRoundId: "round-1" });
    getMyMentorshipMeetingLog.mockRejectedValueOnce(new Error("boom"));
    getMyMentorshipMeetingLog.mockResolvedValue({ data: { meetingInfo: [] } });
    getMyMentorshipPartners.mockResolvedValue({
      data: [{ id: 9, preferredName: "Bo", isActive: true }],
    });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() =>
      expect(result.current.participantCardLoadFailed).toBe(true),
    );
    expect(result.current.participantDetails.partnerMeetingOverview).toEqual(
      [],
    );

    await act(() => result.current.retryParticipantCard());

    expect(result.current.participantCardLoadFailed).toBe(false);
    expect(
      result.current.participantDetails.partnerMeetingOverview,
    ).toHaveLength(1);
    expect(getAllMentorshipRounds).toHaveBeenCalledTimes(1);
    consoleSpy.mockRestore();
  });

  it("should refresh registration data successfully when regRoundId exists", async () => {
    // Initialize data: simulate an active registration round
    const mockStatus = {
      registrationRoundId: "round-999",
    };
    getAllMentorshipRounds.mockResolvedValue({ data: [{ id: "round-999" }] });
    mockSlots(mockStatus);

    // Initial data retrieval
    getMyMentorshipRegistration.mockResolvedValueOnce({
      data: { id: "reg-1", status: "PENDING" },
    });

    const { result } = renderHook(() => useMentorshipData());

    // Wait for initialization to complete
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.registration?.status).toBe("PENDING");

    // Simulate data change during refresh
    const updatedRegData = { id: "reg-1", status: "SUBMITTED" };
    getMyMentorshipRegistration.mockResolvedValueOnce({ data: updatedRegData });

    // Trigger refresh action
    await act(async () => {
      await result.current.refreshRegistration();
    });

    expect(getMyMentorshipRegistration).toHaveBeenCalledTimes(2); // Initial call + refresh call
    expect(result.current.registration).toEqual(updatedRegData);
    expect(result.current.registration.status).toBe("SUBMITTED");
  });

  it("should not call API if regRoundId is missing during refresh", async () => {
    // Simulate scenario where there is no active round
    getAllMentorshipRounds.mockResolvedValue({ data: [] });
    mockSlots({ registrationRoundId: null });

    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    // Reset mock call count to ensure no interference from initialization
    getMyMentorshipRegistration.mockClear();

    // Trigger refresh
    await act(async () => {
      await result.current.refreshRegistration();
    });

    // Assert that the API was not called
    expect(getMyMentorshipRegistration).not.toHaveBeenCalled();
  });

  it("should log an error when refreshRegistration API fails", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});

    // Simulate environment: with a round ID
    getAllMentorshipRounds.mockResolvedValue({ data: [{ id: "round-1" }] });
    mockSlots({ registrationRoundId: "round-1" });
    getMyMentorshipRegistration.mockResolvedValueOnce({ data: {} }); // Initial load success

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() => expect(result.current.isLoading).toBe(false));

    // Simulate refresh failure
    getMyMentorshipRegistration.mockRejectedValueOnce(
      new Error("Refresh Failed"),
    );

    await act(async () => {
      await result.current.refreshRegistration();
    });

    // Assert that the error was captured
    expect(consoleSpy).toHaveBeenCalledWith(
      "Failed to refresh registration",
      expect.any(Error),
    );

    consoleSpy.mockRestore();
  });

  it("does not fetch mentorship rounds when enabled is false", () => {
    const { result } = renderHook(() => useMentorshipData({ enabled: false }));
    expect(getAllMentorshipRounds).not.toHaveBeenCalled();
    expect(result.current.isLoading).toBe(false);
  });

  it("still fetches mentorship rounds when enabled is true", () => {
    getAllMentorshipRounds.mockResolvedValue({ data: [] });
    renderHook(() => useMentorshipData({ enabled: true }));
    expect(getAllMentorshipRounds).toHaveBeenCalledTimes(1);
  });

  it("defaults to fetching when enabled is omitted (backward compatible)", () => {
    getAllMentorshipRounds.mockResolvedValue({ data: [] });
    renderHook(() => useMentorshipData());
    expect(getAllMentorshipRounds).toHaveBeenCalledTimes(1);
  });

  it("goes back to loading when it is enabled after being disabled", () => {
    // The disabled pass resolves isLoading to false. Without re-raising
    // it, callers who wait on isLoading read the empty initial state --
    // no open round, no deadline -- as a finished answer.
    getAllMentorshipRounds.mockReturnValue(new Promise(() => {}));

    const { result, rerender } = renderHook(
      ({ enabled }) => useMentorshipData({ enabled }),
      { initialProps: { enabled: false } },
    );
    expect(result.current.isLoading).toBe(false);

    rerender({ enabled: true });

    expect(result.current.isLoading).toBe(true);
  });

  it("defaults userTimezone to the org timezone before the profile responds", () => {
    getMyProfile.mockReturnValue(new Promise(() => {}));

    const { result } = renderHook(() => useMentorshipData());

    expect(result.current.userTimezone).toBe("America/Los_Angeles");
  });

  it("fetches the profile timezone independent of round selection", async () => {
    mockProfileTimezone("Asia/Shanghai");
    getAllMentorshipRounds.mockReturnValue(new Promise(() => {})); // no round ever resolves

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() =>
      expect(result.current.userTimezone).toBe("Asia/Shanghai"),
    );
  });
});

describe("saveRegistration", () => {
  const MOCK_TODAY = "2026-01-15T00:00:00Z";

  beforeEach(() => {
    vi.clearAllMocks();
    mockProfileTimezone();
    useFeatureFlags.mockReturnValue({ "create-google-meeting": false });
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(MOCK_TODAY));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("should return early and not trigger API when the server reports registration closed", async () => {
    getAllMentorshipRounds.mockResolvedValue({
      data: [
        {
          id: "round-1",
          // Still open by the browser's clock; the server's verdict wins.
          timeline: { onboardingDeadlineAt: "2026-02-01T00:00:00Z" },
        },
      ],
    });
    mockSlots({
      registrationRoundId: "round-1",
      registrationDeadlineAt: "2026-02-01T00:00:00Z",
      isRegistrationOpen: false,
    });
    getMyMentorshipRegistration.mockResolvedValue({
      data: { isRegistered: false, roundPreferences: null },
    });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    await act(async () => {
      await result.current.saveRegistration({
        roundPreferences: { participantRole: "mentee" },
      });
    });

    expect(postMyMentorshipRegistration).not.toHaveBeenCalled();
  });

  it("should call postMyMentorshipRegistration when the server reports registration open", async () => {
    getAllMentorshipRounds.mockResolvedValue({
      data: [
        {
          id: "round-1",
          // Already closed by the browser's clock; the server's verdict wins.
          timeline: { onboardingDeadlineAt: "2026-01-01T00:00:00Z" },
        },
      ],
    });
    mockSlots({
      registrationRoundId: "round-1",
      registrationDeadlineAt: "2026-01-01T00:00:00Z",
      isRegistrationOpen: true,
    });
    getMyMentorshipRegistration.mockResolvedValue({
      data: { isRegistered: false, roundPreferences: null },
    });
    postMyMentorshipRegistration.mockResolvedValue({ success: true });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    const testData = { roundPreferences: { participantRole: "mentee" } };
    await act(async () => {
      await result.current.saveRegistration(testData);
    });

    expect(postMyMentorshipRegistration).toHaveBeenCalledWith(
      "round-1",
      testData,
    );
  });

  // A save is gated on the role the payload actually names -- not on
  // whether anything is open.
  it("refuses a save for a role the user holds no admission for", async () => {
    getAllMentorshipRounds.mockResolvedValue({ data: [{ id: "round-1" }] });
    mockSlots({
      registrationRoundId: "round-1",
      registrationDeadlineAt: "2026-02-01T00:00:00Z",
      isRegistrationOpen: true,
    });
    getMyMentorshipRegistration.mockResolvedValue({
      data: { isRegistered: false, roundPreferences: null },
    });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    await act(async () => {
      await result.current.saveRegistration({
        roundPreferences: { participantRole: "mentor" },
      });
    });

    expect(postMyMentorshipRegistration).not.toHaveBeenCalled();
  });

  it("refuses a save whose payload names no role at all", async () => {
    getAllMentorshipRounds.mockResolvedValue({ data: [{ id: "round-1" }] });
    mockSlots({
      registrationRoundId: "round-1",
      registrationDeadlineAt: "2026-02-01T00:00:00Z",
      isRegistrationOpen: true,
    });
    getMyMentorshipRegistration.mockResolvedValue({
      data: { isRegistered: false, roundPreferences: null },
    });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    await act(async () => {
      await result.current.saveRegistration({ roundPreferences: {} });
    });

    expect(postMyMentorshipRegistration).not.toHaveBeenCalled();
  });
});

describe("registration entries by role", () => {
  const MOCK_TODAY = "2026-01-15T00:00:00Z";
  const PAST = "2026-01-01T00:00:00Z";
  const FUTURE = "2026-02-01T00:00:00Z";

  /**
   * A round the server reports as open or closed with `deadline`. The
   * round's own onboarding date says the opposite by the browser's clock,
   * so the assertion can only pass if the hook took the server's verdict.
   */
  const mockRoundWith = ({ deadline, open }) => {
    getAllMentorshipRounds.mockResolvedValue({
      data: [
        {
          id: "round-1",
          name: "2026 Fall",
          timeline: { onboardingDeadlineAt: open ? PAST : FUTURE },
        },
      ],
    });
    mockSlots({
      registrationRoundId: "round-1",
      registrationRoundName: "2026 Fall",
      registrationDeadlineAt: deadline,
      isRegistrationOpen: open,
    });
  };

  beforeEach(() => {
    vi.clearAllMocks();
    mockProfileTimezone();
    useFeatureFlags.mockReturnValue({ "create-google-meeting": false });
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(MOCK_TODAY));
    // A first-time registrant: registered for nothing, and the role-less
    // read carries no round preferences to settle a role from.
    getMyMentorshipRegistration.mockResolvedValue({
      data: { isRegistered: false, roundPreferences: null },
    });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("offers one entry per eligible role, each gated on the server's verdict", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });

    const { result } = renderHook(() =>
      useMentorshipData({
        enabled: true,
        hiredMentorshipRoles: ["mentor", "mentee"],
      }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.registrationEntries).toEqual([
      { role: "mentor", deadlineAt: FUTURE, isOpen: true },
      { role: "mentee", deadlineAt: FUTURE, isOpen: true },
    ]);
    expect(result.current.registeredRole).toBeNull();
  });

  it("offers a single entry to a single-admission participant", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.registrationEntries).toEqual([
      { role: "mentee", deadlineAt: FUTURE, isOpen: true },
    ]);
  });

  it("offers nothing to someone holding no admission", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });

    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.registrationEntries).toEqual([]);
    expect(result.current.isRegistrationOpen).toBe(false);
  });

  it("collapses to the registered role once the user has registered", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });
    getMyMentorshipRegistration.mockResolvedValue({
      data: {
        isRegistered: true,
        roundPreferences: { participantRole: "mentee", goal: "g" },
      },
    });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor", "mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.registeredRole).toBe("mentee");
    expect(result.current.registrationEntries.map((e) => e.role)).toEqual([
      "mentee",
    ]);
  });

  // A settled role stays reachable read-only after its window shuts.
  it("keeps the registered role's entry after its deadline has passed", async () => {
    mockRoundWith({ deadline: PAST, open: false });
    getMyMentorshipRegistration.mockResolvedValue({
      data: {
        isRegistered: true,
        roundPreferences: { participantRole: "mentee" },
      },
    });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor", "mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.registrationEntries).toEqual([
      { role: "mentee", deadlineAt: PAST, isOpen: false },
    ]);
    expect(result.current.isRegistrationOpen).toBe(false);
  });

  it("asks about the round without naming a role", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor", "mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(getMyMentorshipRegistration).toHaveBeenCalledWith("round-1");
  });

  it("reports registration open for a mentor when the server does", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.isRegistrationOpen).toBe(true);
  });

  it("reports registration open for a mentee when the server does", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.isRegistrationOpen).toBe(true);
  });

  it("reports registration closed when the server does", async () => {
    mockRoundWith({ deadline: PAST, open: false });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.isRegistrationOpen).toBe(false);
  });

  it("exposes the deadline and round name the reminder names", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.registrationDeadlineAt).toBe(FUTURE);
    expect(result.current.regRoundName).toBe("2026 Fall");
  });

  it("reports no deadline when no round is in a registration slot", async () => {
    getAllMentorshipRounds.mockResolvedValue({ data: [] });
    mockSlots({ registrationRoundId: null });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.registrationDeadlineAt).toBeNull();
    expect(result.current.isRegistrationOpen).toBe(false);
    expect(result.current.registrationEntries).toEqual([]);
  });

  it("fetches one role's prefill on demand", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });
    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor", "mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    const prefill = {
      isRegistered: false,
      roundPreferences: { maxPartners: 2 },
    };
    getMyMentorshipRegistration.mockResolvedValueOnce({ data: prefill });

    let loaded;
    await act(async () => {
      loaded = await result.current.loadRegistrationForRole("mentor");
    });

    expect(getMyMentorshipRegistration).toHaveBeenLastCalledWith(
      "round-1",
      "mentor",
    );
    expect(loaded).toEqual(prefill);
  });

  it("returns nothing from loadRegistrationForRole when no round takes registrations", async () => {
    getAllMentorshipRounds.mockResolvedValue({ data: [] });
    mockSlots({ registrationRoundId: null });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    getMyMentorshipRegistration.mockClear();

    let loaded;
    await act(async () => {
      loaded = await result.current.loadRegistrationForRole("mentor");
    });

    expect(loaded).toBeNull();
    expect(getMyMentorshipRegistration).not.toHaveBeenCalled();
  });

  // A save settles the round's role. Until the hook adopts that answer the
  // banner keeps offering the other role's button, and pressing it
  // unmounts the dialog it just opened.
  it("collapses the entries as soon as a save settles the role", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });
    postMyMentorshipRegistration.mockResolvedValue({
      data: {
        isRegistered: true,
        roundPreferences: { participantRole: "mentor" },
      },
    });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor", "mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.registrationEntries).toHaveLength(2);

    await act(async () => {
      await result.current.saveRegistration({
        roundPreferences: { participantRole: "mentor" },
      });
    });

    expect(result.current.registeredRole).toBe("mentor");
    expect(result.current.registrationEntries.map((e) => e.role)).toEqual([
      "mentor",
    ]);
  });

  it("hands the saved registration back to the caller", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });
    const saved = {
      data: {
        isRegistered: true,
        isOnboardingTrainingCompleted: false,
        roundPreferences: { participantRole: "mentor" },
      },
    };
    postMyMentorshipRegistration.mockResolvedValue(saved);

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    let response;
    await act(async () => {
      response = await result.current.saveRegistration({
        roundPreferences: { participantRole: "mentor" },
      });
    });

    expect(response).toEqual(saved);
  });

  // The dialog re-seeds its whole form whenever this function's identity
  // changes, so an unstable one refetches and overwrites what the user is
  // typing on every parent render.
  it("hands out the same loadRegistrationForRole across renders", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });

    const { result, rerender } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor", "mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    const first = result.current.loadRegistrationForRole;
    rerender();
    getMyMentorshipPartners.mockResolvedValue({ data: [] });
    await act(async () => {
      await result.current.loadPastPartners();
    });

    expect(result.current.loadRegistrationForRole).toBe(first);
  });

  // Refreshing after a save settles the round's role, so the other role's
  // entry must stop being offered without waiting for a full reload.
  it("collapses the entries when a refresh reports a new registration", async () => {
    mockRoundWith({ deadline: FUTURE, open: true });

    const { result } = renderHook(() =>
      useMentorshipData({ hiredMentorshipRoles: ["mentor", "mentee"] }),
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.registrationEntries).toHaveLength(2);

    getMyMentorshipRegistration.mockResolvedValueOnce({
      data: {
        isRegistered: true,
        roundPreferences: { participantRole: "mentor" },
      },
    });
    await act(async () => {
      await result.current.refreshRegistration();
    });

    expect(result.current.registeredRole).toBe("mentor");
    expect(result.current.registrationEntries.map((e) => e.role)).toEqual([
      "mentor",
    ]);
  });
});

describe("refreshMeetings", () => {
  const mockRound = { id: "round-1", name: "Spring 2026", requiredMeetings: 5 };

  beforeEach(() => {
    vi.clearAllMocks();
    mockProfileTimezone();
    useFeatureFlags.mockReturnValue({ "create-google-meeting": false });
    getAllMentorshipRounds.mockResolvedValue({ data: [mockRound] });
    mockSlots({ registrationRoundId: null });
    mockSlots({ activeRoundId: "round-1" });
  });

  it("should build partnerMeetingOverview with merged meeting data", async () => {
    getMyMentorshipMeetingLog.mockResolvedValue({
      data: {
        meetingInfo: [
          {
            partnerId: 99,
            participantRole: "Mentee",
            completedMeetingsCount: 1,
            meetingTimeList: [
              {
                meetingId: "m1",
                startDatetime: "2026-03-18T02:00:00Z",
                endDatetime: "2026-03-18T03:00:00Z",
                isCompleted: true,
              },
            ],
          },
        ],
      },
    });
    getMyMentorshipPartners.mockResolvedValue({
      data: [{ id: 99, preferredName: "Alice" }],
    });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() => {
      expect(result.current.participantDetails.roundInfo).not.toBeNull();
    });

    const overview = result.current.participantDetails.partnerMeetingOverview;
    expect(overview).toHaveLength(1);
    expect(overview[0]).toEqual(
      expect.objectContaining({
        partnerId: 99,
        preferredName: "Alice",
        requiredMeetings: 5,
        completedCount: 1,
        completedRate: 20,
      }),
    );
    expect(getMyMentorshipMeetingLog).toHaveBeenCalledWith("round-1");
    expect(getMyMentorshipPartners).toHaveBeenCalledWith("round-1");
  });

  it("should carry the pairing status into the partner overview", async () => {
    // A partner whose pairing ended is still reported by the API, marked.
    // The card needs the mark to label the row and to keep meeting
    // submission pointed at the live pairing.
    getMyMentorshipMeetingLog.mockResolvedValue({
      data: {
        meetingInfo: [
          {
            partnerId: 99,
            participantRole: "Mentee",
            completedMeetingsCount: 3,
          },
          {
            partnerId: 88,
            participantRole: "Mentee",
            completedMeetingsCount: 1,
          },
        ],
      },
    });
    getMyMentorshipPartners.mockResolvedValue({
      data: [
        { id: 99, preferredName: "Alice", isActive: true },
        { id: 88, preferredName: "Bob", isActive: false },
      ],
    });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() => {
      expect(result.current.participantDetails.roundInfo).not.toBeNull();
    });

    const overview = result.current.participantDetails.partnerMeetingOverview;
    expect(overview.map((o) => [o.partnerId, o.isActive])).toEqual([
      [99, true],
      [88, false],
    ]);
  });

  it("should set empty partnerMeetingOverview when no partners are found", async () => {
    getMyMentorshipMeetingLog.mockResolvedValue({ data: { meetingInfo: [] } });
    getMyMentorshipPartners.mockResolvedValue({ data: [] });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() =>
      expect(result.current.participantDetails.roundInfo).not.toBeNull(),
    );

    expect(result.current.participantDetails.partnerMeetingOverview).toEqual(
      [],
    );
  });

  it("should set completedRate to 0 when there are no completed meetings", async () => {
    getMyMentorshipMeetingLog.mockResolvedValue({
      data: {
        meetingInfo: [
          {
            partnerId: 5,
            participantRole: "Mentee",
            completedMeetingsCount: 0,
            meetingTimeList: [],
          },
        ],
      },
    });
    getMyMentorshipPartners.mockResolvedValue({
      data: [{ id: 5, preferredName: "Bob" }],
    });

    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() =>
      expect(
        result.current.participantDetails.partnerMeetingOverview,
      ).toHaveLength(1),
    );

    const overview = result.current.participantDetails.partnerMeetingOverview;
    expect(overview[0].completedCount).toBe(0);
    expect(overview[0].completedRate).toBe(0);
  });

  it("sets userTimezone from the profile response, not the meeting log", async () => {
    mockProfileTimezone("Asia/Shanghai");
    getMyMentorshipMeetingLog.mockResolvedValue({
      data: { meetingInfo: [] },
    });
    getMyMentorshipPartners.mockResolvedValue({ data: [] });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() =>
      expect(result.current.userTimezone).toBe("Asia/Shanghai"),
    );

    expect(getMyProfile).toHaveBeenCalledWith();
  });

  it("should not call getMyMentorshipPartners again when switching back to a cached round", async () => {
    getMyMentorshipMeetingLog.mockResolvedValue({ data: { meetingInfo: [] } });
    getMyMentorshipPartners.mockResolvedValue({
      data: [{ id: 1, preferredName: "Alice" }],
    });

    const switchAndWait = async (roundId) => {
      act(() => result.current.handleRoundChange(roundId));
      await waitFor(() => {
        expect(result.current.selectedRoundId).toBe(roundId);
        expect(result.current.isParticipantCardLoading).toBe(false);
      });
    };

    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    await switchAndWait("round-2");
    await switchAndWait("round-1");

    const round1Calls = getMyMentorshipPartners.mock.calls.filter(
      (c) => c[0] === "round-1",
    );
    expect(round1Calls).toHaveLength(1);
  });

  it("should log an error and stop loading when the API call fails", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    getMyMentorshipMeetingLog.mockRejectedValue(new Error("API Error"));
    getMyMentorshipPartners.mockRejectedValue(new Error("API Error"));

    renderHook(() => useMentorshipData());

    await waitFor(() =>
      expect(consoleSpy).toHaveBeenCalledWith(
        "Failed to fetch meeting log",
        expect.any(Error),
      ),
    );

    expect(consoleSpy).toHaveBeenCalledWith(
      "Failed to fetch meeting log",
      expect.any(Error),
    );
    consoleSpy.mockRestore();
  });

  it("should call V2 API when create-google-meeting flag is on", async () => {
    useFeatureFlags.mockReturnValue({ "create-google-meeting": true });
    getMyMentorshipMeetingsV2.mockResolvedValue({ data: { meetingInfo: [] } });
    getMyMentorshipPartners.mockResolvedValue({ data: [] });

    const { result } = renderHook(() => useMentorshipData());

    await waitFor(() =>
      expect(result.current.participantDetails.roundInfo).not.toBeNull(),
    );

    expect(getMyMentorshipMeetingsV2).toHaveBeenCalledTimes(1);
    expect(getMyMentorshipMeetingsV2).toHaveBeenCalledWith({
      roundId: "round-1",
      includeDetails: false,
    });
    expect(getMyMentorshipMeetingLog).not.toHaveBeenCalled();
  });

  it("ignores a stale round's late response after switching rounds", async () => {
    const round1 = { id: "round-1", name: "R1", requiredMeetings: 5 };
    const round2 = { id: "round-2", name: "R2", requiredMeetings: 5 };
    mockSlots({ activeRoundId: "round-1" });
    getAllMentorshipRounds.mockResolvedValue({ data: [round1, round2] });
    getMyMentorshipMeetingLog.mockResolvedValue({ data: { meetingInfo: [] } });

    // Control partner resolution per round so round-1 (the round we leave)
    // resolves AFTER round-2 (the round we switch to).
    const resolvers = {};
    getMyMentorshipPartners.mockImplementation((roundId) => {
      return new Promise((resolve) => {
        resolvers[roundId] = resolve;
      });
    });

    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() => expect(resolvers["round-1"]).toBeDefined());

    // Switch to round-2 before round-1's partners come back.
    act(() => result.current.handleRoundChange("round-2"));
    await waitFor(() => expect(resolvers["round-2"]).toBeDefined());

    // Newer round (round-2) resolves first and renders.
    await act(async () => {
      resolvers["round-2"]({ data: [{ id: 2, preferredName: "Bob" }] });
    });
    // Stale round (round-1) resolves last — it must NOT overwrite round-2.
    await act(async () => {
      resolvers["round-1"]({ data: [{ id: 1, preferredName: "Alice" }] });
    });

    const overview = result.current.participantDetails.partnerMeetingOverview;
    expect(overview).toHaveLength(1);
    expect(overview[0].preferredName).toBe("Bob");
  });

  it("clears loading state after a StrictMode remount", async () => {
    const round1 = { id: "round-1", name: "R1", requiredMeetings: 5 };
    mockSlots({ activeRoundId: "round-1" });
    getAllMentorshipRounds.mockResolvedValue({ data: [round1] });
    getMyMentorshipMeetingLog.mockResolvedValue({ data: { meetingInfo: [] } });
    getMyMentorshipPartners.mockResolvedValue({
      data: [{ id: 1, preferredName: "Alice" }],
    });

    const { result } = renderHook(() => useMentorshipData(), {
      wrapper: ({ children }) =>
        React.createElement(React.StrictMode, null, children),
    });

    await waitFor(() =>
      expect(result.current.isParticipantCardLoading).toBe(false),
    );
  });
});

describe("handleRoundChange", () => {
  const mockRound = { id: "round-1", requiredMeetings: 3 };

  beforeEach(() => {
    vi.clearAllMocks();
    mockProfileTimezone();
    useFeatureFlags.mockReturnValue({ "create-google-meeting": false });
    getAllMentorshipRounds.mockResolvedValue({ data: [mockRound] });
    mockSlots({ registrationRoundId: null });
    mockSlots({ activeRoundId: "round-1" });
    getMyMentorshipMeetingLog.mockResolvedValue({ data: { meetingInfo: [] } });
    getMyMentorshipPartners.mockResolvedValue({ data: [] });
  });

  it("should update selectedRoundId when a different round is selected", async () => {
    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() =>
      expect(result.current.participantDetails.roundInfo).not.toBeNull(),
    );

    act(() => {
      result.current.handleRoundChange("round-2");
    });

    expect(result.current.selectedRoundId).toBe("round-2");
  });

  it("should clear participantDetails immediately when switching to a different round", async () => {
    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() =>
      expect(result.current.participantDetails.roundInfo).not.toBeNull(),
    );

    act(() => {
      result.current.handleRoundChange("round-2");
    });

    // Stale data should be cleared right away before the new round loads
    expect(result.current.participantDetails.partnerMeetingOverview).toEqual(
      [],
    );
    expect(result.current.participantDetails.participantRole).toBeNull();
  });

  it("should not clear participantDetails when the same round is re-selected", async () => {
    getMyMentorshipPartners.mockResolvedValue({
      data: [{ id: 1, preferredName: "Alice" }],
    });

    const { result } = renderHook(() => useMentorshipData());
    await waitFor(() =>
      expect(
        result.current.participantDetails.partnerMeetingOverview,
      ).toHaveLength(1),
    );

    const detailsBefore = result.current.participantDetails;

    act(() => {
      result.current.handleRoundChange("round-1");
    });

    expect(result.current.participantDetails).toEqual(detailsBefore);
  });
});
