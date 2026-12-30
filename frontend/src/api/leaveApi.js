import request from "@/utils/request";
import { API_ENDPOINTS } from "@/constants/ApiEndpoints";

/**
 * Fetches every leave request ever filed against the signed-in user.
 *
 * Decided requests included, deliberately. Nobody carries a manager flag --
 * approving is not a permission, and a manager who gets no leave themselves
 * has no employment profile to read it off -- so an empty list is the only
 * thing that says somebody approves for nobody. Asking for pending alone
 * would make the approvals entry point vanish the moment a manager finished
 * deciding.
 *
 * @returns {Promise<object>} The API envelope; `data` is the request list:
 *   waiting requests oldest first, then decided ones newest first.
 */
export async function getLeaveApprovals() {
  return await request.get(API_ENDPOINTS.LEAVE_APPROVALS);
}

/**
 * Approves or rejects one request filed against the signed-in user.
 *
 * The server checks that the caller is the approver the request was filed
 * against, so a decision that is not yours fails there rather than here.
 *
 * @param {number} requestId - The request being decided.
 * @param {boolean} approve - True to approve, false to reject.
 * @param {string|null} [comment] - Why. Required to reject; the employee is
 *   told it.
 * @returns {Promise<object>} The API envelope; `data` is the decided request.
 */
export async function decideLeaveRequest(requestId, approve, comment = null) {
  return await request.post(API_ENDPOINTS.LEAVE_REQUEST_DECISION(requestId), {
    approve,
    comment,
  });
}

/**
 * Whether the leave feature applies to the signed-in account.
 *
 * "Not covered" and "covered with nothing yet" both look like an empty
 * ledger, so this is asked rather than inferred: showing somebody outside the
 * population a balance of zero reads as an entitlement of nothing rather than
 * as a feature with nothing to do with them.
 *
 * @returns {Promise<object>} The API envelope; `data.isCovered` is the answer.
 */
export async function getLeaveCoverage() {
  return await request.get(API_ENDPOINTS.LEAVE_ME);
}

/**
 * Fetches the signed-in employee's own requests, newest first.
 *
 * @returns {Promise<object>} The API envelope; `data` is the request list.
 */
export async function getMyLeaveRequests() {
  return await request.get(API_ENDPOINTS.LEAVE_REQUESTS);
}

/**
 * Files a leave, sick or exchange request for the signed-in employee.
 *
 * Times are only meaningful on a single day of leave: a range is always whole
 * days and an exchange is always whole days. Sending them anywhere else is
 * refused by the server rather than ignored, so the caller must leave them out.
 *
 * @param {{type: string, startDate: string, endDate: string,
 *          startTime: string|null, endTime: string|null,
 *          reason: string|null}} payload - The request being filed.
 * @returns {Promise<object>} The API envelope; `data` is the stored request.
 */
export async function submitLeaveRequest(payload) {
  return await request.post(API_ENDPOINTS.LEAVE_REQUESTS, payload);
}

/**
 * Works out what a request would come to without filing it: the hours, the
 * working days counted and the days off the range skips. Refused with the
 * same message filing would give when the dates cannot be filed.
 *
 * @param {{type: string, startDate: string, endDate: string,
 *          startTime: string|null, endTime: string|null}} payload
 * @returns {Promise<object>} The API envelope; `data` is
 *   `{hours, workdays, daysNotCounted, isLateNotice, requiredNoticeWorkdays}`.
 */
export async function previewLeaveRequest(payload) {
  return await request.post(API_ENDPOINTS.LEAVE_REQUESTS_PREVIEW, payload);
}

/**
 * Takes back one of the signed-in employee's undecided requests.
 *
 * Only a pending request can be taken back. Approval is the end of the line:
 * putting the hours back afterwards is an admin adjustment with a note on it.
 *
 * @param {number} requestId - The request being withdrawn.
 * @returns {Promise<object>} The API envelope; `data` is the withdrawn request.
 */
export async function withdrawLeaveRequest(requestId) {
  return await request.post(API_ENDPOINTS.LEAVE_REQUEST_WITHDRAW(requestId));
}

/**
 * Fetches the read-only leave constants.
 *
 * @returns {Promise<object>} The API envelope; `data` is the policy.
 */
export async function getLeavePolicy() {
  return await request.get(API_ENDPOINTS.LEAVE_POLICY);
}

