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

/**
 * The line above the Chat report, where the message counts cover these days.
 *
 * @param {string} range - From {@link codeWeeksRange}.
 * @returns {string}
 */
export const chatReportNote = (range) =>
  `Chat counts cover ${range}, where some weeks can only be counted whole.`;

/** Weeks of activity kept in full: this week and the 11 before it. */
const WINDOW_WEEKS = 12;

/**
 * The first day whose events are still kept, as the backend's
 * `window_start`: the UTC Monday `WINDOW_WEEKS` weeks back, counting this
 * week as one.
 *
 * @param {Date} [now] - The moment to count back from.
 * @returns {string} "yyyy-MM-dd".
 */
export const activityWindowStart = (now = new Date()) => {
  const today = Date.UTC(
    now.getUTCFullYear(),
    now.getUTCMonth(),
    now.getUTCDate(),
  );
  const sinceMonday = (new Date(today).getUTCDay() + 6) % 7;
  const start = today - (sinceMonday + (WINDOW_WEEKS - 1) * 7) * DAY_MS;
  return new Date(start).toISOString().slice(0, 10);
};

/**
 * The line above the Calendar report when the range picked starts before
 * the window, from whose first day the backend lists events.
 *
 * @param {string} windowStart - From {@link activityWindowStart}.
 * @param {string} tz - IANA zone to show the time in.
 * @returns {string}
 */
export const calendarReportNote = (windowStart, tz) =>
  `Events are kept for the last 12 weeks, so only those from ${formatInTz(
    `${windowStart}T00:00:00Z`,
    tz,
    "MMM d, yyyy HH:mm",
  )} (${tz}) on are listed.`;

/**
 * The line above the Calendar report's meeting hours, when they cover other
 * days than picked.
 *
 * @param {string} range - From {@link codeWeeksRange}.
 * @returns {string}
 */
export const meetingHoursNote = (range) =>
  `Meeting hours cover ${range}, where some weeks can only be counted whole.`;
