import { TZDate } from "@date-fns/tz";

import { formatInTz } from "@/utils/dateTime";

/** Marks a count that covers other days than picked, and starts its footnote. */
export const CODE_WEEKS_MARK = "*";

const DAY_MS = 24 * 60 * 60 * 1000;

/** Drops digits past milliseconds, which Date.parse need not read. */
const toMs = (iso) => Date.parse(iso.replace(/(\.\d{3})\d+/, "$1"));

/** 00:00 on a "yyyy-MM-dd" day in tz, plus `addDays`, as epoch ms. */
const midnightInTz = (ymd, tz, addDays = 0) => {
  const [y, m, d] = ymd.split("-").map(Number);
  return +new TZDate(y, m - 1, d + addDays, tz);
};

/**
 * The time a count really covers, when it is not the range picked, in the
 * viewer's zone.
 *
 * Weeks before the activity window are kept only as UTC weekly totals, so
 * the backend counts them whole, from 00:00 UTC on a Monday to the end of a
 * Sunday, and the days after them to the day in the zone asked in. It says
 * what it covered as its first and last moment. Shown from the first moment
 * to the one after the last, to the hour, only when that is not the range
 * picked: 00:00 on its first day to 00:00 after its last, in tz. A start
 * moved up to the window's first moment counts as the range picked: the
 * records before it are gone, but nothing was counted whole.
 *
 * @param {Object} params
 * @param {string} params.startDate - First day picked, "yyyy-MM-dd".
 * @param {string} params.endDate - Last day picked, "yyyy-MM-dd".
 * @param {string|null|undefined} params.from - First moment counted, ISO.
 * @param {string|null|undefined} params.until - Last moment counted, ISO.
 * @param {string|null|undefined} params.tz - IANA zone the range was asked
 *   in and is shown in.
 * @returns {string|null} "Aug 31, 2026 08:00 – Dec 7, 2026 00:00
 *   (Asia/Shanghai)"; null when it is the range picked or is not known.
 */
export const coveredRange = ({ startDate, endDate, from, until, tz }) => {
  if (!from || !until || !tz || !startDate || !endDate) return null;
  const first = toMs(from);
  // The moment after the last: the end of a day is its last microsecond or
  // second, so the next whole second is the following midnight.
  const after = Math.floor(toMs(until) / 1000) * 1000 + 1000;
  if (Number.isNaN(first) || Number.isNaN(after)) return null;
  const pickedStart = midnightInTz(startDate, tz);
  const windowStart = Date.parse(`${activityWindowStart()}T00:00:00Z`);
  const startsAsPicked =
    first === pickedStart || (first === windowStart && first > pickedStart);
  if (startsAsPicked && after === midnightInTz(endDate, tz, 1)) {
    return null;
  }
  const at = (ms) =>
    formatInTz(new Date(ms).toISOString(), tz, "MMM d, yyyy HH:mm");
  return `${at(first)} – ${at(after)} (${tz})`;
};

/**
 * The footnote under the activity counts on the dashboards. Tasks, code,
 * meetings and chat all split a range the same way, so the days the code
 * counts cover are the days every count covers. The one exception: when the
 * GitHub event sets are stale, code reads the window's days as whole weeks
 * too, and the footnote then names code's wider days.
 *
 * @param {string} range - From {@link coveredRange}.
 * @returns {string}
 */
export const activityCountsNote = (range) =>
  `${CODE_WEEKS_MARK} Counts cover ${range}, where some weeks can only be counted whole.`;

/**
 * The line above the Code report, where every count but the open pull
 * requests covers these days.
 *
 * @param {string} range - From {@link coveredRange}.
 * @returns {string}
 */
export const codeReportNote = (range) =>
  `Code counts cover ${range}, where some weeks can only be counted whole.`;

/**
 * The line above the Tasks report, where the finished counts and their story
 * points cover these days; open issues are counted as they are now. Weeks
 * before the last 12 are counted whole and their issues are not listed.
 *
 * @param {string} range - From {@link coveredRange}.
 * @returns {string}
 */
export const tasksReportNote = (range) =>
  `Done counts and story points cover ${range}, where some weeks can only be counted whole and their issues are not listed.`;

/**
 * The line above the Chat report, where the message counts cover these days.
 *
 * @param {string} range - From {@link coveredRange}.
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
 * @param {string} range - From {@link coveredRange}.
 * @returns {string}
 */
export const meetingHoursNote = (range) =>
  `Meeting hours cover ${range}, where some weeks can only be counted whole.`;
