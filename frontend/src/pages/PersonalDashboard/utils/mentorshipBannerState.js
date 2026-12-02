import { formatInTz } from "@/utils/dateTime";
import { MatchStatus } from "@/constants/matchStatus";
import { MENTORSHIP_BANNER_COPY as COPY } from "@/pages/PersonalDashboard/components/mentorshipBannerCopy";

const DAY_MS = 24 * 60 * 60 * 1000;
const SOON_MS = 3 * DAY_MS;

export const BannerKind = Object.freeze({
  NO_ROUND: "noRound",
  REGISTER: "register",
  REGISTRATION_CLOSED: "registrationClosed",
  TRAINING: "training",
  TRAINING_OVERDUE: "trainingOverdue",
  AWAITING_MATCHES: "awaitingMatches",
  MATCHED: "matched",
  UNMATCHED: "unmatched",
  PAIRING_ENDED: "pairingEnded",
  PARTICIPATION_ENDED: "participationEnded",
  NOT_TAKING_PART: "notTakingPart",
  WITHDRAWN: "withdrawn",
  RESULT_NOT_READY: "resultNotReady",
  TRAINING_MISSED: "trainingMissed",
});

export const BannerAction = Object.freeze({
  MATCH_RESULT: "matchResult",
});

export const BannerTone = Object.freeze({
  NORMAL: "normal",
  AMBER: "amber",
  MUTED: "muted",
});

export const RowKind = Object.freeze({
  REGISTER: "register",
  TRAINING: "training",
});

export const RowState = Object.freeze({
  DONE: "done",
  TODO: "todo",
  MISSED: "missed",
});

const toTime = (iso) => {
  if (!iso) return null;
  const t = new Date(iso).getTime();
  return Number.isNaN(t) ? null : t;
};

/** "Nov 26" in the viewer's zone. */
const formatDay = (iso, tz) => formatInTz(iso, tz, "MMM d");

/** Whole calendar days from `now` to `iso`, counted in the viewer's zone. */
const calendarDaysUntil = (now, iso, tz) => {
  const [y1, m1, d1] = formatInTz(now.toISOString(), tz, "yyyy-M-d")
    .split("-")
    .map(Number);
  const [y2, m2, d2] = formatInTz(iso, tz, "yyyy-M-d").split("-").map(Number);
  return Math.round(
    (Date.UTC(y2, m2 - 1, d2) - Date.UTC(y1, m1 - 1, d1)) / DAY_MS,
  );
};

/**
 * The earliest round whose promotion has not started yet. Round status and
 * the active-round slot describe other things, so only the timeline counts.
 */
const findNextRound = (rounds, nowMs) =>
  (rounds ?? [])
    .filter((r) => {
      const start = toTime(r?.timeline?.promotionStartAt);
      return start !== null && start > nowMs;
    })
    .sort(
      (a, b) =>
        toTime(a.timeline.promotionStartAt) -
        toTime(b.timeline.promotionStartAt),
    )[0] ?? null;

/**
 * The checklist: a Register row, then one training row per role whose
 * onboarding course counts. The rows are independent; any can be done
 * first. `hint` is the line under an open row, or the word on the right of
 * a done one.
 */
const buildRows = ({
  register,
  trainingRoles,
  trainingHint = null,
  trainingTone = BannerTone.NORMAL,
}) => [
  {
    key: "register",
    kind: RowKind.REGISTER,
    label: COPY.rows.register,
    ...register,
  },
  ...trainingRoles.map(({ role, isDone }) => ({
    key: `training-${role}`,
    kind: RowKind.TRAINING,
    role,
    label: COPY.rows.training(role),
    state: isDone ? RowState.DONE : RowState.TODO,
    hint: isDone ? COPY.rows.done : trainingHint,
    tone: isDone ? BannerTone.NORMAL : trainingTone,
  })),
];

const REGISTERED = {
  state: RowState.DONE,
  hint: COPY.rows.registered,
  tone: BannerTone.NORMAL,
};

const noRound = ({ rounds, nowMs, tz }) => {
  const next = findNextRound(rounds, nowMs);
  return {
    kind: BannerKind.NO_ROUND,
    title: COPY.fallbackTitle,
    rows: null,
    tone: BannerTone.NORMAL,
    lead: COPY.leadNext,
    next: next
      ? COPY.nextRoundScheduled(
          next.name,
          formatDay(next.timeline.promotionStartAt, tz),
        )
      : COPY.nextRoundUnscheduled,
    action: null,
    showProfileLine: false,
    showRegistrationEntry: false,
  };
};

