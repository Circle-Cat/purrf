import { formatInTz } from "@/utils/dateTime";

/** Marks a code count that covers whole weeks, and starts its footnote. */
export const CODE_WEEKS_MARK = "*";

const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * The whole weeks behind the code counts, when they are not the range picked,
 * in the viewer's zone.
 *
 * Code counts are stored per UTC week, so the backend reads a range as every
 * whole week it touches and says which, as `code_week_start` (a Monday) and
 * `code_week_end` (a Sunday). Shown from 00:00 UTC that Monday to 00:00 UTC
 * the Monday after the Sunday, in the viewer's zone and to the hour, only
 * when the weeks are not the days picked.
 *
 * @param {Object} params
 * @param {string} params.startDate - First day picked, "yyyy-MM-dd".
 * @param {string} params.endDate - Last day picked, "yyyy-MM-dd".
 * @param {string|null|undefined} params.weekStart - Monday the counts start on.
 * @param {string|null|undefined} params.weekEnd - Sunday the counts end on.
 * @param {string} params.tz - IANA zone to show the times in.
 * @returns {string|null} "Nov 30, 2026 08:00 – Dec 7, 2026 08:00
 *   (Asia/Shanghai)"; null when the weeks are the range picked or are not
 *   known.
 */
export const codeWeeksRange = ({
  startDate,
  endDate,
  weekStart,
  weekEnd,
  tz,
}) => {
  if (!weekStart || !weekEnd) return null;
  if (weekStart === startDate && weekEnd === endDate) return null;
  const from = `${weekStart}T00:00:00Z`;
  const until = new Date(
    Date.parse(`${weekEnd}T00:00:00Z`) + DAY_MS,
  ).toISOString();
  const at = (iso) => formatInTz(iso, tz, "MMM d, yyyy HH:mm");
  return `${at(from)} – ${at(until)} (${tz})`;
};

/**
 * The footnote under Merged PRs and Merged LOC on the dashboards.
 *
 * @param {string} range - From {@link codeWeeksRange}.
 * @returns {string}
 */
export const mergedCountsNote = (range) =>
  `${CODE_WEEKS_MARK} Merged PRs and Merged LOC count whole weeks: ${range}.`;

/**
 * The line above the Code report, where every count but the open pull
 * requests covers whole weeks.
 *
 * @param {string} range - From {@link codeWeeksRange}.
 * @returns {string}
 */
export const codeReportNote = (range) =>
  `Code counts cover whole weeks: ${range}.`;

/**
 * The line above the Tasks report, where the finished counts and their story
 * points cover whole weeks; open issues are counted as they are now.
 *
 * @param {string} range - From {@link codeWeeksRange}.
 * @returns {string}
 */
export const tasksReportNote = (range) =>
  `Done counts and story points cover whole weeks: ${range}.`;
