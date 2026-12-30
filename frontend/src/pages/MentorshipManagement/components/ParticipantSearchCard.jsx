import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import Table from "@/components/common/Table";
import DisabledReason from "@/components/common/DisabledReason";
import { useParticipantSearch } from "@/pages/MentorshipManagement/hooks/useParticipantSearch";
import { useParticipantSearchRounds } from "@/pages/MentorshipManagement/hooks/useParticipantSearchRounds";
import { MentorshipParticipantRoles } from "@/constants/MentorshipParticipantRoles";
import { MentorshipApprovalStatus } from "@/constants/MentorshipApprovalStatus";
import { userDisplayName } from "@/utils/userName";
import { useAuth } from "@/context/auth";
import { PERMISSIONS } from "@/constants/Permissions";
import ExemptionCell from "@/pages/MentorshipManagement/components/ExemptionCell";
import MarkBadges from "@/pages/MentorshipManagement/components/MarkBadges";
import AttendanceMark from "@/pages/MentorshipManagement/components/AttendanceMark";
import { participantLink } from "@/pages/MentorshipManagement/utils/participantLink";
import { exemptionWhyLines } from "@/pages/MentorshipManagement/utils/approvalLabels";
import MeetingLogDialog from "@/pages/MentorshipManagement/components/MeetingLogDialog";
import StateChips from "@/pages/AdminAccounts/components/StateChips";
import { useMeetingLog } from "@/pages/MentorshipManagement/hooks/useMeetingLog";
import {
  attendanceIssueLines,
  firstContactOverdueLine,
  MEETING_TIMEZONE,
} from "@/pages/MentorshipManagement/utils/attendanceIssues";
import { useMatchingRun } from "@/pages/MentorshipManagement/hooks/useMatchingRun";
import { RUN_STATUS } from "@/pages/MentorshipManagement/utils/matchingLabels";
import { startMatchingRun } from "@/api/mentorshipApi";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { FEATURE_FLAGS } from "@/constants/FeatureFlags";
import { ROUTE_PATHS } from "@/constants/RoutePaths";
import MarkNotifiedDialog from "@/pages/MentorshipManagement/components/email/MarkNotifiedDialog";
import SendNotificationDialog from "@/pages/MentorshipManagement/components/email/SendNotificationDialog";
import {
  notificationStateLabel,
  stageLabel,
  stagesForList,
} from "@/pages/MentorshipManagement/components/email/emailLabels";
import NotificationFilter from "@/pages/MentorshipManagement/components/email/NotificationFilter";
import { useNotifiedStages } from "@/pages/MentorshipManagement/hooks/useNotifiedStages";
import { formatInTz } from "@/utils/dateTime";

const ALL_ROLES = "__all__";
const ALL_APPROVAL_STATUSES = "__all__";
const ALL_ONBOARDING_STATUSES = "__all__";
const ANY_ACCOUNT = "__all__";
const BOTH_INTERNAL_EXTERNAL = "__all__";
const REGISTERED = "registered";
const NOT_REGISTERED = "not_registered";
const ELIGIBLE = "eligible";
const NEEDS_EXEMPTION = "needs_exemption";

const NO_SELECTION = new Map();

// Why the bulk actions wait while the filters differ from the list shown.
const SEARCH_AGAIN = "Search again to act on these filters.";

/**
 * What the Run confirm dialog says a new run throws away: the round's
 * unpublished result, and the draft edits saved on it.
 *
 * @param {{triggeredByName?: string, triggeredByUserId?: string,
 *   startedAt: string, draftCount?: number}} run The succeeded run's overview.
 * @returns {string}
 */
const replaceWarning = (run) => {
  const by =
    run.triggeredByName ||
    (run.triggeredByUserId != null ? `ID ${run.triggeredByUserId}` : "unknown");
  const at = formatInTz(run.startedAt, MEETING_TIMEZONE, "yyyy-MM-dd HH:mm");
  const drafts = run.draftCount
    ? `, including ${run.draftCount} draft ${run.draftCount === 1 ? "edit" : "edits"}`
    : "";
  return `This replaces the current result (run started by ${by} at ${at})${drafts}. The current result can't be recovered.`;
};

/**
 * Maps table column accessors to backend sort_by field names. Only columns
 * backed by a whitelisted sort field belong here — every other column is
 * unsortable.
 * @type {Record<string, string>}
 */
const ACCESSOR_TO_SORT_FIELD = {
  name: "user_id",
};

const COLUMNS = [
  { header: "Name", accessor: "name" },
  { header: "Role", accessor: "role" },
  { header: "Training", accessor: "training" },
  { header: "Int / ext", accessor: "internal" },
  { header: "Approval", accessor: "approval" },
  { header: "Account", accessor: "account" },
  { header: "Pair", accessor: "pair" },
];

const WHY_COLUMN = { header: "Why", accessor: "why" };
const EXEMPTION_COLUMN = { header: "Exemption", accessor: "exemption" };
const NOTIFICATIONS_COLUMN = {
  header: "Notifications",
  accessor: "notifications",
};

