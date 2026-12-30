import React from "react";
import { entryTypeLabel } from "@/constants/LeaveRequest";
import {
  formatAmount,
  formatBusinessRange,
} from "@/pages/Leave/utils/leaveDates";

/**
 * BalanceHistoryRow
 *
 * One entry in the balance history ledger.
 * Matches the prototype: title + note on the left, colored hours + date on the right.
 * A request's days arrive as one line from its first day to its last, shown as
 * a range; any other line is a single day. Sick and unpaid leave move no
 * balance, so their line gives the length of the leave and says so.
 *
 * @param {{ entry: object, showPerson?: boolean }} props
 */

const BalanceHistoryRow = ({ entry, showPerson = false }) => {
  const formattedDate = formatBusinessRange(entry.effectiveDate, entry.endDate);

  const value = Number(entry.hours ?? 0);
  const amount = formatAmount(entry.hours ?? "0.00", entry.region);
  const signed = value > 0 ? `+${amount}` : amount;
  const movesNoBalance =
    entry.requestHours !== null && entry.requestHours !== undefined;
  const signClass =
    value > 0
      ? "text-emerald-700"
      : value < 0
        ? "text-rose-600"
        : "text-muted-foreground";

  let personText = null;
  if (showPerson) {
    const userId = entry?.userId;
    const displayName = entry?.name?.trim();
    const displayLdap = entry?.ldap?.trim();

    if (displayName) {
      personText = displayLdap
        ? `${displayName} · ${displayLdap}`
        : displayName;
    } else if (userId) {
      personText = `User ${userId} — unavailable`;
    }
  }

  return (
    <li className="flex items-baseline justify-between gap-4 py-2.5 px-4 sm:px-6">
      <div>
        <span className="text-sm font-medium">{entryTypeLabel(entry)}</span>
        {personText && (
          <div className="text-xs text-muted-foreground">{personText}</div>
        )}

        {entry.note && (
          <p className="mt-0.5 text-xs text-muted-foreground">{entry.note}</p>
        )}
      </div>
      <div className="shrink-0 text-right">
        <span className={`text-sm font-medium tabular-nums ${signClass}`}>
          {movesNoBalance
            ? formatAmount(entry.requestHours, entry.region)
            : signed}
        </span>
        {movesNoBalance && (
          <p className="text-xs text-muted-foreground">Balance unchanged</p>
        )}
        <p className="text-xs tabular-nums text-muted-foreground">
          {formattedDate}
        </p>
      </div>
    </li>
  );
};

export default BalanceHistoryRow;
