import request from "@/utils/request";
import { API_ENDPOINTS } from "@/constants/ApiEndpoints";

/**
 * Sends a POST request to get a summary report.
 * @param {object} params - The parameters for the summary report.
 * @param {string} params.startDate - The start date for the report.
 * @param {string} params.endDate - The end date for the report.
 * @param {boolean} params.includeTerminated - Whether to include terminated members.
 * @param {string[]} params.groups - A list of groups to filter by.
 * @param {string} params.timeZone - IANA zone the dates are taken in, the
 *   viewer's profile zone.
 */
export async function getSummary({
  startDate,
  endDate,
  includeTerminated,
  groups,
  timeZone,
}) {
  const body = {
    startDate,
    endDate,
    timeZone,
    includeTerminated,
    groups,
  };

  return await request.post(`/summary`, body);
}

export async function getLdapsAndDisplayNames({ status, groups }) {
  const params = new URLSearchParams();
  if (groups && groups.length > 0) {
    groups.forEach((group) => {
      params.append("groups[]", group);
    });
  }

  const url = `/microsoft/${status}/ldaps?${params.toString()}`;
  return await request.get(url);
}

export async function getMySummary({ startDate, endDate, timeZone }) {
  return await request.post(API_ENDPOINTS.MY_INTERNAL_ACTIVITY_SUMMARY, {
    startDate,
    endDate,
    timeZone,
  });
}
