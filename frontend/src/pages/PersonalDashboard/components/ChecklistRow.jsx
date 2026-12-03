import { Check, X } from "lucide-react";

import { cn } from "@/lib/utils";
import {
  BannerTone,
  RowState,
} from "@/pages/PersonalDashboard/utils/mentorshipBannerState";

const HINT_TONE = {
  [BannerTone.NORMAL]: "text-slate-500",
  [BannerTone.AMBER]: "text-amber-800",
  [BannerTone.MUTED]: "text-slate-500",
};

const ROW_STATE_TEXT = {
  [RowState.DONE]: "done",
  [RowState.TODO]: "to do",
  [RowState.MISSED]: "missed",
};

/** The round mark in front of a checklist row. */
function RowMark({ state }) {
  const base = "flex size-5 shrink-0 items-center justify-center rounded-full";
  if (state === RowState.DONE) {
    return (
      <span className={cn(base, "bg-[#6035F3] text-white")}>
        <Check className="size-3" strokeWidth={3.5} aria-hidden="true" />
      </span>
    );
  }
  if (state === RowState.MISSED) {
    return (
      <span className={cn(base, "bg-slate-400 text-white")}>
        <X className="size-3" strokeWidth={3.5} aria-hidden="true" />
      </span>
    );
  }
  return <span className={cn(base, "border-2 border-slate-300 bg-white")} />;
}

/**
 * One checklist row: its mark, label and hint, and whatever action the row
 * offers.
 *
 * @param {Object} props
 * @param {string} props.testId - The row's data-testid.
 * @param {{key: string, state: string, label: string, hint: string|null, tone?: string}} props.row -
 *   The row: a `RowState`, its label, and a hint shown under an open row
 *   (beside a closed one), tinted by `tone`.
 * @param {import("react").ReactNode} props.action - The row's buttons, if any.
 * @returns {JSX.Element}
 */
export default function ChecklistRow({ testId, row, action }) {
  const isOpen = row.state === RowState.TODO;
  return (
    <li
      data-testid={testId}
      data-state={row.state}
      className="flex min-h-11 flex-wrap items-center gap-3 border-b border-slate-100 py-3 last:border-b-0"
    >
      <RowMark state={row.state} />
      <span className="min-w-0 flex-1">
        <span
          className={cn(
            "block text-sm",
            isOpen && "font-semibold text-slate-900",
            row.state === RowState.DONE && "text-slate-700",
            row.state === RowState.MISSED && "text-slate-500 line-through",
          )}
        >
          {row.label}
          <span className="sr-only"> ({ROW_STATE_TEXT[row.state]})</span>
        </span>
        {isOpen && row.hint && (
          <span className={cn("mt-0.5 block text-xs", HINT_TONE[row.tone])}>
            {row.hint}
          </span>
        )}
      </span>
      {!isOpen && row.hint && (
        <span className="text-sm text-slate-500">{row.hint}</span>
      )}
      {action && <div className="flex flex-wrap gap-2">{action}</div>}
    </li>
  );
}