/**
 * Derives what the mentorship banner shows from the round taking
 * registrations and where the viewer stands in it.
 *
 * @param {Object} params
 * @param {Date} params.now - The current instant.
 * @param {string} params.timezone - The viewer's IANA zone for dates.
 * @param {string|number|null} params.regRoundId - The round in the
 *   registration slot, or null when none is.
 * @param {string} params.regRoundName - That round's display name.
 * @param {Object|null} params.regTimeline - That round's timeline.
 * @param {boolean} params.isRegistrationOpen - Whether registration is open.
 * @param {string|null} params.registrationDeadlineAt - Shared deadline for
 *   registration and onboarding training.
 * @param {boolean} params.isRegistered - Whether the viewer registered.
 * @param {boolean} params.isTrainingDone - Whether their onboarding training
 *   is done, for every role in `trainingRoles`.
 * @param {Array<{role: "mentor"|"mentee", isDone: boolean}>} [params.trainingRoles] -
 *   The roles whose onboarding course counts: the registered role, or every
 *   role the viewer was admitted as before they register. One training row
 *   each.
 * @param {boolean} params.canViewMatch - Whether matches are viewable now.
 * @param {string|null} params.matchStatus - The viewer's match status.
 * @param {Array<{isActive?: boolean|null}>} [params.partners] - The viewer's
 *   partners in the round, as the match result reports them.
 * @param {Array<Object>} params.rounds - Every round, with timelines.
 * @returns {{
 *   kind: string,
 *   title: string,
 *   rows: Array<{key: string, kind: string, role?: string, label: string,
 *     state: string, hint: string|null, tone: string}>|null,
 *   tone: string,
 *   lead: string|null,
 *   next: string|null,
 *   action: string|null,
 *   showProfileLine: boolean,
 *   showRegistrationEntry: boolean,
 * }}
 */
