import { formatInTz } from "@/utils/dateTime";

/** Marks a count that covers other days than picked, and starts its footnote. */
export const CODE_WEEKS_MARK = "*";

const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * The days behind the code counts, when they are not the range picked, in
 * the viewer's zone.
 *
 * Weeks before the last 12 are kept only as UTC weekly totals, so the backend
 * counts them whole and the days after them to the day, and says which days
 * it covered as `code_week_start` and `code_week_end`. The start is a Monday
 * when older weeks were read; the end is the day picked, or a Sunday when
 * the recent days had to be read as whole weeks too. Shown from 00:00 UTC on
 * the first day to 00:00 UTC the day after the last, in the viewer's zone
 * and to the hour, only when they are not the days picked.
 *
 * @param {Object} params
 * @param {string} params.startDate - First day picked, "yyyy-MM-dd".
 * @param {string} params.endDate - Last day picked, "yyyy-MM-dd".
 * @param {string|null|undefined} params.weekStart - First day counted.
 * @param {string|null|undefined} params.weekEnd - Last day counted.
 * @param {string} params.tz - IANA zone to show the times in.
 * @returns {string|null} "Nov 30, 2026 08:00 – Dec 7, 2026 08:00
 *   (Asia/Shanghai)"; null when the days are the range picked or are not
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
 * The footnote under the activity counts on the dashboards. Tasks, code,
 * meetings and chat all split a range the same way, so the days the code
 * counts cover are the days every count covers. The one exception: when the
 * GitHub event sets are stale, code reads the window's days as whole weeks
 * too, and the footnote then names code's wider days.
 *
 * @param {string} range - From {@link codeWeeksRange}.
 * @returns {string}
 */
export const activityCountsNote = (range) =>
  `${CODE_WEEKS_MARK} Counts cover ${range}, where some weeks can only be counted whole.`;

/**
 * The line above the Code report, where every count but the open pull
 * requests covers these days.
 *
 * @param {string} range - From {@link codeWeeksRange}.
 * @returns {string}
 */
export const codeReportNote = (range) =>
  `Code counts cover ${range}, where some weeks can only be counted whole.`;

/**
 * The line above the Tasks report, where the finished counts and their story
 * points cover these days; open issues are counted as they are now. Weeks
 * before the last 12 are counted whole and their issues are not listed.
 *
 * @param {string} range - From {@link codeWeeksRange}.
 * @returns {string}
 */
export const tasksReportNote = (range) =>
  `Done counts and story points cover ${range}, where some weeks can only be counted whole and their issues are not listed.`;
