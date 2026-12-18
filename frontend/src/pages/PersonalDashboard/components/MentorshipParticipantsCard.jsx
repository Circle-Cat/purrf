import { useState } from "react";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatInTz, formatDateTimeWithZone } from "@/utils/dateTime";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { FEATURE_FLAGS } from "@/constants/FeatureFlags";
import { MatchStatus } from "@/constants/matchStatus";
import { GraduationCap, User } from "lucide-react";
import { toast } from "sonner";
import { deleteMeeting, rescheduleMeeting } from "@/api/meetingApi";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import MeetingManagementDialog from "@/pages/PersonalDashboard/components/MeetingManagementDialog";
import { userDisplayName } from "@/utils/userName";
import MeetingOverviewCard from "@/pages/PersonalDashboard/components/MeetingOverviewCard";
import MeetingRescheduleDialog from "@/pages/PersonalDashboard/components/MeetingRescheduleDialog";
import MentorshipFeedbackDialog from "@/pages/PersonalDashboard/components/MentorshipFeedbackDialog";
import { MentorshipParticipantRoles } from "@/constants/MentorshipParticipantRoles";
import { MentorshipRoundStatus } from "@/constants/MentorshipRoundStatus";

/**
 * Displays the current user's mentorship participation for a selected round.
 *
 * - Show role, round details, and per-partner meeting overview via MeetingOverviewCard.
 * - Provide a round selector to switch between rounds.
 * - Host the meeting entry point, which sits beside the round selector that
 *   governs it rather than elsewhere on the page.
 *
 * @param {{
 *   roundSelectionData: { sortedRounds: Array },
 *   selectedRoundId: string | number | null,
 *   onRoundChange: (id: string) => void,
 *   isParticipantCardLoading: boolean,
 *   participantDetails: {
 *     roundInfo: Object | null,
 *     partnerMeetingOverview: Array,
 *     participantRole: string | null,
 *     isRegistered?: boolean,
 *     isRegistrationRound?: boolean,
 *     matchStatus?: string | null
 *   },
 *   refreshMeetings: () => void,
 *   isRegistrationOpen?: boolean,
 *   loadFailed?: boolean,
 *   onRetry?: () => void
 * }} props - `isRegistrationRound` is whether the selected round is the one
 *   taking registrations; with `isRegistrationOpen` it decides whether the
 *   empty state points the viewer at the banner's register button.
 *   `matchStatus` is the viewer's MatchStatus in that round, or null.
 */
