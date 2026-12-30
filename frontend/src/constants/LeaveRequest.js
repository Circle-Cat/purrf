/**
 * The leave request states and types the server sends.
 *
 * Mirrors `backend/common/leave_enums.py`. There is deliberately no state for
 * cancelling an approved request: approval is the end of the line, and hours
 * are put back by an admin adjustment with a note on it.
 */
export const LEAVE_REQUEST_STATUS = {
  PENDING: "pending",
  APPROVED: "approved",
  REJECTED: "rejected",
  WITHDRAWN: "withdrawn",
};

export const LEAVE_REQUEST_TYPE = {
  PAID: "paid",
  SICK: "sick",
  UNPAID: "unpaid",
  EXCHANGE: "exchange",
};

/** Whose weekend, holidays, time zone and leave rules apply to somebody. */
export const LEAVE_REGION = {
  CN: "CN",
  US: "US",
};

export const LEAVE_REGION_LABELS = {
  [LEAVE_REGION.CN]: "China",
  [LEAVE_REGION.US]: "United States",
};

/**
 * What somebody can ask for. The server refuses the rest; this only keeps the
 * form from offering it.
 *
 * @param {string} region One of LEAVE_REGION.
 * @returns {string[]} The request types, in the order they are offered.
 */
export const requestTypesFor = (region) =>
  region === LEAVE_REGION.US
    ? [LEAVE_REQUEST_TYPE.PAID, LEAVE_REQUEST_TYPE.UNPAID]
    : Object.values(LEAVE_REQUEST_TYPE);

/** How each type is named on screen. */
export const LEAVE_TYPE_LABELS = {
  [LEAVE_REQUEST_TYPE.PAID]: "Paid leave",
  [LEAVE_REQUEST_TYPE.SICK]: "Sick leave",
  [LEAVE_REQUEST_TYPE.UNPAID]: "Unpaid leave",
  [LEAVE_REQUEST_TYPE.EXCHANGE]: "Holiday exchange",
};

/**
 * What each type does to the balance, and how the badge for it looks.
 *
 * Three cases, not two. Paid leave deducts, an exchange credits, and sick and
 * unpaid leave do not touch the balance at all. Colour alone would leave the
 * reader to learn a convention, and the surprising case is the one with no
 * sign, so the effect is spelled out rather than implied: visual weight
 * follows whether the balance moves, and the sign says which way.
 */
export const LEAVE_TYPE_EFFECT = {
  [LEAVE_REQUEST_TYPE.EXCHANGE]: { sign: "+", variant: "default" },
  [LEAVE_REQUEST_TYPE.PAID]: { sign: "\u2212", variant: "secondary" },
  [LEAVE_REQUEST_TYPE.SICK]: { sign: null, variant: "outline" },
  [LEAVE_REQUEST_TYPE.UNPAID]: { sign: null, variant: "outline" },
};

/** How each state is named on screen. */
export const LEAVE_STATUS_LABELS = {
  [LEAVE_REQUEST_STATUS.PENDING]: "Awaiting your decision",
  [LEAVE_REQUEST_STATUS.APPROVED]: "Approved",
  [LEAVE_REQUEST_STATUS.REJECTED]: "Rejected",
  [LEAVE_REQUEST_STATUS.WITHDRAWN]: "Withdrawn",
};

/**
 * How sick leave approved on submission is named, and why nobody decided it.
 * The rule itself lives in the backend (`SICK_AUTO_APPROVE_HOURS`); the note
 * repeats the wording the notification uses.
 */
export const AUTO_APPROVED_LABEL = "Approved automatically";
export const AUTO_APPROVAL_NOTE =
  "Sick leave of up to 24 working hours (three working days) needs nobody's decision.";

export const ENTRY_TYPE_LABELS = {
  weekly_accrual: "Weekly accrual",
  leave_deduction: "Leave taken",
  level_change: "Level change",
  manual_adjustment: "Adjustment by administrator",
  exchange_credit: "Holiday worked",
  carryover_forfeit: "Carry-over cap",
  annual_grant: "Yearly paid leave",
  // Approved leave that moves no balance, listed only in the admin ledger.
  sick: "Sick leave",
  unpaid: "Unpaid leave",
};

/**
 * How a ledger line is named.
 *
 * @param {{entryType: string, region?: string}} entry
 * @returns {string}
 */
export const entryTypeLabel = ({ entryType, region }) =>
  entryType === "carryover_forfeit" && region === LEAVE_REGION.US
    ? "Unused days cleared at year end"
    : (ENTRY_TYPE_LABELS[entryType] ?? entryType);
