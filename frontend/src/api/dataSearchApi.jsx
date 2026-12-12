import request from "@/utils/request";

// Every read takes its dates in `timeZone`, the viewer's profile zone (see
// useViewerTimezone), which the page also takes today and its footnotes in.

export async function getTaskBrief({
  startDate,
  endDate,
  projectIds,
  statusList,
  ldaps,
  timeZone,
}) {
  const body = {
    startDate,
    endDate,
    timeZone,
    projectIds,
    statusList,
    ldaps,
  };

  return await request.post(`/tasks/brief`, body);
}

export async function getTaskDetails({ issueIds }) {
  const body = { issueIds };
  return await request.post(`/tasks/detail/batch`, body);
}

export async function getGoogleCalendarEvents({
  startDate,
  endDate,
  calendarIds,
  ldaps,
  timeZone,
}) {
  const body = {
    startDate,
    endDate,
    timeZone,
    calendarIds,
    ldaps,
  };
  return await request.post(`/calendar/events`, body);
}

/**
 * Meeting hours per person and calendar, and the days they cover.
 *
 * @returns {Promise} `data` is `{start_date, end_date, result}`, result
 *   mapping ldap to calendar ID to hours.
 */
export async function getGoogleCalendarHours({
  startDate,
  endDate,
  calendarIds,
  ldaps,
  timeZone,
}) {
  const body = {
    startDate,
    endDate,
    timeZone,
    calendarIds,
    ldaps,
  };
  return await request.post(`/calendar/hours`, body);
}

export async function getGoogleChatMessagesCount({
  startDate,
  endDate,
  spaceIds,
  ldaps,
  timeZone,
}) {
  const body = {
    startDate,
    endDate,
    timeZone,
    spaceIds,
    ldaps,
  };
  return await request.post(`/google/chat/count`, body);
}

export async function getMicrosoftChatMessagesCount({
  ldaps,
  startDate,
  endDate,
  timeZone,
}) {
  const body = {
    ldaps,
    startDate,
    endDate,
    timeZone,
  };
  return await request.post(`/microsoft/chat/count`, body);
}

/**
 * Code activity per ldap: Gerrit changes and GitHub pull requests added up.
 *
 * @param {Object} params
 * @param {string[]} params.ldaps - Whose counts to fetch; empty for every
 *   active intern and employee.
 * @param {string} params.startDate - First day, YYYY-MM-DD.
 * @param {string} params.endDate - Last day, YYYY-MM-DD.
 * @param {string[]} [params.repos] - Only these repositories; omit for all.
 * @param {string} params.timeZone - IANA zone the days are taken in.
 * @returns {Promise<Object>} The response; its data maps each ldap to
 *   merged, loc_merged, reviewed, closed, under_review, and
 *   code_covered_start and code_covered_end, the first and last moment
 *   counted.
 */
export async function getCodeStats({
  ldaps,
  startDate,
  endDate,
  repos,
  timeZone,
}) {
  const body = { ldaps, startDate, endDate, timeZone, repos };
  return await request.post("/code/stats", body);
}

export async function getMicrosoftChatTopics() {
  return await request.get("/microsoft/chat/topics");
}

export async function getGoogleChatSpaces() {
  return await request.get("/google/chat/spaces");
}

export async function getGoogleCalendars() {
  return await request.get("/calendar/calendars");
}

export async function getTaskProjects() {
  return await request.get("/tasks/projects");
}

/**
 * Every repository with code activity, Gerrit or GitHub.
 *
 * @returns {Promise<Object>} The response; its data is a sorted list of names.
 */
export async function getCodeRepos() {
  return await request.get("/code/repos");
}