export default function MentorshipParticipantsCard({
  roundSelectionData,
  selectedRoundId,
  onRoundChange,
  isParticipantCardLoading,
  participantDetails,
  refreshMeetings,
  userTimezone,
  isRegistrationOpen = false,
  loadFailed = false,
  onRetry,
}) {
  // The meeting awaiting a new slot, and which partner's row it came from.
  // `meetingToReschedule` is a `meetingTimeList` entry, which carries only
  // `meetingId`, `startDatetime`, `endDatetime`, `isCompleted`, and
  // `meetLink` -- no partner id -- so the partner has to be remembered
  // separately from whichever row's "Reschedule" was clicked.
  const [meetingToReschedule, setMeetingToReschedule] = useState(null);
  const [reschedulePartnerId, setReschedulePartnerId] = useState(null);
  const [isReschedulingMeeting, setIsReschedulingMeeting] = useState(false);

  const { roundInfo, partnerMeetingOverview, participantRole } =
    participantDetails || {};
  const {
    [FEATURE_FLAGS.MANUAL_SUBMIT_MEETING]: manualSubmitMeeting,
    [FEATURE_FLAGS.CREATE_GOOGLE_MEETING]: createGoogleMeeting,
  } = useFeatureFlags();
  const isMentee =
    participantRole?.toLowerCase() === MentorshipParticipantRoles.MENTEE;
  const canSubmitMeeting = isMentee && manualSubmitMeeting;

  const formatDt = (utcStr) => formatInTz(utcStr, userTimezone, "yyyy-MM-dd");

  const hasParticipation =
    !isParticipantCardLoading &&
    partnerMeetingOverview?.length > 0 &&
    participantRole;

  // A pairing that ended -- the mentor changed mid-round, or the partner left
  // the program -- still belongs on the card: the meetings held with them are
  // this user's participation. It is not somewhere new meetings can go, so
  // only the live pairings are candidates for submission.
  const livePairings = (partnerMeetingOverview || []).filter(
    (overview) => overview.isActive !== false,
  );

  // The submission modal is one per round rather than one per partner, so it
  // can only name a partner while there is exactly one to name -- a mentee and
  // their current mentor. Any other count leaves the target pair ambiguous, so
  // submission is withheld rather than guessing which partner the meeting was
  // held with.
  const submissionPartnerId =
    livePairings.length === 1 ? livePairings[0].partnerId : null;

  // Logging stays open a little past the meetings deadline; booking a new
  // meeting needs a round that is still running, which is a different
  // question -- keeping the two reasons apart is what lets the entry point
  // stay reachable for one while the other is closed. The server decides
  // and enforces the logging cutoff on its own clock; booking is gated here
  // only. A round list without the verdict (before a round is loaded, or
  // from a backend that predates it) closes nothing and leaves the server
  // to refuse.
  const isLoggingClosed = roundInfo?.isMeetingLogOpen === false;
  const logUnavailableReason = isLoggingClosed
    ? "Logging meetings for this round has closed."
    : !hasParticipation || submissionPartnerId == null
      ? "No single active pairing to log a meeting against."
      : null;

  const selectedRound = roundSelectionData?.sortedRounds?.find(
    (round) => Number(round.id) === Number(selectedRoundId),
  );
  // A finished round is looked back on, so its empty state speaks in the past.
  const isPastRound = selectedRound?.status === MentorshipRoundStatus.COMPLETED;
  // Leaving a round keeps its registration on file, so the match status is
  // read before it. Rejected covers a turned-down application, a block and
  // leaving alike, so it names no reason.
  const matchStatus = participantDetails?.matchStatus;
  const emptyStateMessage =
    matchStatus === MatchStatus.WITHDRAWN
      ? isPastRound
        ? "You withdrew from this round."
        : "You've withdrawn from this round."
      : matchStatus === MatchStatus.REJECTED
        ? isPastRound
          ? "You didn't take part in this round."
          : "You aren't taking part in this round."
        : isPastRound
          ? participantDetails?.isRegistered
            ? "You registered for this round but weren't matched."
            : "You didn't take part in this round."
          : participantDetails?.isRegistered
            ? "You are registered for this round but have not been matched yet."
            : participantDetails?.isRegistrationRound && isRegistrationOpen
              ? "Register for this round from the banner above to get matched with a partner."
              : "You're not taking part in this round. When registration for a round opens, you can register from this page.";
  // Booking needs a live partner as well as a running round; the dialog's
  // partner list already leaves ended pairings out, so with none left the
  // entry point says why instead of opening onto an empty list.
  const scheduleUnavailableReason =
    selectedRound?.status !== MentorshipRoundStatus.ACTIVE
      ? "No active mentorship round"
      : livePairings.length === 0
        ? "No active pairing this round."
        : null;

  // Covers both an admin ending the pair and the member leaving the round:
  // the card cannot tell them apart, and the sentence is true of either.
  const allPairingsEnded =
    partnerMeetingOverview?.length > 0 && livePairings.length === 0;

  // Past the closing date the dialog stays reachable but read-only, so people
  // can still look back at what they submitted. As with logging, a missing
  // verdict hides and locks nothing.
  const showFeedback = Boolean(
    hasParticipation && roundInfo && roundInfo.isFeedbackOpen !== false,
  );
  const isFeedbackEditable = roundInfo?.isFeedbackEditable !== false;
  const feedbackDeadlineText = roundInfo?.feedbackClosesAt
    ? formatDateTimeWithZone(roundInfo.feedbackClosesAt, userTimezone)
    : null;

  // Cancelling and rescheduling are offered on the same terms as booking: all
  // three go through Google, so the flag that gates creating a meeting gates
  // managing one.
  const canManageMeetings = Boolean(createGoogleMeeting);

  /**
   * Cancel one meeting held with a partner, then refresh the round's meetings
   * so the list reflects what is left.
   *
   * @param {string | number} partnerId - Partner the meeting was booked with.
   * @param {{meetingId: string}} meeting - Meeting to cancel.
   * @returns {Promise<void>}
   */
  const handleCancelMeeting = async (partnerId, meeting) => {
    try {
      await deleteMeeting(meeting.meetingId, selectedRoundId, partnerId);
      toast.success("Meeting cancelled successfully!");
      await refreshMeetings?.();
    } catch (error) {
      console.error("Failed to cancel meeting:", error);
      // The server says why it refused -- a meeting already held, a round
      // closed -- which is what the member needs to know.
      toast.error(
        error?.response?.data?.message ?? "Failed to cancel the meeting.",
      );
    }
  };

  /**
   * Move the pending meeting to the slot collected by the reschedule dialog,
   * then refresh the round's meetings so the list reflects the new time.
   *
   * @param {{date: string, startTime: string, durationMinutes: number,
   *   timezone: string}} slot - Wall-clock slot chosen in the dialog.
   * @returns {Promise<void>}
   */
  const handleRescheduleMeeting = async ({
    date,
    startTime,
    durationMinutes,
    timezone,
  }) => {
    setIsReschedulingMeeting(true);
    try {
      await rescheduleMeeting(meetingToReschedule.meetingId, {
        round_id: selectedRoundId,
        partner_id: reschedulePartnerId,
        timezone,
        start_date: date,
        start_time: startTime,
        duration_minutes: durationMinutes,
      });
      toast.success("Meeting rescheduled successfully!");
      setMeetingToReschedule(null);
      await refreshMeetings?.();
    } catch (error) {
      console.error("Failed to reschedule meeting:", error);
      toast.error(
        error?.response?.data?.message ?? "Failed to reschedule the meeting.",
      );
    } finally {
      setIsReschedulingMeeting(false);
    }
  };

  const getRoleIcon = (participantRole) => {
    return participantRole?.toLowerCase() ===
      MentorshipParticipantRoles.MENTOR ? (
      <GraduationCap className="h-4 w-4" />
    ) : (
      <User className="h-4 w-4" />
    );
  };

  return (
    <Card className="mt-6">
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle>Mentorship Participation</CardTitle>
          <div className="flex items-center gap-2">
            <MeetingManagementDialog
              roundId={selectedRoundId}
              canSchedule={Boolean(createGoogleMeeting)}
              scheduleUnavailableReason={scheduleUnavailableReason}
              canLogPast={canSubmitMeeting}
              logPartnerId={submissionPartnerId}
              logExistingMeetings={
                submissionPartnerId == null
                  ? []
                  : livePairings[0].meetingTimeList || []
              }
              logUnavailableReason={logUnavailableReason}
              userTimezone={userTimezone}
              onBooked={refreshMeetings}
              onLogged={refreshMeetings}
            />
            {showFeedback && (
              <MentorshipFeedbackDialog
                roundId={selectedRoundId}
                roundName={roundInfo?.name}
                isEditable={isFeedbackEditable}
                feedbackDeadlineText={feedbackDeadlineText}
              />
            )}
            <Select
              value={selectedRoundId?.toString() || ""}
              onValueChange={onRoundChange}
              disabled={false}
            >
              <SelectTrigger className="w-[250px] bg-gray-50 border-none">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {roundSelectionData?.sortedRounds?.map((round) => (
                  <SelectItem key={round.id} value={round.id.toString()}>
                    {round.name}
                    {round.status === MentorshipRoundStatus.ACTIVE
                      ? " (Current)"
                      : ""}
                    {round.status === MentorshipRoundStatus.UPCOMING
                      ? " (Upcoming)"
                      : ""}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
      </CardHeader>

      <CardContent>
        {isParticipantCardLoading ? (
          <div className="py-10 text-center text-gray-500">
            Loading participation data...
          </div>
        ) : loadFailed ? (
          // What is held is empty, not an answer: shown as one, it would
          // tell a paired member they are not taking part.
          <div className="flex flex-col items-start gap-3">
            <p className="m-0 text-sm text-muted-foreground">
              Couldn't load your participation data.
            </p>
            <Button onClick={onRetry}>Retry</Button>
          </div>
        ) : !hasParticipation ? (
          <div className="text-center py-8 text-gray-500">
            <GraduationCap className="h-12 w-12 mx-auto mb-3 text-gray-400" />
            {emptyStateMessage}
          </div>
        ) : (
          <>
            <div className="flex items-start justify-between pb-6 border-b">
              <div className="flex-1">
                <h4 className="flex items-center gap-2 mb-2 text-lg font-semibold">
                  {getRoleIcon(participantRole)}
                  {roundInfo?.name}
                </h4>
                <div className="space-y-1 text-sm text-gray-600">
                  <p>
                    <span className="font-medium">Role:</span>{" "}
                    {participantRole
                      ? participantRole.charAt(0).toUpperCase() +
                        participantRole.slice(1).toLowerCase()
                      : null}
                  </p>
                  <p>
                    <span className="font-medium">Duration:</span>{" "}
                    {formatDt(
                      roundInfo?.timeline?.matchNotificationAt ??
                        roundInfo?.timeline?.promotionStartAt,
                    )}{" "}
                    to{" "}
                    {formatDt(
                      roundInfo?.timeline?.meetingsCompletionDeadlineAt,
                    )}{" "}
                    {userTimezone}
                  </p>
                  {allPairingsEnded && (
                    <p className="font-medium text-amber-600">
                      Your pairing for this round has ended.
                    </p>
                  )}
                </div>
              </div>
            </div>

            <div className="divide-y">
              {partnerMeetingOverview.map((overview) => (
                <div key={overview.partnerId} className="py-6 last:pb-0">
                  <p className="text-sm text-gray-600 mb-2">
                    <span className="font-medium">
                      {overview.participantRole?.toLowerCase() ===
                      MentorshipParticipantRoles.MENTEE
                        ? "Mentor"
                        : "Mentee"}
                      :
                    </span>{" "}
                    {overview.partnerEmail ? (
                      <a
                        href={`mailto:${overview.partnerEmail}`}
                        className="text-primary underline hover:opacity-80"
                      >
                        {userDisplayName(overview)}
                      </a>
                    ) : (
                      userDisplayName(overview)
                    )}
                    {overview.isActive === false && (
                      <Badge
                        variant="outline"
                        className="ml-2 font-normal align-middle border-amber-200 bg-amber-50 text-amber-600"
                      >
                        Ended
                      </Badge>
                    )}
                  </p>
                  <MeetingOverviewCard
                    overview={overview}
                    userTimezone={userTimezone}
                    showMeetingList={
                      roundInfo?.status === MentorshipRoundStatus.ACTIVE
                    }
                    canManageMeetings={canManageMeetings}
                    onDeleteMeeting={(meeting) =>
                      handleCancelMeeting(overview.partnerId, meeting)
                    }
                    onRescheduleMeeting={(meeting) => {
                      setMeetingToReschedule(meeting);
                      setReschedulePartnerId(overview.partnerId);
                    }}
                  />
                </div>
              ))}
            </div>
          </>
        )}
      </CardContent>
      <MeetingRescheduleDialog
        open={Boolean(meetingToReschedule)}
        onOpenChange={(open) => {
          if (!open) setMeetingToReschedule(null);
        }}
        meeting={meetingToReschedule}
        userTimezone={userTimezone}
        onSubmit={handleRescheduleMeeting}
        submitting={isReschedulingMeeting}
      />
    </Card>
  );
}
