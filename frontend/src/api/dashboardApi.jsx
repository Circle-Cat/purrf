import request from "@/utils/request";
import { API_ENDPOINTS } from "@/constants/ApiEndpoints";
import { resolveViewerTimezone } from "@/utils/dateTime";

/**
 * Sends a POST request to get a summary report.
 * @param {object} params - The parameters for the summary report.
 * @param {string} params.startDate - The start date for the report.
 * @param {string} params.endDate - The end date for the report.
 * @param {boolean} params.includeTerminated - Whether to include terminated members.
 * @param {string[]} params.groups - A list of groups to filter by.
 */
export async function getSummary({
  startDate,
  endDate,
  includeTerminated,
  groups,
}) {
  // The dates come from the browser's local calendar, so they are taken in
  // the browser's zone.
  const body = {
    startDate,
    endDate,
    timeZone: resolveViewerTimezone(),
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

export async function getMySummary({ startDate, endDate }) {
  return await request.post(API_ENDPOINTS.MY_INTERNAL_ACTIVITY_SUMMARY, {
    startDate,
    endDate,
    timeZone: resolveViewerTimezone(),
  });
}