export function mentorshipBannerState({
  now,
  timezone,
  regRoundId,
  regRoundName,
  regTimeline,
  isRegistrationOpen,
  registrationDeadlineAt,
  isRegistered,
  isTrainingDone,
  trainingRoles = [],
  canViewMatch,
  matchStatus,
  partners = [],
  rounds,
}) {
  const tz = timezone;
  const nowMs = now.getTime();

  if (regRoundId === null || regRoundId === undefined) {
    return noRound({ rounds, nowMs, tz });
  }

  const promotionStartMs = toTime(regTimeline?.promotionStartAt);
  if (
    !isRegistrationOpen &&
    promotionStartMs !== null &&
    nowMs < promotionStartMs
  ) {
    return noRound({ rounds, nowMs, tz });
  }

  const title = regRoundName || COPY.fallbackTitle;
  const deadlineAt =
    registrationDeadlineAt ?? regTimeline?.onboardingDeadlineAt ?? null;
  const deadlineMs = toTime(deadlineAt);
  const matchAtIso = regTimeline?.matchNotificationAt ?? null;
  const matchAtMs = toTime(matchAtIso);
  const matchDatePassed = matchAtMs !== null && nowMs >= matchAtMs;
  const isDueSoon =
    deadlineMs !== null && deadlineMs > nowMs && deadlineMs - nowMs < SOON_MS;
  const deadlineDay = deadlineAt ? formatDay(deadlineAt, tz) : null;
  const inDays = () => COPY.inDays(calendarDaysUntil(now, deadlineAt, tz));

  // Once matching is done, editing the profile no longer changes anything
  // for this round, whatever the viewer's status.
  const base = {
    title,
    lead: COPY.leadNext,
    action: null,
    showProfileLine: !matchDatePassed,
    showRegistrationEntry: true,
  };

  // A status that ends the viewer's part in the round: no bar, no action,
  // no profile line, and the registration can no longer be updated.
  const finished = (kind, next) => ({
    ...base,
    kind,
    rows: null,
    tone: BannerTone.MUTED,
    lead: null,
    next,
    showProfileLine: false,
    showRegistrationEntry: false,
  });
  const notTakingPart = () =>
    finished(BannerKind.NOT_TAKING_PART, COPY.notTakingPart(title));
  const withdrawn = () => finished(BannerKind.WITHDRAWN, COPY.withdrawn(title));

  // Only once every row is done does the card say when matches come out.
  const awaitingMatches = () => ({
    ...base,
    kind: BannerKind.AWAITING_MATCHES,
    rows: buildRows({ register: REGISTERED, trainingRoles }),
    tone: BannerTone.NORMAL,
    lead: null,
    next:
      matchAtIso && !matchDatePassed
        ? COPY.allSetMatchesOn(formatDay(matchAtIso, tz))
        : COPY.allSetMatchesSoon,
  });

  if (!isRegistered) {
    if (isRegistrationOpen) {
      // Training has no due date until a registration stamps one.
      const tone = isDueSoon ? BannerTone.AMBER : BannerTone.NORMAL;
      return {
        ...base,
        kind: BannerKind.REGISTER,
        rows: buildRows({
          register: {
            state: RowState.TODO,
            hint: !deadlineDay
              ? null
              : isDueSoon
                ? COPY.rows.registerBySoon(deadlineDay, inDays())
                : COPY.rows.registerBy(deadlineDay),
            tone,
          },
          trainingRoles,
        }),
        tone,
        lead: null,
        next: null,
      };
    }
    if (canViewMatch || matchDatePassed) {
      return noRound({ rounds, nowMs, tz });
    }
    return {
      ...base,
      kind: BannerKind.REGISTRATION_CLOSED,
      // Training keeps its button: a finished course still counts next
      // round.
      rows: buildRows({
        register: {
          state: RowState.MISSED,
          hint: COPY.rows.registrationClosed,
          tone: BannerTone.MUTED,
        },
        trainingRoles,
      }),
      tone: BannerTone.MUTED,
      lead: null,
      next: COPY.registrationClosed(title),
      showProfileLine: false,
    };
  }

  if (canViewMatch) {
    const wasPaired = partners.length > 0;
    const isEveryPairingEnded =
      wasPaired && partners.every((partner) => partner.isActive === false);
    // A pairing that has ended keeps the registration viewable, unlike
    // leaving the round.
    const pairingEnded = (next) => ({
      ...finished(BannerKind.PAIRING_ENDED, next),
      showRegistrationEntry: true,
    });

    if (matchStatus === MatchStatus.WITHDRAWN) return withdrawn();
    if (matchStatus === MatchStatus.MATCHED) {
      if (isEveryPairingEnded) return pairingEnded(COPY.pairingEnded(title));
      return {
        ...base,
        kind: BannerKind.MATCHED,
        rows: null,
        tone: BannerTone.NORMAL,
        next: COPY.matched,
        action: BannerAction.MATCH_RESULT,
        showProfileLine: false,
      };
    }
    if (matchStatus === MatchStatus.UNMATCHED) {
      // Only a partner leaving or an admin ending the pair moves someone to
      // un_matched (leaving themselves makes them withdrawn), and it puts
      // them back in the pool, so a new match is still possible.
      if (wasPaired) return pairingEnded(COPY.pairingEndedMayRematch(title));
      return {
        ...base,
        kind: BannerKind.UNMATCHED,
        rows: null,
        tone: BannerTone.MUTED,
        lead: null,
        next: COPY.unmatched,
        showProfileLine: false,
      };
    }
    // The same rejected status covers an application turned down and
    // someone who took part and left; only the latter has a pairing.
    if (matchStatus === MatchStatus.REJECTED) {
      return wasPaired
        ? finished(
            BannerKind.PARTICIPATION_ENDED,
            COPY.participationEnded(title),
          )
        : notTakingPart();
    }
    // Still signed up after the announcement. Training still not done
    // means it was not done at matching either, which keeps a person out of
    // the pool, so that is said; any other cause is not known here.
    if (!isTrainingDone) {
      return {
        ...finished(BannerKind.TRAINING_MISSED, COPY.trainingMissed(title)),
        showRegistrationEntry: true,
      };
    }
    return {
      ...finished(BannerKind.RESULT_NOT_READY, COPY.resultNotReady(title)),
      showRegistrationEntry: true,
    };
  }

  if (matchDatePassed) {
    return noRound({ rounds, nowMs, tz });
  }

  // Rejected and withdrawn come from the viewer's own standing, so the
  // server reports them before the announcement too. No pairing is shown
  // yet, so a rejected viewer reads as not taking part.
  if (matchStatus === MatchStatus.REJECTED) return notTakingPart();
  if (matchStatus === MatchStatus.WITHDRAWN) return withdrawn();

  if (isTrainingDone) {
    return awaitingMatches();
  }

  if (deadlineMs !== null && nowMs >= deadlineMs) {
    return {
      ...base,
      kind: BannerKind.TRAINING_OVERDUE,
      rows: buildRows({
        register: REGISTERED,
        trainingRoles,
        trainingHint: COPY.rows.trainingWasDue(deadlineDay),
        trainingTone: BannerTone.AMBER,
      }),
      tone: BannerTone.AMBER,
      lead: COPY.leadOverdue,
      next: COPY.trainingOverdue(
        deadlineDay,
        matchAtIso ? formatDay(matchAtIso, tz) : null,
      ),
    };
  }

  // The row carries the due date; the box below speaks up only when it is
  // close.
  const tone = isDueSoon ? BannerTone.AMBER : BannerTone.NORMAL;
  return {
    ...base,
    kind: BannerKind.TRAINING,
    rows: buildRows({
      register: REGISTERED,
      trainingRoles,
      trainingHint: !deadlineDay
        ? null
        : isDueSoon
          ? COPY.rows.trainingDueSoon(deadlineDay, inDays())
          : COPY.rows.trainingDue(deadlineDay),
      trainingTone: tone,
    }),
    tone,
    lead: null,
    next: isDueSoon ? COPY.trainingDueSoonWarning : null,
  };
}
