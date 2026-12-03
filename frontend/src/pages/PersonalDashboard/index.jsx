import MentorshipInfoBanner from "@/pages/PersonalDashboard/components/MentorshipInfoBanner";
import { WorkActivityDataCard } from "@/pages/PersonalDashboard/components/WorkActivityDataCard";
import MentorshipParticipantsCard from "@/pages/PersonalDashboard/components/MentorshipParticipantsCard";
import { useMentorshipData } from "@/pages/PersonalDashboard/hooks/useMentorshipData";
import { useWorkActivityData } from "@/pages/PersonalDashboard/hooks/useWorkActivityData";
import MyApplicationsCard from "@/pages/PersonalDashboard/components/MyApplicationsCard";
import { useMyApplications } from "@/hooks/useMyApplications";
import { useOnboardingTraining } from "@/pages/PersonalDashboard/hooks/useOnboardingTraining";
import { useOpenPostings } from "@/pages/PersonalDashboard/hooks/useOpenPostings";
import ResidencyCard from "@/pages/PersonalDashboard/components/ResidencyCard";
import { onboardingStatusByRole } from "@/utils/training";
import { useAuth } from "@/context/auth";
import { PERMISSIONS } from "@/constants/Permissions";
import { useLeaveApprovals } from "@/pages/Leave/hooks/useLeaveApprovals";
import { useLeaveEnabled } from "@/pages/Leave/hooks/useLeaveEnabled";
import { useLeaveStanding } from "@/pages/Leave/hooks/useLeaveStanding";
import TimeOffCard from "@/pages/PersonalDashboard/components/TimeOffCard";

/**
 * PersonalDashboard
 *
 * Main dashboard page for the current user.
 *
 * Responsibilities:
 * - Display a welcome header.
 * - Load mentorship-related data via `useMentorshipData`.
 * - Pass mentorship state and actions down to `MentorshipInfoBanner`.
 *
 * This component itself contains no business logic;
 * all data fetching and state management are delegated to hooks.
 *
 * @returns {JSX.Element}
 */
