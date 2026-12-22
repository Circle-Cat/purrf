import { formatDateFromParts } from "@/pages/Profile/utils";
import {
  isCompleteEducationRow,
  isCompleteExperienceRow,
} from "@/pages/Profile/profileValidation";

/**
 * Map `ApplicationForm`'s `profileValue` into candidate NEW rows for
 * profile write-back, in PATCH-request shape. Only complete rows are
 * included (see `isCompleteEducationRow`/`isCompleteExperienceRow`) -- the
 * backend's profile DTO requires those fields and would reject the whole
 * PATCH otherwise. Row `id`s are dropped: this form's rows carry local
 * `rpf-*` ids that don't exist in the profile DB, so omitting `id` makes
 * each row a fresh create. Personal fields are intentionally excluded --
 * this form never collects the timezone/communicationMethod the backend's
 * `user` object requires.
 *
 * @param {{education?: object[], experience?: object[]}} profileValue
 * @returns {{education: object[], workHistory: object[]}}
 */
export const buildNewWriteBackRows = (profileValue) => {
  // One `now` for the whole build, and never handed to `filter` bare: the row
  // rules take `(row, now)` and `filter` calls back with (row, index, array),
  // so the second row would be judged against the number 1.
  const now = new Date();
  const education = (profileValue.education ?? [])
    .filter((row) => isCompleteEducationRow(row, now))
    .map((row) => ({
      // Present only for a row that came from the profile, so the backend
      // updates that row; a row added here has none and is created.
      ...(row.profileRowId != null ? { id: row.profileRowId } : {}),
      school: row.institution,
      degree: row.degree,
      fieldOfStudy: row.field,
      startDate: formatDateFromParts(row.startMonth, row.startYear),
      endDate: formatDateFromParts(row.endMonth, row.endYear),
    }));

  const workHistory = (profileValue.experience ?? [])
    .filter((row) => isCompleteExperienceRow(row, now))
    .map((row) => ({
      ...(row.profileRowId != null ? { id: row.profileRowId } : {}),
      title: row.title,
      companyOrOrganization: row.company,
      isCurrentJob: row.isCurrentlyWorking,
      startDate: formatDateFromParts(row.startMonth, row.startYear),
      endDate: row.isCurrentlyWorking
        ? null
        : formatDateFromParts(row.endMonth, row.endYear),
    }));

  return { education, workHistory };
};

/**
 * Whether the application form collected any personal input worth writing
 * back (first/last name, LinkedIn, or timezone). Used to skip the profile
 * fetch entirely when there is nothing personal AND no complete rows.
 *
 * @param {{firstName?: string, lastName?: string, linkedin?: string, timezone?: string}|undefined} personal
 * @returns {boolean}
 */
export const hasPersonalWriteBackInput = (personal) =>
  Boolean(
    personal?.firstName?.trim() ||
    personal?.lastName?.trim() ||
    personal?.linkedin?.trim() ||
    personal?.timezone?.trim(),
  );

/**
 * Build the six-key `user` request object from the form's personal fields
 * (mirroring PersonalEditModal's payload; the backend UsersRequestDto requires
 * firstName/lastName/timezone/communicationMethod).
 *
 * `preferredName` and `communicationMethod` aren't collected by the form and
 * pass through fetched (communicationMethod defaulting to "email"). The
 * required fields fall back to the fetched ones when blank. LinkedIn is
 * optional, so one the candidate cleared is cleared on the profile too.
 *
 * @param {object|undefined} fetchedUser - `profile.user` from `getMyProfile`.
 * @param {{firstName?: string, lastName?: string, linkedin?: string, timezone?: string}|undefined} personal
 * @returns {object} Six-key user request object.
 */
const buildUserWriteBack = (fetchedUser, personal) => {
  const fetched = fetchedUser ?? {};
  return {
    firstName: personal?.firstName?.trim() || fetched.firstName,
    lastName: personal?.lastName?.trim() || fetched.lastName,
    preferredName: fetched.preferredName,
    timezone: personal?.timezone?.trim() || fetched.timezone,
    linkedinLink:
      personal?.linkedin == null
        ? fetched.linkedinLink
        : personal.linkedin.trim() || null,
    communicationMethod: fetched.communicationMethod ?? "email",
  };
};

/**
 * Build the profile PATCH payload that makes the profile match what the
 * candidate entered in the application form.
 *
 * The candidate is asked before this runs, so replacing -- deletions included
 * -- is what they agreed to. What makes that safe is the scope: only a block
 * that was on their screen can be written. `profileConfig` can narrow the form
 * to a subset of the profile or hide a section outright, and a block nobody
 * was shown is a block nobody reviewed.
 *
 * Nothing is compared with the stored profile here. The backend replaces a
 * PATCHed list wholesale and skips the write when nothing in it changed.
 *
 * @param {object|undefined} fetchedUser - `profile.user` from `getMyProfile`,
 *   for the fields the form does not collect.
 * @param {{education: object[], workHistory: object[]}} newRows - Output of
 *   `buildNewWriteBackRows`.
 * @param {{firstName?: string, lastName?: string, linkedin?: string, timezone?: string}|undefined} personal -
 *   The form's `profileValue.personal`.
 * @param {{education: boolean, workExperience: boolean}} [shown] - Which
 *   blocks the posting rendered, and so which may be written.
 * @returns {{user: object, education?: object[], workHistory?: object[]}}
 */
export const buildWriteBackPayload = (
  fetchedUser,
  newRows,
  personal,
  shown = { education: true, workExperience: true },
) => ({
  user: buildUserWriteBack(fetchedUser, personal),
  ...(shown.education ? { education: newRows.education } : {}),
  ...(shown.workExperience ? { workHistory: newRows.workHistory } : {}),
});