/**
 * A column header that explains the column in a tooltip on hover or focus.
 *
 * @param {{ label: string, hint: string }} props
 */
const HintedHeader = ({ label, hint }) => (
  <TooltipProvider>
    <Tooltip>
      <TooltipTrigger asChild>
        <span tabIndex={0} className="cursor-help">
          {label}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs font-normal">{hint}</TooltipContent>
    </Tooltip>
  </TooltipProvider>
);

/**
 * How much the person has taken part before, for both the registered and the
 * not registered list.
 *
 * @param {string} hint - What the count includes, shown on its header.
 */
const pastRoundsColumns = (hint) => [
  {
    header: <HintedHeader label="Rounds taken part" hint={hint} />,
    accessor: "roundsTakenPart",
  },
  { header: "Last round", accessor: "lastRound" },
];

const REGISTERED_COLUMNS = [
  ...COLUMNS,
  ...pastRoundsColumns(
    "Every other round the person registered for, not counting this one, including rounds where they were not matched or stopped early.",
  ),
];

const NOT_REGISTERED_COLUMNS = [
  { header: "Name", accessor: "name" },
  { header: "Admitted as", accessor: "admittedAs" },
  { header: "Int / ext", accessor: "internal" },
  { header: "Account", accessor: "account" },
  ...pastRoundsColumns(
    "Every round the person registered for, including rounds where they were not matched or stopped early.",
  ),
];

/**
 * @param {string|null} status - An onboarding course status.
 * @returns {string} "No course" when there is no course to take.
 */
const trainingLabel = (status) => {
  if (status == null) return "No course";
  return status === "done" ? "Done" : "Not done";
};

/**
 * @param {Object} round - A round from the rounds list.
 * @returns {string} Why the lists that need a round in progress are greyed
 *   out: the round's in-progress span in Pacific, or that it has none.
 */
const inProgressHint = (round) => {
  const start = round.timeline?.promotionStartAt;
  const end = round.feedbackClosesAt;
  if (!start || !end) {
    return "Only while the round is in progress. This round has no in-progress dates set.";
  }
  const day = (iso) => formatInTz(iso, MEETING_TIMEZONE, "yyyy-MM-dd");
  return `Only while the round is in progress: ${day(start)} to ${day(end)}`;
};

/**
 * The person's display name, linked to their detail page in the round, over
 * their user ID and primary email.
 *
 * @param {{ row: Object, roundId: string|number|null, returnSearch: string }} props
 */
const NameCell = ({ row, roundId, returnSearch }) => (
  <>
    <Link
      to={participantLink(row.userId, roundId)}
      state={{ returnSearch }}
      className="block w-fit font-medium hover:underline"
    >
      {userDisplayName(row)}
    </Link>
    <div className="text-xs text-muted-foreground">
      ID {row.userId}
      {row.primaryEmail ? ` · ${row.primaryEmail}` : ""}
    </div>
  </>
);

/**
 * Active pairs first, ended ones after, each group in pair id order.
 *
 * @param {Array<{pairId: number, partner: {isActive: boolean|null}}>} pairs
 */
const orderPairs = (pairs) =>
  [...pairs].sort(
    (a, b) =>
      Number(a.partner.isActive === false) -
        Number(b.partner.isActive === false) || a.pairId - b.pairId,
  );

/**
 * Every pair the person is in this round, one item each: the partner with
 * their user ID (and Ended when the pairing is over, greyed), and under it
 * the meeting progress that opens that pair's log. A live pair with flagged
 * meetings turns red and carries an attendance mark.
 *
 * A live pair that has held no meeting by the round's first-contact date is
 * flagged with the same red mark, while the round is in progress.
 *
 * @param {{ row: Object, roundId: string|number|null, round: {inProgress: boolean, firstMeetingDeadlineAt?: string|null}, returnSearch: string, onOpenMeetings: (pair: Object) => void }} props
 */
