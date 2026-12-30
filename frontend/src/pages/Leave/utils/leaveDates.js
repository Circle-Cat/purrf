import { LEAVE_REGION } from "@/constants/LeaveRequest";

/**
 * Rendering for the dates, times and lengths a leave request carries.
 *
 * A business date is a calendar day in the employee's region, with no time in
 * it. Nothing here
 * constructs a Date: passing `2026-10-01` through the browser's clock renders
 * it as 30 September for anybody west of UTC, and a leave calendar belongs to
 * a region rather than to each viewer.
 *
 * For the same reason none of this uses `resolveViewerTimezone()`. That helper
 * is right for a meeting, which happens at an instant, and wrong for a holiday,
 * which happens on a date.
 */

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

const ZONES = {
  [LEAVE_REGION.CN]: "Asia/Shanghai",
  [LEAVE_REGION.US]: "America/Los_Angeles",
};

/**
 * Label for the one place per view that says which calendar these dates are on.
 *
 * The zone is named in IANA form, the way `utils/dateTime.js` prints one, so
 * every zone the app shows reads the same. An offset would also go stale the
 * moment a zone changed its rules or moved to daylight saving time.
 *
 * @param {string} region One of LEAVE_REGION.
 * @returns {string}
 */
export const calendarZoneLabel = (region) =>
  `Dates in ${ZONES[region] ?? ZONES[LEAVE_REGION.CN]}`;

/**
 * The working week, shown beside each leave calendar so nobody has to work out
 * which days count.
 *
 * Written out rather than fetched: it mirrors `REGION_RULES` in
 * `backend/leave/leave_policy.py`, and changing one means changing the other.
 *
 * @param {string} region One of LEAVE_REGION.
 * @returns {string}
 */
export const workweekLabel = (region) =>
  region === LEAVE_REGION.US
    ? "Working days are Monday to Friday. Saturday and Sunday are days off."
    : "Working days are Tuesday to Saturday. Sunday and Monday are days off.";

const HOURS_PER_DAY = 8;

/**
 * Renders a length of leave in the unit its region counts in: whole days in
 * the United States, hours as the server sent them in China.
 *
 * @param {string|number} hours
 * @param {string} region One of LEAVE_REGION.
 * @returns {string} e.g. `2 days` or `16.00 h`.
 */
export const formatAmount = (hours, region) => {
  if (region !== LEAVE_REGION.US) return `${hours} h`;
  const days = Number((Number(hours) / HOURS_PER_DAY).toFixed(2));
  return `${days} ${Math.abs(days) === 1 ? "day" : "days"}`;
};

/**
 * Reads a signed whole number of days as the hours the server keeps.
 *
 * @param {string} days As typed, e.g. `-1`.
 * @returns {string} e.g. `-8.00`, or an empty string for anything else.
 */
export const daysToHours = (days) => {
  const typed = days.trim();
  if (!/^[+-]?\d+$/.test(typed) || Number(typed) === 0) return "";
  return (Number(typed) * HOURS_PER_DAY).toFixed(2);
};

const parts = (iso) => {
  const [year, month, day] = iso.split("-");
  return { year, month: MONTHS[Number(month) - 1], day: String(Number(day)) };
};

/**
 * Renders one business date.
 *
 * @param {string|null|undefined} iso A `YYYY-MM-DD` date, or nothing.
 * @returns {string} e.g. `Oct 1, 2026`, or an empty string.
 */
export const formatBusinessDate = (iso) => {
  if (!iso) return "";
  const { year, month, day } = parts(iso);
  return `${month} ${day}, ${year}`;
};

/**
 * Renders a span of business dates, collapsing a single day.
 *
 * @param {string} startIso First day, `YYYY-MM-DD`.
 * @param {string} endIso Last day, `YYYY-MM-DD`.
 * @returns {string} e.g. `Aug 13 – Aug 15, 2026`.
 */
export const formatBusinessRange = (startIso, endIso) => {
  if (!startIso || !endIso) return formatBusinessDate(startIso || endIso);
  if (startIso === endIso) return formatBusinessDate(startIso);

  const start = parts(startIso);
  const end = parts(endIso);
  if (start.year === end.year) {
    return `${start.month} ${start.day} – ${end.month} ${end.day}, ${end.year}`;
  }
  return `${formatBusinessDate(startIso)} – ${formatBusinessDate(endIso)}`;
};

/**
 * Renders the hours a single-day request covers.
 *
 * These are wall-clock times with no zone attached -- the server only ever
 * subtracts one from the other -- so they are shown as they arrived.
 *
 * @param {string|null} startTime e.g. `09:00:00`.
 * @param {string|null} endTime e.g. `13:30:00`.
 * @returns {string} e.g. `09:00 – 13:30`, or an empty string for whole days.
 */
export const formatTimeSpan = (startTime, endTime) => {
  if (!startTime || !endTime) return "";
  return `${startTime.slice(0, 5)} – ${endTime.slice(0, 5)}`;
};

/**
 * Renders how many working days a request takes hours from.
 *
 * @param {number|null|undefined} count From the server's `workdays`.
 * @returns {string} e.g. `3 working days`, or an empty string when unknown.
 */
export const formatWorkdays = (count) => {
  if (count === null || count === undefined) return "";
  return count === 1 ? "1 working day" : `${count} working days`;
};

/**
 * Renders the days off inside a request's range that it takes no hours for.
 *
 * @param {Array<{date: string, holidayName: string|null}>|null|undefined} days
 *   From the server's `daysNotCounted`; a null holiday name is a weekend day.
 * @returns {string} e.g. `Jun 19 (Dragon Boat Festival), Jun 21 (weekend)`,
 *   or an empty string when nothing was skipped.
 */
export const formatDaysNotCounted = (days) => {
  if (!days || days.length === 0) return "";
  return days
    .map(({ date, holidayName }) => {
      const { month, day } = parts(date);
      return `${month} ${day} (${holidayName || "weekend"})`;
    })
    .join(", ");
};
