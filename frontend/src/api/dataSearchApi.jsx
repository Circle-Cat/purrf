import request from "@/utils/request";

export async function getJiraIssueBrief({
  startDate,
  endDate,
  projectIds,
  statusList,
  ldaps,
}) {
  const body = {
    startDate,
    endDate,
    projectIds,
    statusList,
    ldaps,
  };

  return await request.post(`/jira/brief`, body);
}

export async function getJiraIssueDetails({ issueIds }) {
  const body = { issueIds };
  return await request.post(`/jira/detail/batch`, body);
}

export async function getGoogleCalendarEvents({
  startDate,
  endDate,
  calendarIds,
  ldaps,
}) {
  const body = {
    startDate,
    endDate,
    calendarIds,
    ldaps,
  };
  return await request.post(`/calendar/events`, body);
}

export async function getGoogleChatMessagesCount({
  startDate,
  endDate,
  spaceIds,
  ldaps,
}) {
  const body = {
    startDate,
    endDate,
    spaceIds,
    ldaps,
  };
  return await request.post(`/google/chat/count`, body);
}

export async function getMicrosoftChatMessagesCount({
  ldaps,
  startDate,
  endDate,
}) {
  const body = {
    ldaps,
    startDate,
    endDate,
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
 * @returns {Promise<Object>} The response; its data maps each ldap to
 *   merged, loc_merged, reviewed, closed and under_review.
 */
export async function getCodeStats({ ldaps, startDate, endDate, repos }) {
  const body = { ldaps, startDate, endDate, repos };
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

export async function getJiraProjects() {
  return await request.get("/jira/projects");
}

/**
 * Every repository with code activity, Gerrit or GitHub.
 *
 * @returns {Promise<Object>} The response; its data is a sorted list of names.
 */
export async function getCodeRepos() {
  return await request.get("/code/repos");
}