const PersonalDashboard = () => {
  const {
    applications,
    isLoading: isApplicationsLoading,
    loadError: applicationsLoadError,
    load: loadApplications,
    hiredMentorshipRoles,
    drafts: applicationDrafts,
  } = useMyApplications();

  // Only show the mentorship section, and only start fetching mentorship
  // data, once we've actually confirmed at least one mentorship admission
  // — not while the applications fetch is still loading or has errored.
  // A slow or failed fetch hides the section (the user can retry via My
  // Applications' own retry button) rather than firing a wasted
  // mentorship-data fetch.
  const showMentorshipSection =
    !isApplicationsLoading &&
    !applicationsLoadError &&
    hiredMentorshipRoles.length > 0;

  // Unconditional: whether the viewer is an intern is only knowable by
  // asking, and the same call brings the training rows both cards read.
  const {
    training,
    isIntern,
    isLoading: isTrainingLoading,
  } = useOnboardingTraining();
  // Only an intern who has not applied as a mentee needs the open postings.
  const hasMenteeApplication = applications.some(
    (a) => a.jobKind === "activity" && a.mentorshipRole === "mentee",
  );
  const { openJobs, isLoading: isOpenJobsLoading } = useOpenPostings({
    enabled: isIntern && !isApplicationsLoading && !hasMenteeApplication,
  });

  const {
    regRoundId, // Round in the registration slot, or null
    registration, // Registration data for the current or most recent round
    isRegistrationOpen, // Whether the registration period is currently open
    registrationDeadlineAt, // Deadline the registration window is measured against
    regRoundName, // Display name of the round taking registrations
    registrationEntries, // One entry per role the user may register under, each with its own deadline
    registeredRole, // Role an existing registration settled on, or null
    loadRegistrationForRole, // Fetches one role's registration form prefill
    saveRegistration, // Function to submit or update registration data
    pastPartners, // List of past mentorship partners
    isPartnersLoading, // Whether partner data is currently loading
    loadPastPartners, // Function to trigger loading of past partners
    refreshRegistration, // Function to refresh registration data
    canViewMatch, // Whether the matching result is visible to the user (e.g. during the announcement period)
    matchResult, // The Matching result data
    matchResultRoundName, // Display name of the matching result round
    roundSelectionData, // Sorted list of all rounds and the active round ID for the round selector
    selectedRoundId, // Currently selected round ID for the participant card
    handleRoundChange, // Callback to update the selected round
    participantDetails, // Round info, per-partner meeting overview, and user role
    refreshMeetings, // Trigger a refresh of meeting log data for the selected round
    isParticipantCardLoading, // Whether the participant card data is currently loading
    isLoading: isMentorshipLoading, // Whether the rounds and registration fetch is still in flight
    userTimezone, // Current user's IANA timezone string from their profile
  } = useMentorshipData({
    enabled: showMentorshipSection,
    hiredMentorshipRoles,
  });

  // A registration settles which role's onboarding course counts; before
  // that, every role the user was admitted as, one checklist row each.
  const trainingRoles = onboardingStatusByRole(
    training,
    registeredRole ? [registeredRole] : hiredMentorshipRoles,
  );
  const isTrainingDone =
    trainingRoles.length > 0 && trainingRoles.every((r) => r.isDone);

  const { permissions } = useAuth();
  const canViewActivitySummary = permissions?.includes(
    PERMISSIONS.DASHBOARD_ACTIVITY_SUMMARY_READ,
  );

  const { summary, isPersonalSummaryLoading, fetchPersonalSummary } =
    useWorkActivityData({ enabled: canViewActivitySummary });

  // Whether the viewer decides anybody else's leave is only knowable by
  // asking: it is not a permission, and a manager who is outside the leave
  // population has no employment profile to read it off. So this fetch is
  // unconditional, unlike the sections gated on data we already hold.
  const { isEnabled: isLeaveEnabled } = useLeaveEnabled();
  const { isApprover, pendingCount } = useLeaveApprovals({
    enabled: isLeaveEnabled,
  });
  // Whether the feature applies to the viewer at all. Independent of the line
  // above: a manager outside the leave population decides their reports'
  // requests and has no leave of their own.
  const {
    isCovered,
    availableHours,
    pendingHours,
    usedHours,
    approverName,
    approverLdap,
    approverProblem,
    loadError: leaveLoadError,
    reload: reloadLeave,
    refresh: refreshLeave,
  } = useLeaveStanding({ enabled: isLeaveEnabled });

  return (
    <div className="personal-dashboard space-y-5">
      {/* Welcome header */}
      <div className="flex items-center gap-2 shrink-0">
        <span role="img" aria-label="clapping hands" className="text-xl">
          &#x1F44F;
        </span>
        <h2 className="m-0 text-lg font-medium">Welcome</h2>
      </div>

      {/* My Applications card */}
      <MyApplicationsCard
        applications={applications}
        drafts={applicationDrafts}
        isLoading={isApplicationsLoading}
        loadError={applicationsLoadError}
        onRetry={loadApplications}
      />

      <ResidencyCard
        isIntern={isIntern}
        isLoading={
          isTrainingLoading ||
          isApplicationsLoading ||
          Boolean(applicationsLoadError) ||
          isOpenJobsLoading
        }
        training={training}
        applications={applications}
        drafts={applicationDrafts}
        openJobs={openJobs}
      />

      {showMentorshipSection && (
        <>
          {/* Mentorship information banner */}
          <MentorshipInfoBanner
            isLoading={isMentorshipLoading || isTrainingLoading}
            regRoundId={regRoundId}
            regRoundName={regRoundName}
            registration={registration}
            isRegistrationOpen={isRegistrationOpen}
            registrationDeadlineAt={registrationDeadlineAt}
            isTrainingDone={isTrainingDone}
            trainingRoles={trainingRoles}
            roundSelectionData={roundSelectionData}
            userTimezone={userTimezone}
            registrationEntries={registrationEntries}
            registeredRole={registeredRole}
            loadRegistrationForRole={loadRegistrationForRole}
            onSaveRegistration={saveRegistration}
            pastPartners={pastPartners}
            isPartnersLoading={isPartnersLoading}
            onLoadPastPartners={loadPastPartners}
            refreshRegistration={refreshRegistration}
            matchResult={matchResult}
            matchResultRoundName={matchResultRoundName}
            canViewMatch={canViewMatch}
          />

          {/* Mentorship participant card */}
          <MentorshipParticipantsCard
            userTimezone={userTimezone}
            roundSelectionData={roundSelectionData}
            selectedRoundId={selectedRoundId}
            onRoundChange={handleRoundChange}
            isParticipantCardLoading={isParticipantCardLoading}
            participantDetails={participantDetails}
            refreshMeetings={refreshMeetings}
            isRegistrationOpen={isRegistrationOpen}
          />
        </>
      )}

      {/* One card for both sides of leave. It is shown to anybody covered and
          to anybody who approves; a manager outside the leave population
          decides their reports' requests with no balance of their own, and
          the card itself decides what they see. */}
      {isLeaveEnabled && (
        <TimeOffCard
          isCovered={isCovered}
          isApprover={isApprover}
          approvalsPendingCount={pendingCount}
          availableHours={availableHours}
          pendingHours={pendingHours}
          usedHours={usedHours}
          approverName={approverName}
          approverLdap={approverLdap}
          approverProblem={approverProblem}
          loadError={leaveLoadError}
          onRetry={reloadLeave}
          onFiled={refreshLeave}
        />
      )}

      {/* Work Activity Data Card */}
      {canViewActivitySummary && (
        <WorkActivityDataCard
          initialData={summary}
          isLoading={isPersonalSummaryLoading}
          onSearch={({ startDate, endDate }) =>
            fetchPersonalSummary(startDate, endDate)
          }
        />
      )}
    </div>
  );
};

export default PersonalDashboard;