const PairCell = ({ row, roundId, round, returnSearch, onOpenMeetings }) => {
  if (!row.pairs?.length) return "—";

  const isMentee = row.participantRole === MentorshipParticipantRoles.MENTEE;
  const subjectName = userDisplayName(row);

  return (
    <ul className="space-y-1">
      {orderPairs(row.pairs).map((pair) => {
        const ended = pair.partner.isActive === false;
        const partnerName = userDisplayName(pair.partner);
        const [mentorName, menteeName] = isMentee
          ? [partnerName, subjectName]
          : [subjectName, partnerName];
        const overdue = firstContactOverdueLine(
          {
            isActive: pair.partner.isActive,
            completedMeetingCount: pair.completedMeetingCount,
          },
          round,
        );
        const issues = ended
          ? []
          : [
              ...attendanceIssueLines(pair.attendanceIssues, {
                mentorName,
                menteeName,
              }),
              ...(overdue ? [overdue] : []),
            ];
        return (
          <li
            key={pair.pairId}
            aria-label={`Pair ${mentorName} and ${menteeName}`}
            className={`flex flex-col items-start gap-0.5 text-xs ${
              ended ? "text-slate-400" : issues.length ? "text-red-700" : ""
            }`}
          >
            <span className="inline-flex flex-wrap items-center gap-x-2">
              <Link
                to={participantLink(pair.partner.id, roundId, pair.pairId)}
                state={{ returnSearch }}
                className="font-medium hover:underline"
              >
                {`with ${partnerName} (${pair.partner.id})`}
              </Link>
              {ended && (
                <span className="rounded border border-slate-200 px-1 text-[10px]">
                  Ended
                </span>
              )}
              {issues.length > 0 && <AttendanceMark lines={issues} />}
            </span>
            <button
              type="button"
              onClick={() => onOpenMeetings(pair)}
              className={`underline hover:opacity-80 ${
                ended || issues.length ? "" : "text-primary"
              }`}
            >
              Meetings {pair.completedMeetingCount}/
              {row.requiredMeetings ?? "—"}
            </button>
          </li>
        );
      })}
    </ul>
  );
};

/**
 * A person's notifications this round, one badge per stage: notified (by Kit,
 * or by hand as "Notified manually"), or scheduled with its Pacific send
 * time, in the Notification filter's words.
 *
 * @param {{ stages: Array<{stage: string, scheduledAt: string|null, manual?: boolean}>|undefined }} props
 */
const NotificationsCell = ({ stages }) =>
  stages?.length ? (
    <div className="flex flex-wrap gap-1">
      {stages.map(({ stage, scheduledAt, manual }) =>
        scheduledAt ? (
          <Badge
            key={`${stage}-scheduled`}
            variant="outline"
            className="border-dashed text-muted-foreground"
          >
            {stageLabel(stage)} · {notificationStateLabel("scheduled")}{" "}
            {formatInTz(scheduledAt, MEETING_TIMEZONE, "MM-dd HH:mm")} PT
          </Badge>
        ) : (
          <Badge key={`${stage}-notified`} variant="outline">
            {stageLabel(stage)} ·{" "}
            {manual ? "Notified manually" : notificationStateLabel("notified")}
          </Badge>
        ),
      )}
    </div>
  ) : (
    "—"
  );

/**
 * The Participants card: one round's participants, searched by user ID,
 * name/email, role, internal/external, account, training and approval status.
 * The List filter picks which people: everyone registered (the default), only
 * those eligible for matching, or the people admitted to the programme who
 * have not registered for the round. The last two are only offered while the
 * round is in progress.
 *
 * The round is picked in the card header from the rounds the API lists,
 * latest first, and the first is selected by default. Search stays disabled
 * until the rounds have loaded, and when there are none a hint takes the
 * dropdown's place.
 *
 * Every row starts with the person's display name over their user ID and
 * primary email; training is resolved from their role in the round, and the
 * Pair cell lists every pair they are in, each opening its own meeting log.
 *
 * In the Eligible for matching list, while the matching-run flag is on, people
 * can be picked (across pages) and a matching run started for them; a run
 * needs at least one mentor and one mentee, and none may be running in the
 * round. Picks are dropped whenever the list or its filters change. The
 * header's matching results button, also behind the flag, follows the round
 * in the Round select.
 *
 * While the Kit email flag is on, every other list shows the stages each
 * person was notified of this round, and mentorship admin writers can pick
 * people there (across pages, dropped the same way) and send them a
 * notification from a Kit draft. Those two lists can also be filtered by a
 * notification stage and whether it is not notified, scheduled or notified;
 * after scheduling, a list so filtered is searched again. While the round is
 * in progress, writers can also mark the people picked as notified by hand,
 * for a notification sent outside Purrf.
 *
 * @param {object} props
 * @param {() => Promise<void>|void} [props.onApprovalsChanged] Called after an
 *   exemption action on a row succeeds, to reload the pending approvals.
 * @returns {JSX.Element}
 */
