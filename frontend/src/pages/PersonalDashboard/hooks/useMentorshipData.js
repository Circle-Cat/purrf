import {
  getAllMentorshipRounds,
  getMentorshipRoundSlots,
  getMyMentorshipPartners,
  getMyMentorshipRegistration,
  postMyMentorshipRegistration,
  getMyMentorshipMatchResult,
  getMyMentorshipMeetingLog,
} from "@/api/mentorshipApi";
import { getMyMentorshipMeetingsV2 } from "@/api/meetingApi";
import { getMyProfile } from "@/api/profileApi";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { useRequestGuard } from "@/hooks/useRequestGuard";
import { FEATURE_FLAGS } from "@/constants/FeatureFlags";
import { MatchStatus } from "@/constants/matchStatus";

// Default profile timezone for newly created users.
const DEFAULT_TIMEZONE = "America/Los_Angeles";

/**
 * React hook for loading and managing mentorship-related data
 * for the Personal Dashboard.
 *
 * Responsibilities:
 * - Fetch all mentorship rounds and determine current registration
 *   and feedback slots.
 * - Load the current user's registration data for the active round.
 * - Lazily load past mentorship partners.
 * - Provide helpers for saving registration data.
 *
 * This hook encapsulates business rules around:
 * - which round is currently actionable
 * - whether registration or feedback actions are enabled
 *
 * @param {{enabled?: boolean, hiredMentorshipRoles?: Array<"mentor"|"mentee">}} params -
 *   `hiredMentorshipRoles` lists every role the user's admissions qualify
 *   them to register under. Every role's registration closes at the round's
 *   onboarding deadline.
 * @returns {{
 *   regRoundId: string | null,
 *   regRoundName: string,
 *   registrationEntries: Array<{role: string, deadlineAt: string|null, isOpen: boolean}>,
 *   registeredRole: "mentor" | "mentee" | null,
 *   isRegistrationOpen: boolean,
 *   registrationDeadlineAt: string | null,
 *   isFeedbackEnabled: boolean,
 *   registration: Object | null,
 *   loadRegistrationForRole: (role: string) => Promise<Object | null>,
 *   saveRegistration: (data: Object) => Promise<any> | undefined,
 *   isLoading: boolean,
 *   isPartnersLoading: boolean,
 *   loadPastPartners: () => Promise<void>,
 *   userTimezone: string
 * }}
 */
