import { ROUTE_PATHS } from "@/constants/RoutePaths";
import { RowState } from "@/pages/PersonalDashboard/utils/mentorshipBannerState";

export const TRAINING_PATH = `${ROUTE_PATHS.PROFILE}#training`;

export const RESIDENCY_COPY = Object.freeze({
  title: "Residency",
  lead: "Finish these to get started with your residency.",
  checklistLabel: "Residency checklist",
  onboarding: "Complete the Residency Program Onboarding course",
  culture: "Complete the Corporate Culture course",
  mentee: "Apply to the Mentorship program as a mentee",
  done: "Done",
  goToTraining: "Go to training",
  apply: "Apply",
  continueApplication: "Continue application",
  draftSaved: "Draft saved, not submitted yet",
  browsePositions: "Browse positions",
  noMenteePosting: "No mentee posting is open right now",
});

const COURSES = [
  {
    key: "onboarding",
    category: "residency_program_onboarding",
    label: RESIDENCY_COPY.onboarding,
  },
  {
    key: "culture",
    category: "corporate_culture_course",
    label: RESIDENCY_COPY.culture,
  },
];

const isMentee = (item) =>
  item.jobKind === "activity" && item.mentorshipRole === "mentee";

/**
 * Where the mentee row sends someone who has not applied: their saved
 * draft if its posting still takes applications, else the one open mentee
 * posting, else the browse page (with a hint when nothing is open).
 */
const menteeAction = (drafts, openJobs) => {
  const draft = drafts.find((d) => isMentee(d) && d.acceptingApplications);
  if (draft) {
    return {
      label: RESIDENCY_COPY.continueApplication,
      to: ROUTE_PATHS.RECRUITING_JOB_APPLY(draft.jobId),
      hint: RESIDENCY_COPY.draftSaved,
    };
  }
  const open = openJobs.filter(
    (j) => j.kind === "activity" && j.mentorshipRole === "mentee",
  );
  if (open.length === 1) {
    return {
      label: RESIDENCY_COPY.apply,
      to: ROUTE_PATHS.RECRUITING_JOB_APPLY(open[0].id),
      hint: null,
    };
  }
  return {
    label: open.length ? RESIDENCY_COPY.apply : RESIDENCY_COPY.browsePositions,
    to: ROUTE_PATHS.RECRUITING_JOBS_BROWSE,
    hint: open.length ? null : RESIDENCY_COPY.noMenteePosting,
  };
};

/**
 * The Residency checklist: the two employment courses and a mentee
 * application, in any order. A course counts once its training row is done;
 * the application once one is submitted, whatever became of it (a draft
 * does not count).
 *
 * @param {Object} params
 * @param {Array<{category: string, status: string}>} params.training - The
 *   viewer's training rows.
 * @param {Array<{jobKind: string, mentorshipRole: string|null}>} params.applications -
 *   Their submitted applications.
 * @param {Array<{jobId: number, jobKind: string, mentorshipRole: string|null, acceptingApplications: boolean}>} params.drafts -
 *   Their saved, unsubmitted drafts.
 * @param {Array<{id: number, kind: string, mentorshipRole: string|null}>} params.openJobs -
 *   The postings open to applications.
 * @returns {Array<{key: string, state: string, label: string, hint: string|null, action: {label: string, to: string}|null}>}
 */
export const buildResidencyRows = ({
  training = [],
  applications = [],
  drafts = [],
  openJobs = [],
}) => {
  const courseRows = COURSES.map(({ key, category, label }) => {
    const isDone = training.some(
      (t) => t.category === category && t.status === "done",
    );
    return {
      key,
      state: isDone ? RowState.DONE : RowState.TODO,
      label,
      hint: isDone ? RESIDENCY_COPY.done : null,
      action: isDone
        ? null
        : { label: RESIDENCY_COPY.goToTraining, to: TRAINING_PATH },
    };
  });

  const hasApplied = applications.some(isMentee);
  const menteeRow = hasApplied
    ? {
        key: "mentee",
        state: RowState.DONE,
        label: RESIDENCY_COPY.mentee,
        hint: RESIDENCY_COPY.done,
        action: null,
      }
    : (() => {
        const { label, to, hint } = menteeAction(drafts, openJobs);
        return {
          key: "mentee",
          state: RowState.TODO,
          label: RESIDENCY_COPY.mentee,
          hint,
          action: { label, to },
        };
      })();

  return [...courseRows, menteeRow];
};