const ParticipantSearchCard = ({ onApprovalsChanged }) => {
  const rounds = useParticipantSearchRounds();
  const flags = useFeatureFlags();
  // The backend refuses every Kit email endpoint while the flag is off.
  const kitEmailOn = Boolean(flags[FEATURE_FLAGS.MENTORSHIP_KIT_EMAIL]);

  const {
    rows,
    total,
    loading,
    hasSearched,
    searchSucceeded,
    canSearch,
    userId,
    setUserId,
    q,
    setQ,
    accountStatus,
    setAccountStatus,
    internal,
    setInternal,
    roundId,
    setRoundId,
    participantRole,
    setParticipantRole,
    approvalStatus,
    setApprovalStatus,
    onboardingStatus,
    setOnboardingStatus,
    submitSearch,
    committedRoundId,
    listKey,
    filtersEdited,
    eligible,
    notRegistered,
    listNotRegistered,
    setListNotRegistered,
    canListNotRegistered,
    listEligible,
    setListEligible,
    canListEligible,
    needsExemption,
    listNeedsExemption,
    setListNeedsExemption,
    canListNeedsExemption,
    refetch,
    offset,
    limit,
    nextPage,
    prevPage,
    sortBy,
    order,
    toggleSort,
    notification,
    setNotification,
    notificationFiltered,
  } = useParticipantSearch(rounds, { notificationsOn: kitEmailOn });

  const navigate = useNavigate();
  const location = useLocation();
  const { permissions, user } = useAuth();
  const canWrite = permissions.includes(PERMISSIONS.MENTORSHIP_ADMIN_WRITE);
  const canApprove = permissions.includes(PERMISSIONS.MENTORSHIP_APPROVE);
  // The backend refuses every matching endpoint while the flag is off.
  const matchingOn = Boolean(flags[FEATURE_FLAGS.MATCHING_RUN]);
  // Starting a run needs write; readers still see the run's status button.
  const showRunUi =
    matchingOn && eligible && hasSearched && canSearch && canWrite;
  const showNotifications = kitEmailOn && !eligible && hasSearched && canSearch;
  const canNotify = showNotifications && canWrite;
  const { stagesByUser, reload: reloadNotified } = useNotifiedStages(
    showNotifications ? committedRoundId || null : null,
  );

  const { overview: shownRun } = useMatchingRun(
    matchingOn ? roundId || null : null,
  );
  // The run starts in the committed round, which the Round select may have
  // moved away from without searching.
  const { overview: otherRun } = useMatchingRun(
    showRunUi && committedRoundId !== roundId ? committedRoundId : null,
  );
  const committedRun = committedRoundId === roundId ? shownRun : otherRun;

  const openMatching = (id) =>
    navigate(ROUTE_PATHS.MENTORSHIP_MATCHING(id), {
      state: { returnSearch: location.search },
    });

  // userId -> row, tagged with the list it was picked in.
  const [selection, setSelection] = useState({ key: "", picked: NO_SELECTION });
  const picked = selection.key === listKey ? selection.picked : NO_SELECTION;
  const setPicked = (people, on) => {
    const next = new Map(picked);
    people.forEach((row) =>
      on ? next.set(row.userId, row) : next.delete(row.userId),
    );
    setSelection({ key: listKey, picked: next });
  };
  const pickedRoles = [...picked.values()].map((row) => row.participantRole);
  const mentorCount = pickedRoles.filter(
    (r) => r === MentorshipParticipantRoles.MENTOR,
  ).length;
  const menteeCount = pickedRoles.filter(
    (r) => r === MentorshipParticipantRoles.MENTEE,
  ).length;
  // A new run takes the round's pointer from the result being edited, and
  // with it the edit and the draft it would save.
  const editLock = committedRun?.editLock;
  // An edit in progress is named first: searching again would not lift it.
  // A result waiting for approval to publish would be pushed aside by a new
  // run, so none starts until it is decided.
  const runBlockedReason = editLock
    ? `Being edited by ${editLock.name || `ID ${editLock.userId}`} — finish or discard the edit first.`
    : filtersEdited
      ? SEARCH_AGAIN
      : committedRun?.status === RUN_STATUS.RUNNING
        ? "Matching is already running for this round."
        : committedRun?.publishRequest != null
          ? "The current result is waiting for approval to publish. Run again once it is decided."
          : mentorCount === 0 && menteeCount === 0
            ? "Pick at least one mentor and one mentee."
            : mentorCount === 0
              ? "Pick at least one mentor."
              : menteeCount === 0
                ? "Pick at least one mentee."
                : null;
  const canRun = runBlockedReason == null;
  const replacing =
    committedRun?.status === RUN_STATUS.SUCCEEDED ? committedRun : null;
  const committedRoundName =
    (rounds ?? []).find((r) => String(r.id) === committedRoundId)?.name ?? "";

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [starting, setStarting] = useState(false);

  const runMatching = async () => {
    setStarting(true);
    try {
      await startMatchingRun({
        roundId: Number(committedRoundId),
        participantIds: [...picked.keys()],
      });
      setSelection({ key: "", picked: NO_SELECTION });
      setConfirmOpen(false);
      openMatching(committedRoundId);
    } catch (err) {
      toast.error(
        err?.response?.data?.message ?? "Failed to start the matching run",
      );
    } finally {
      setStarting(false);
    }
  };

  const [notifyOpen, setNotifyOpen] = useState(false);
  const recipients = [...picked.values()].map((row) => ({
    userId: row.userId,
    name: userDisplayName(row),
  }));

  const [markOpen, setMarkOpen] = useState(false);
  // What a row's Pair cell needs of its round to flag a late first contact.
  const pairRoundOf = (id) => {
    const r = (rounds ?? []).find((x) => String(x.id) === String(id));
    return {
      inProgress: Boolean(r?.isInProgress),
      firstMeetingDeadlineAt: r?.timeline?.firstMeetingDeadlineAt ?? null,
    };
  };
  // Marks are written only while the round runs, as for any note.
  const committedInProgress = (rounds ?? []).some(
    (r) => String(r.id) === committedRoundId && r.isInProgress,
  );
  const canMarkNotified = canNotify && committedInProgress;
  const markPeople = [...picked.values()].map((row) => ({
    userId: row.userId,
    name: userDisplayName(row),
    notifiedStages: (stagesByUser.get(row.userId) ?? [])
      .filter((entry) => entry.scheduledAt == null)
      .map((entry) => entry.stage),
  }));

  const onMarkedNotified = () => {
    setSelection({ key: "", picked: NO_SELECTION });
    reloadNotified();
    // Those just marked no longer match a Not notified filter.
    if (notificationFiltered) refetch();
  };

  const onNotificationScheduled = (sendAtIso) => {
    setSelection({ key: "", picked: NO_SELECTION });
    toast.success(
      `Scheduled for ${formatInTz(sendAtIso, MEETING_TIMEZONE, "yyyy-MM-dd HH:mm")} Pacific`,
    );
    reloadNotified();
    // Those just scheduled no longer match a Not notified filter.
    if (notificationFiltered) refetch();
  };

  const draftRound = (rounds ?? []).find((r) => String(r.id) === roundId);
  const hasPrev = offset > 0;
  const hasNext = offset + limit < total;

  // Snapshot of which pair's dialog is open; drives useMeetingLog and the dialog's display props.
  const [activePair, setActivePair] = useState(null);

  const openMeetingsDialog = (row, pair) => {
    setActivePair({
      pairId: pair.pairId,
      roundName: row.roundName,
      subjectName: userDisplayName(row),
      subjectRole: row.participantRole,
      partnerName: userDisplayName(pair.partner),
      partnerRole:
        row.participantRole === MentorshipParticipantRoles.MENTEE
          ? MentorshipParticipantRoles.MENTOR
          : MentorshipParticipantRoles.MENTEE,
    });
  };

  const {
    meetings: activeMeetings,
    roundInProgress: activeRoundInProgress,
    loading: meetingLoading,
    error: meetingError,
    saveMeetingBatch,
  } = useMeetingLog(activePair?.pairId ?? null, activePair != null);

  const handleMeetingSave = async (batch) => {
    await saveMeetingBatch(batch);
    refetch();
  };

  // A decision on a row also takes it off the Pending approvals card above.
  const handleExemptionChanged = () => {
    onApprovalsChanged?.();
    return refetch();
  };

  // Reverse-lookup: find the accessor whose mapped backend field matches sortBy.
  const activeSortAccessor = sortBy
    ? (Object.keys(ACCESSOR_TO_SORT_FIELD).find(
        (acc) => ACCESSOR_TO_SORT_FIELD[acc] === sortBy,
      ) ?? null)
    : null;

  const handleSort = (accessor) => {
    const field = ACCESSOR_TO_SORT_FIELD[accessor];
    if (field) toggleSort(field);
  };

  const accountCell = (row) => (
    <StateChips
      isActive={!row.isDeactivated}
      isBlocked={row.isBlocked}
      hasPendingBlockRequest={false}
    />
  );

  const selectCell = (row) => (
    <Checkbox
      aria-label={`Select ${userDisplayName(row)}`}
      checked={picked.has(row.userId)}
      onCheckedChange={(checked) => setPicked([row], checked === true)}
    />
  );

  const notRegisteredData = () =>
    rows.map((row) => ({
      select: selectCell(row),
      name: (
        <NameCell
          row={row}
          roundId={row.roundId ?? committedRoundId}
          returnSearch={location.search}
        />
      ),
      admittedAs: row.admittedRoles.join(", "),
      internal: row.isInternal ? "Internal" : "External",
      account: accountCell(row),
      roundsTakenPart: row.roundsTakenPart,
      lastRound: row.lastRoundName ?? "Never",
      notifications: (
        <NotificationsCell stages={stagesByUser.get(row.userId)} />
      ),
    }));

  const pageRows = loading ? [] : rows;
  const allOnPagePicked =
    pageRows.length > 0 && pageRows.every((row) => picked.has(row.userId));
  const someOnPagePicked = pageRows.some((row) => picked.has(row.userId));
  const selectColumn = {
    header: (
      <Checkbox
        aria-label="Select all on this page"
        checked={
          allOnPagePicked ? true : someOnPagePicked ? "indeterminate" : false
        }
        disabled={pageRows.length === 0}
        onCheckedChange={(checked) => setPicked(pageRows, checked === true)}
      />
    ),
    accessor: "select",
  };

  const data = loading
    ? []
    : notRegistered
      ? notRegisteredData()
      : rows.map((row) => ({
          select: selectCell(row),
          name: (
            <NameCell
              row={row}
              roundId={row.roundId ?? committedRoundId}
              returnSearch={location.search}
            />
          ),
          role: row.participantRole ?? "—",
          training: trainingLabel(
            row.participantRole === MentorshipParticipantRoles.MENTEE
              ? row.menteeOnboardingStatus
              : row.mentorOnboardingStatus,
          ),
          internal: row.isInternal ? "Internal" : "External",
          approval: (
            <span className="inline-flex flex-wrap items-center gap-1">
              {row.approvalStatus ? (
                <Badge variant="secondary">{row.approvalStatus}</Badge>
              ) : (
                "—"
              )}
              <MarkBadges
                noShow={row.marks?.noShow}
                redFlag={row.marks?.redFlag}
              />
            </span>
          ),
          account: accountCell(row),
          pair: (
            <PairCell
              row={row}
              roundId={row.roundId ?? committedRoundId}
              round={pairRoundOf(row.roundId ?? committedRoundId)}
              returnSearch={location.search}
              onOpenMeetings={(pair) => openMeetingsDialog(row, pair)}
            />
          ),
          roundsTakenPart: row.roundsTakenPart,
          lastRound: row.lastRoundName ?? "Never",
          why: (
            <ul className="space-y-0.5 text-xs">
              {exemptionWhyLines(row.exemptionFindings, committedRoundId).map(
                (line) => (
                  <li key={line}>{line}</li>
                ),
              )}
            </ul>
          ),
          exemption: (
            <ExemptionCell
              row={row}
              roundId={committedRoundId}
              canWrite={canWrite}
              canApprove={canApprove}
              userId={user?.userId}
              onChanged={handleExemptionChanged}
            />
          ),
          notifications: (
            <NotificationsCell stages={stagesByUser.get(row.userId)} />
          ),
        }));

  const notifySelect = canNotify ? [selectColumn] : [];
  const notificationsColumns = showNotifications ? [NOTIFICATIONS_COLUMN] : [];
  const columns = notRegistered
    ? [...notifySelect, ...NOT_REGISTERED_COLUMNS, ...notificationsColumns]
    : showRunUi
      ? [selectColumn, ...COLUMNS]
      : needsExemption
        ? [
            ...notifySelect,
            ...COLUMNS,
            WHY_COLUMN,
            ...(matchingOn ? [EXEMPTION_COLUMN] : []),
            ...notificationsColumns,
          ]
        : [
            ...notifySelect,
            ...(eligible ? COLUMNS : REGISTERED_COLUMNS),
            ...notificationsColumns,
          ];
  const showNeedsExemptionEmpty =
    needsExemption &&
    !filtersEdited &&
    !loading &&
    searchSucceeded &&
    total === 0;
  const hasAdditionalParticipantFilters = Boolean(
    userId ||
    q.trim() ||
    participantRole ||
    internal ||
    accountStatus ||
    onboardingStatus ||
    approvalStatus,
  );

  return (
    <Card className="mt-6 border-gray-200">
      <CardHeader className="flex items-center gap-3">
        <CardTitle>Participants</CardTitle>
        <CardAction className="ml-auto flex items-center gap-2">
          {rounds?.length === 0 ? (
            <span className="text-xs text-muted-foreground">
              No mentorship rounds yet.
            </span>
          ) : (
            <Select
              value={roundId}
              onValueChange={setRoundId}
              disabled={rounds == null}
            >
              <SelectTrigger aria-label="Round" className="h-8 w-56 text-xs">
                <SelectValue placeholder="Loading rounds" />
              </SelectTrigger>
              <SelectContent>
                {(rounds ?? []).map((round) => (
                  <SelectItem key={round.id} value={round.id.toString()}>
                    {round.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
          {!matchingOn || rounds?.length === 0 ? null : (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-8 text-xs"
              disabled={!shownRun || shownRun.status === RUN_STATUS.NEVER_RUN}
              onClick={() => openMatching(roundId)}
            >
              {shownRun?.status === RUN_STATUS.RUNNING
                ? "Matching running…"
                : "View matching results"}
            </Button>
          )}
        </CardAction>
      </CardHeader>
      <CardContent>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Input
            className="h-8 w-24 text-sm"
            inputMode="numeric"
            aria-label="User ID"
            placeholder="User ID"
            value={userId}
            onChange={(e) => setUserId(e.target.value.replace(/\D/g, ""))}
          />
          <Input
            className="h-8 w-56 text-sm"
            aria-label="Name / email"
            placeholder="Name / email"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <Select
            value={participantRole || ALL_ROLES}
            onValueChange={(v) => setParticipantRole(v === ALL_ROLES ? "" : v)}
          >
            <SelectTrigger aria-label="Role" className="h-8 w-32 text-xs">
              <SelectValue placeholder="All roles" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_ROLES}>All roles</SelectItem>
              <SelectItem value={MentorshipParticipantRoles.MENTOR}>
                Mentor
              </SelectItem>
              <SelectItem value={MentorshipParticipantRoles.MENTEE}>
                Mentee
              </SelectItem>
            </SelectContent>
          </Select>
          <Select
            value={internal || BOTH_INTERNAL_EXTERNAL}
            onValueChange={(v) =>
              setInternal(v === BOTH_INTERNAL_EXTERNAL ? "" : v)
            }
          >
            <SelectTrigger
              aria-label="Internal or external"
              className="h-8 w-40 text-xs"
            >
              <SelectValue placeholder="Internal & external" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={BOTH_INTERNAL_EXTERNAL}>
                Internal &amp; external
              </SelectItem>
              <SelectItem value="internal">Internal</SelectItem>
              <SelectItem value="external">External</SelectItem>
            </SelectContent>
          </Select>
          <Select
            value={accountStatus || ANY_ACCOUNT}
            onValueChange={(v) => setAccountStatus(v === ANY_ACCOUNT ? "" : v)}
          >
            <SelectTrigger aria-label="Account" className="h-8 w-36 text-xs">
              <SelectValue placeholder="Any account" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY_ACCOUNT}>Any account</SelectItem>
              <SelectItem value="active">Active</SelectItem>
              <SelectItem value="blocked">Blocked</SelectItem>
              <SelectItem value="deactivated">Deactivated</SelectItem>
            </SelectContent>
          </Select>
          <Select
            value={onboardingStatus || ALL_ONBOARDING_STATUSES}
            onValueChange={(v) =>
              setOnboardingStatus(v === ALL_ONBOARDING_STATUSES ? "" : v)
            }
            disabled={listNotRegistered}
          >
            <SelectTrigger
              aria-label="Onboarding status"
              className="h-8 w-40 text-xs"
            >
              <SelectValue placeholder="Any training" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_ONBOARDING_STATUSES}>
                Any training
              </SelectItem>
              <SelectItem value="completed">Training done</SelectItem>
              <SelectItem value="incomplete">Training not done</SelectItem>
            </SelectContent>
          </Select>
          <Select
            value={approvalStatus || ALL_APPROVAL_STATUSES}
            onValueChange={(v) =>
              setApprovalStatus(v === ALL_APPROVAL_STATUSES ? "" : v)
            }
            disabled={listNotRegistered}
          >
            <SelectTrigger
              aria-label="Approval status"
              className="h-8 w-36 text-xs"
            >
              <SelectValue placeholder="All approval" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_APPROVAL_STATUSES}>
                All approval
              </SelectItem>
              <SelectItem value={MentorshipApprovalStatus.SIGNED_UP}>
                Signed Up
              </SelectItem>
              <SelectItem value={MentorshipApprovalStatus.MATCHED}>
                Matched
              </SelectItem>
              <SelectItem value={MentorshipApprovalStatus.UN_MATCHED}>
                Un-Matched
              </SelectItem>
              <SelectItem value={MentorshipApprovalStatus.REJECTED}>
                Rejected
              </SelectItem>
              <SelectItem value={MentorshipApprovalStatus.WITHDRAWN}>
                Withdrawn
              </SelectItem>
            </SelectContent>
          </Select>
          <Select
            value={
              listNotRegistered
                ? NOT_REGISTERED
                : listEligible
                  ? ELIGIBLE
                  : listNeedsExemption
                    ? NEEDS_EXEMPTION
                    : REGISTERED
            }
            onValueChange={(v) => {
              setListNotRegistered(v === NOT_REGISTERED);
              setListEligible(v === ELIGIBLE);
              setListNeedsExemption(v === NEEDS_EXEMPTION);
            }}
          >
            <SelectTrigger aria-label="List" className="h-8 w-44 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={REGISTERED}>Registered</SelectItem>
              <SelectItem
                value={NOT_REGISTERED}
                disabled={!canListNotRegistered}
              >
                Not registered
              </SelectItem>
              <SelectItem
                value={NEEDS_EXEMPTION}
                disabled={!canListNeedsExemption}
              >
                Needs exemption
              </SelectItem>
              <SelectItem value={ELIGIBLE} disabled={!canListEligible}>
                Eligible for matching
              </SelectItem>
              {draftRound && !canListNotRegistered && (
                <p className="max-w-56 px-2 py-1.5 text-xs text-muted-foreground">
                  {inProgressHint(draftRound)}
                </p>
              )}
            </SelectContent>
          </Select>
          {kitEmailOn && !listEligible && !listNeedsExemption && (
            <NotificationFilter
              stages={stagesForList(listNotRegistered)}
              stage={notification.stage}
              state={notification.state}
              onChange={setNotification}
            />
          )}
          <Button
            type="button"
            size="sm"
            onClick={submitSearch}
            disabled={!canSearch}
          >
            Search
          </Button>
        </div>

        {listNeedsExemption && (
          <div className="mb-3 rounded-md border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
            <p>
              Listed only when history is the one thing keeping them out of
              matching: they have an active account, are taking part this round,
              have finished onboarding training and still have an open pairing
              slot.
            </p>
            <p className="mt-2">
              History means: left a pair early or fell short of meetings in
              their last paired round, or a no show / red flag since their last
              exemption.
            </p>
          </div>
        )}

        {!hasSearched || !canSearch ? (
          <p className="text-sm text-muted-foreground">
            Set filters and click Search to see participants.
          </p>
        ) : (
          <>
            {filtersEdited && (
              <p className="mb-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                Filters changed. Click Search to update the list.
              </p>
            )}
            {showRunUi && (
              <div className="mb-3 flex justify-end">
                <DisabledReason reason={runBlockedReason}>
                  <Button
                    type="button"
                    size="sm"
                    disabled={!canRun}
                    onClick={() => setConfirmOpen(true)}
                  >
                    Run matching · {picked.size}
                  </Button>
                </DisabledReason>
              </div>
            )}
            <Table
              columns={columns}
              data={data}
              onSort={handleSort}
              sortColumn={activeSortAccessor}
              sortDirection={order}
            />

            {showNeedsExemptionEmpty && (
              <div className="mt-3 text-sm text-muted-foreground">
                {hasAdditionalParticipantFilters ? (
                  <>
                    <p>No one matches these filters.</p>
                    <p className="mt-1">
                      Adjust or clear the additional filters to see who needs an
                      exemption in this round.
                    </p>
                  </>
                ) : (
                  <>
                    <p>No one in this round needs an exemption.</p>
                    <p className="mt-1">
                      Someone with a no show or red flag who is not here is
                      blocked or deactivated, is not taking part, has no open
                      slot, or has not finished training.
                    </p>
                  </>
                )}
              </div>
            )}

            <div className="participant-search-pager mt-3 flex items-center justify-between gap-2 text-sm text-muted-foreground">
              <Button
                variant="outline"
                size="sm"
                onClick={prevPage}
                disabled={!hasPrev}
              >
                Prev
              </Button>
              <span>
                {total === 0 ? 0 : offset + 1}–{Math.min(offset + limit, total)}{" "}
                of {total}
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={nextPage}
                disabled={!hasNext}
              >
                Next
              </Button>
            </div>
            {canNotify && picked.size > 0 && (
              <div className="mt-4 flex flex-wrap items-center gap-3 rounded-md border border-slate-200 bg-slate-50 px-4 py-3">
                <span className="text-sm">
                  <strong>{picked.size} people</strong> selected
                </span>
                <DisabledReason reason={filtersEdited ? SEARCH_AGAIN : null}>
                  <Button
                    type="button"
                    size="sm"
                    disabled={filtersEdited}
                    onClick={() => setNotifyOpen(true)}
                  >
                    Send notification · {picked.size}
                  </Button>
                </DisabledReason>
                {canMarkNotified && (
                  <DisabledReason reason={filtersEdited ? SEARCH_AGAIN : null}>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={filtersEdited}
                      onClick={() => setMarkOpen(true)}
                    >
                      Mark as notified · {picked.size}
                    </Button>
                  </DisabledReason>
                )}
              </div>
            )}
          </>
        )}

        <SendNotificationDialog
          open={notifyOpen}
          onOpenChange={setNotifyOpen}
          roundId={committedRoundId}
          recipients={recipients}
          defaultStage={notRegistered ? "round_recruitment" : ""}
          onScheduled={onNotificationScheduled}
        />

        {markOpen && (
          <MarkNotifiedDialog
            open={markOpen}
            onOpenChange={setMarkOpen}
            roundId={committedRoundId}
            people={markPeople}
            stageOptions={stagesForList(notRegistered)}
            onMarked={onMarkedNotified}
          />
        )}

        <Dialog
          open={confirmOpen}
          onOpenChange={(open) => !starting && setConfirmOpen(open)}
        >
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Run matching for {committedRoundName}?</DialogTitle>
              <DialogDescription>
                {mentorCount} mentors and {menteeCount} mentees.
              </DialogDescription>
            </DialogHeader>
            {replacing && (
              <p className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
                {replaceWarning(replacing)}
              </p>
            )}
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                disabled={starting}
                onClick={() => setConfirmOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant={replacing ? "destructive" : "default"}
                disabled={starting}
                onClick={runMatching}
              >
                {replacing ? "Replace and run" : "Run"}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        <MeetingLogDialog
          open={activePair != null}
          onOpenChange={(open) => !open && setActivePair(null)}
          roundName={activePair?.roundName ?? ""}
          subjectName={activePair?.subjectName ?? ""}
          subjectRole={
            activePair?.subjectRole ?? MentorshipParticipantRoles.MENTOR
          }
          partnerName={activePair?.partnerName ?? null}
          partnerRole={
            activePair?.partnerRole ?? MentorshipParticipantRoles.MENTEE
          }
          meetings={activeMeetings}
          loading={meetingLoading}
          error={meetingError}
          roundInProgress={activeRoundInProgress}
          canWrite={canWrite}
          onSave={handleMeetingSave}
        />
      </CardContent>
    </Card>
  );
};

export default ParticipantSearchCard;