export const useMentorshipData = ({
  enabled = true,
  hiredMentorshipRoles = [],
} = {}) => {
  const flags = useFeatureFlags();
  const useV2Meetings = !!flags[FEATURE_FLAGS.CREATE_GOOGLE_MEETING];

  const [roundStatus, setRoundStatus] = useState({
    regRoundId: null,
    isFeedbackEnabled: false,
    matchResultRoundName: "",
    canViewMatch: false,
  });
  // One entry per role the user may register under. They share the round's
  // registration deadline, but the role a registration settles is kept.
  const [roleEntries, setRoleEntries] = useState([]);
  const [regRoundName, setRegRoundName] = useState("");
  const [matchResult, setMatchResult] = useState(null);
  // Current user's registration data for the active round
  const [registration, setRegistration] = useState(null);

  // Loading state for initial mentorship data, derived during render
  // rather than set from the effect. Which fetch the data in state
  // belongs to is what actually decides it, so being enabled -- or
  // handed a different set of roles -- reports loading on the very render
  // that does it. Raising the flag from the effect instead is one commit too
  // late: sibling hooks in the same commit have already read the stale
  // `false` and taken the empty initial state, no open round and no
  // deadline, for a finished answer.
  //
  // The parent may hand over a fresh array on every render, so the fetch
  // is keyed on what the roles are, not on which array object carries
  // them.
  const rolesKey = hiredMentorshipRoles.join(",");
  const eligibleRoles = useMemo(
    () => (rolesKey ? rolesKey.split(",") : []),
    [rolesKey],
  );
  // Bumped by a retry after the first load failed, so the same roles fetch
  // again and report loading meanwhile.
  const [loadAttempt, setLoadAttempt] = useState(0);
  const requestKey = enabled ? `roles:${rolesKey}:${loadAttempt}` : null;
  const [fetchState, setFetchState] = useState({
    key: requestKey,
    isSettled: false,
  });
  if (fetchState.key !== requestKey) {
    setFetchState({ key: requestKey, isSettled: false });
  }
  const isLoading = enabled && !fetchState.isSettled;
  // A failed load leaves the participant card's data empty, which it would
  // otherwise read as the user not taking part in the round.
  const [initialLoadFailed, setInitialLoadFailed] = useState(false);
  const [meetingsLoadFailed, setMeetingsLoadFailed] = useState(false);

  // Cached list of past mentorship partners
  const [pastPartners, setPastPartners] = useState([]);

  // Loading state for user profile timezone
  const [userTimezone, setUserTimezone] = useState(DEFAULT_TIMEZONE);

  // Loading state for partners data
  const [isPartnersLoading, setIsPartnersLoading] = useState(false);

  // Round Selector
  const [roundSelectionData, setRoundSelectionData] = useState({
    sortedRounds: [],
    activeRoundId: null,
  });
  const [participantDetails, setParticipantDetails] = useState({
    roundInfo: null,
    partnerMeetingOverview: [],
    participantRole: null,
  });
  const [selectedRoundId, setSelectedRoundId] = useState(null);
  // Loading state for meeting log
  const [isMeetingsLoading, setIsMeetingsLoading] = useState(false);
  // Cache for partners data per round, reset on page mount
  const partnersCacheRef = useRef({});
  // Guards refreshMeetings against stale-round responses and unmount updates.
  const { begin, isCurrent } = useRequestGuard();

  /**
   * refreshRegistration
   *
   * Refreshes the current user's registration data if the registration round ID (`regRoundId`) is available.
   * It fetches the registration data associated with the current round and updates the `registration` state.
   * If the `regRoundId` is not set, no API call is made.
   *
   * @returns {Promise<void>} - A promise that resolves when the registration data has been refreshed or an error occurs.
   */
  const refreshRegistration = async () => {
    if (!roundStatus.regRoundId) return;
    try {
      const { data: regData } = await getMyMentorshipRegistration(
        roundStatus.regRoundId,
      );
      setRegistration(regData);
    } catch (err) {
      console.error("Failed to refresh registration", err);
    }
  };

  /**
   * useEffect to initialize and load mentorship data.
   *
   * This effect is run once when the component is mounted. It fetches the available mentorship rounds, calculates
   * the mentorship slot status, and then fetches the user's registration data for the active round (if any).
   * It marks the request settled once the data has been fetched (or an error has occurred), which is what
   * resolves `isLoading` to `false`.
   *
   * @returns {void}
   */
  useEffect(() => {
    if (!enabled) return;

    const fetchData = async () => {
      setInitialLoadFailed(false);
      try {
        // The server decides which round is current and whether it is
        // open, on its own clock; the round list only supplies the rounds
        // to show, already ordered and carrying their status.
        const [{ data: rounds }, { data: slots }] = await Promise.all([
          getAllMentorshipRounds(),
          getMentorshipRoundSlots(),
        ]);

        const status = {
          regRoundId: slots?.registrationRoundId ?? null,
          isFeedbackEnabled: Boolean(slots?.isFeedbackEnabled),
          matchResultRoundName: slots?.registrationRoundName ?? "",
          canViewMatch: Boolean(slots?.canViewMatch),
        };
        setRoundStatus(status);

        // If there is an actionable round, fetch the user's registration data
        // Note: registration data is fetched based on the registration slot first
        if (status.regRoundId) {
          // Role-less: answers "am I registered for this round, and as
          // what". The per-role form prefill is fetched when a dialog
          // opens, by loadRegistrationForRole.
          const { data: regData } = await getMyMentorshipRegistration(
            status.regRoundId,
          );
          setRegistration(regData);

          setRegRoundName(slots.registrationRoundName ?? "");
          const deadlineAt = slots.registrationDeadlineAt ?? null;
          const isOpen = Boolean(slots.isRegistrationOpen);
          setRoleEntries(
            eligibleRoles.map((role) => ({ role, deadlineAt, isOpen })),
          );

          if (regData && regData.isRegistered) {
            try {
              const { data: matchData } = await getMyMentorshipMatchResult(
                status.regRoundId,
              );
              setMatchResult(matchData);
            } catch (matchErr) {
              console.error("Failed to fetch match result", matchErr);
            }
          } else {
            setMatchResult(null);
          }
        }

        const selectionData = {
          sortedRounds: rounds ?? [],
          activeRoundId: slots?.activeRoundId ?? null,
        };
        setRoundSelectionData(selectionData);

        if (selectionData.activeRoundId) {
          setSelectedRoundId(selectionData.activeRoundId);
          setIsMeetingsLoading(true);
        }
      } catch (err) {
        console.error("Failed to fetch mentorship data", err);
        setInitialLoadFailed(true);
      } finally {
        // Tagged with the request it answers: a response that arrives
        // after the roles changed settles nothing, and the next render
        // notices the mismatch and goes back to loading.
        setFetchState({ key: requestKey, isSettled: true });
      }
    };

    fetchData();
  }, [enabled, eligibleRoles, requestKey]);

  // A registration settles the round's role, so the role it names is the
  // only entry left to act on -- read-only once its window has shut. The
  // fallback keeps that read-only view reachable even when the settled role
  // is not among the roles the user's admissions list.
  const registeredRole = registration?.isRegistered
    ? (registration?.roundPreferences?.participantRole ?? null)
    : null;
  const registrationEntries = registeredRole
    ? [
        roleEntries.find((entry) => entry.role === registeredRole) ?? {
          role: registeredRole,
          deadlineAt: null,
          isOpen: false,
        },
      ]
    : roleEntries;

  const activeEntry =
    registrationEntries.find((entry) => entry.isOpen) ??
    registrationEntries[0] ??
    null;
  const registrationDeadlineAt = activeEntry?.deadlineAt ?? null;
  const isRegistrationOpen = Boolean(activeEntry?.isOpen);

  /**
   * Fetch the registration form for one role, used when a registration
   * dialog opens for a user who has not registered yet.
   *
   * Its identity is held stable across renders: the dialog re-seeds every
   * field of its form when this changes, which would overwrite whatever
   * the user has typed.
   *
   * @param {"mentor"|"mentee"} role - Role whose form to prefill.
   * @returns {Promise<Object|null>} The RegistrationDto, or null when no
   *   round is taking registrations.
   */
  const loadRegistrationForRole = useCallback(
    async (role) => {
      if (!roundStatus.regRoundId) return null;
      const { data } = await getMyMentorshipRegistration(
        roundStatus.regRoundId,
        role,
      );
      return data;
    },
    [roundStatus.regRoundId],
  );

  // Fetch the profile timezone independently so it's available on mount.
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;

    getMyProfile()
      .then(({ data }) => {
        if (cancelled) return;
        const timezone = data?.profile?.user?.timezone;
        if (timezone) setUserTimezone(timezone);
      })
      .catch((err) => {
        console.error("Failed to fetch profile timezone", err);
      });

    return () => {
      cancelled = true;
    };
  }, [enabled]);

  /**
   * Lazily load the user's past mentorship partners.
   *
   * @returns {Promise<void>}
   */
  const loadPastPartners = async () => {
    setIsPartnersLoading(true);
    try {
      const { data: allPastPartners } = await getMyMentorshipPartners();
      setPastPartners(allPastPartners || []);
    } catch (err) {
      console.error("Failed to fetch partners data", err);
    } finally {
      setIsPartnersLoading(false);
    }
  };

  /**
   * Save or update the user's mentorship registration.
   *
   * This operation is only allowed when:
   * - a valid registration round exists
   * - the window of the role the payload names is currently open
   *
   * A successful save is adopted as the current registration.
   *
   * @param {Object} data - Registration payload submitted by the user.
   * @returns {Promise<any> | undefined} API response when saved, or undefined if not allowed.
   */
  const saveRegistration = async (data) => {
    // Gated on the entry of the role being registered: a role the user
    // holds no admission for has none.
    const role = data?.roundPreferences?.participantRole;
    const entry = registrationEntries.find((e) => e.role === role);
    if (!roundStatus.regRoundId || !entry?.isOpen) return;
    const response = await postMyMentorshipRegistration(
      roundStatus.regRoundId,
      data,
    );
    // The POST answers with the saved registration. Adopting it settles
    // the round's role here and now, so the other role's entry point
    // stops being offered the moment the save lands -- pressing it would
    // otherwise unmount the dialog it just opened.
    if (response?.data) setRegistration(response.data);
    return response;
  };

  const handleRoundChange = useCallback(
    (id) => {
      if (id !== selectedRoundId) {
        setParticipantDetails({
          roundInfo: null,
          partnerMeetingOverview: [],
          participantRole: null,
        });
        setIsMeetingsLoading(true);
      }
      setSelectedRoundId(id);
    },
    [selectedRoundId],
  );

  const refreshMeetings = useCallback(async () => {
    if (!selectedRoundId) return;
    const seq = begin();
    setIsMeetingsLoading(true);
    setMeetingsLoadFailed(false);

    try {
      const [{ data: meetingLog }, { data: partnersInfo }] = await Promise.all([
        useV2Meetings
          ? getMyMentorshipMeetingsV2({
              roundId: selectedRoundId,
              includeDetails: false,
            })
          : getMyMentorshipMeetingLog(selectedRoundId),
        partnersCacheRef.current[selectedRoundId]
          ? Promise.resolve({ data: partnersCacheRef.current[selectedRoundId] })
          : getMyMentorshipPartners(selectedRoundId),
      ]);

      // A newer round was selected while this request was in flight — drop the
      // stale response so it can't overwrite the current round's data.
      if (!isCurrent(seq)) return;

      partnersCacheRef.current[selectedRoundId] ??= partnersInfo;

      const currentRound = roundSelectionData.sortedRounds.find(
        (r) => r.id.toString() === selectedRoundId.toString(),
      );

      if (!partnersInfo || partnersInfo.length === 0) {
        const isRegistrationRound =
          selectedRoundId?.toString() === roundStatus.regRoundId?.toString();
        // The registration and match result loaded on mount are the
        // registration round's only; any other round has to be asked about
        // on its own. Its match status also says whether the user left.
        let isRegistered = registration?.isRegistered === true;
        let matchStatus = isRegistered
          ? (matchResult?.currentStatus ?? null)
          : null;
        if (!isRegistrationRound) {
          try {
            const { data } = await getMyMentorshipMatchResult(selectedRoundId);
            matchStatus = data?.currentStatus ?? null;
            isRegistered =
              matchStatus !== null && matchStatus !== MatchStatus.UNREGISTERED;
          } catch (err) {
            console.error("Failed to fetch match result for round", err);
            // Unknown, not unregistered: saying they sat the round out
            // would be a guess.
            if (isCurrent(seq)) setMeetingsLoadFailed(true);
            return;
          }
          if (!isCurrent(seq)) return;
        }
        setParticipantDetails({
          roundInfo: currentRound,
          partnerMeetingOverview: [],
          participantRole: null,
          isRegistered,
          isRegistrationRound,
          matchStatus,
        });
        return;
      }

      const requiredMeetings = currentRound?.requiredMeetings ?? 0;
      const partnerMeeting = (partnersInfo || []).map((partner) => {
        const info = meetingLog?.meetingInfo?.find(
          (i) => i.partnerId.toString() === partner.id.toString(),
        );
        const completedCount = info?.completedMeetingsCount ?? 0;
        const completedRate =
          requiredMeetings > 0
            ? Math.round((completedCount / requiredMeetings) * 100)
            : 0;

        return {
          partnerId: partner.id,
          preferredName: partner.preferredName,
          firstName: partner.firstName,
          lastName: partner.lastName,
          partnerEmail: partner.primaryEmail,
          requiredMeetings,
          completedCount,
          completedRate,
          meetingTimeList: info?.meetingTimeList || [],
          participantRole: info?.participantRole,
          isActive: partner.isActive,
        };
      });

      const globalParticipantRole =
        partnerMeeting?.[0]?.participantRole ?? null;

      setParticipantDetails({
        roundInfo: currentRound,
        partnerMeetingOverview: partnerMeeting,
        participantRole: globalParticipantRole,
      });
    } catch (MeetingErr) {
      console.error("Failed to fetch meeting log", MeetingErr);
      if (isCurrent(seq)) setMeetingsLoadFailed(true);
    } finally {
      // Only the latest in-flight request controls the loading flag.
      if (isCurrent(seq)) {
        setIsMeetingsLoading(false);
      }
    }
  }, [
    selectedRoundId,
    roundSelectionData.sortedRounds,
    roundStatus.regRoundId,
    registration?.isRegistered,
    matchResult?.currentStatus,
  ]);

  useEffect(() => {
    if (!selectedRoundId) {
      setParticipantDetails({
        roundInfo: null,
        partnerMeetingOverview: [],
        participantRole: null,
      });
      return;
    }
    refreshMeetings();
  }, [selectedRoundId, refreshMeetings]);

  return {
    ...roundStatus,
    isRegistrationOpen,
    registrationDeadlineAt,
    regRoundName,
    // registration
    registration,
    registrationEntries,
    registeredRole,
    loadRegistrationForRole,
    saveRegistration,
    refreshRegistration,
    // loading states
    isLoading,
    isParticipantCardLoading: isLoading || isMeetingsLoading,
    participantCardLoadFailed: initialLoadFailed || meetingsLoadFailed,
    // The rounds themselves failed: fetch them again. Otherwise only the
    // selected round's meetings did.
    retryParticipantCard: initialLoadFailed
      ? () => setLoadAttempt((n) => n + 1)
      : refreshMeetings,
    isPartnersLoading,
    // partner history
    loadPastPartners,
    pastPartners,
    // match result
    matchResult,
    // round selector for participant card
    selectedRoundId,
    roundSelectionData,
    handleRoundChange,
    // meeting
    refreshMeetings,
    participantDetails,
    // user profile timezone
    userTimezone,
  };
};