/**
 * Fetches one year of company holidays.
 *
 * A year nobody has entered answers with an empty list rather than a 404:
 * absent is a normal state for a year that has not been planned yet.
 *
 * @param {string} region - Whose calendar, one of LEAVE_REGION.
 * @param {number} year - The calendar year.
 * @returns {Promise<object>} The API envelope; `data` is that year's holidays.
 */
export async function getLeaveHolidays(region, year) {
  return await request.get(API_ENDPOINTS.LEAVE_HOLIDAYS_YEAR(year), {
    params: { region },
  });
}

/**
 * Fetches the years that have any company holidays entered.
 *
 * @param {string} region - Whose calendar, one of LEAVE_REGION.
 * @returns {Promise<object>} The API envelope; `data` is the list of years.
 */
export async function getLeaveHolidayYears(region) {
  return await request.get(API_ENDPOINTS.LEAVE_HOLIDAY_YEARS, {
    params: { region },
  });
}

/**
 * Replaces one whole year of company holidays.
 *
 * A year at a time, not a segment at a time. A segment is a way of reading the
 * rows rather than an entity -- it has no id, so there is nothing to address --
 * and anything absent from the payload is deleted.
 *
 * @param {string} region - Whose calendar, one of LEAVE_REGION.
 * @param {number} year - The calendar year being replaced.
 * @param {Array<{name: string, startDate: string, endDate: string,
 *                isExchangeable: boolean}>} segments - The whole year.
 * @returns {Promise<object>} The API envelope; `data` is the stored year.
 */
export async function replaceLeaveHolidays(region, year, segments) {
  return await request.put(
    API_ENDPOINTS.LEAVE_HOLIDAYS_YEAR(year),
    { segments },
    { params: { region } },
  );
}

/**
 * Fetches everybody the accrual engine pays, with their balances.
 *
 * Also carries everybody the engine cannot pay, grouped by reason. Somebody
 * left out of every run is invisible in their own balance -- it stays wherever
 * it was -- so the groups are the point of the page as much as the figures.
 *
 * @returns {Promise<object>} The API envelope; `data` holds `people`,
 *   `excluded` and `profileCount`.
 */
export async function getLeaveBalances() {
  return await request.get(API_ENDPOINTS.LEAVE_BALANCES);
}

/**
 * Writes one hand-made correction to somebody's ledger.
 *
 * Nothing on the server dedupes these -- an administrator may legitimately
 * book several for one person on one day -- so a form that submits twice
 * writes twice. The balance that comes back is what the caller checks against.
 *
 * @param {{userId: number, hours: string, effectiveDate: string,
 *          note: string}} payload - The correction.
 * @returns {Promise<object>} The API envelope; `data.balanceHours` is the
 *   balance the correction produced.
 */
export async function adjustLeaveBalance(payload) {
  return await request.post(API_ENDPOINTS.LEAVE_ADJUSTMENTS, payload);
}

/**
 * Fetches the signed-in employee's own leave ledger entries and current balance.
 *
 * Takes no parameters and reads directly from the user ID in the token.
 * Hours are returned as server-formatted strings and should not be calculated locally.
 *
 * @returns {Promise<object>} The API envelope; `data` contains `balanceHours` and `entries`.
 */
export async function getMyLeaveLedger() {
  return await request.get(API_ENDPOINTS.LEAVE_ME_LEDGER);
}

/**
 * Fetches the company-wide leave ledger entries with optional person and region
 * filtering, and pagination.
 *
 * Designed for administrators (requires LEAVE_ADMIN permission).
 * Hours are returned as server-formatted strings and should not be calculated locally.
 *
 * @param {object} params - The query parameters.
 * @param {number|null} [params.userId] - Optional user ID to filter by. Omitted if null/undefined.
 * @param {string} [params.region] - Optional region to filter by, one of LEAVE_REGION.
 * @param {number} [params.page=1] - Page number (1-based).
 * @param {number} [params.pageSize=50] - Number of items per page.
 * @returns {Promise<object>} The API envelope; `data` contains `entries`, `page`, `pageSize`, and `totalEntries`.
 */
export async function getLeaveLedger({
  userId,
  region,
  page = 1,
  pageSize = 50,
} = {}) {
  const params = {
    page,
    pageSize,
  };

  if (userId !== null && userId !== undefined) {
    params.userId = userId;
  }
  if (region) {
    params.region = region;
  }

  return await request.get(API_ENDPOINTS.LEAVE_LEDGER, { params });
}
