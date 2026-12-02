import { describe, it, expect } from "vitest";

import { ROUTE_PATHS } from "@/constants/RoutePaths";
import { RowState } from "@/pages/PersonalDashboard/utils/mentorshipBannerState";
import {
  RESIDENCY_COPY as COPY,
  TRAINING_PATH,
  buildResidencyRows,
} from "@/pages/PersonalDashboard/utils/residencyChecklist";

const course = (category, status) => ({ category, status });
const ONBOARDING = "residency_program_onboarding";
const CULTURE = "corporate_culture_course";
const menteeApp = { jobId: 31, jobKind: "activity", mentorshipRole: "mentee" };
const menteeJob = (id) => ({ id, kind: "activity", mentorshipRole: "mentee" });
const byKey = (rows) => Object.fromEntries(rows.map((r) => [r.key, r]));

describe("buildResidencyRows", () => {
  it("lists the two courses and the mentee application, in that order", () => {
    const rows = buildResidencyRows({});

    expect(rows.map((r) => r.key)).toEqual(["onboarding", "culture", "mentee"]);
    expect(rows.every((r) => r.state === RowState.TODO)).toBe(true);
  });

  it("counts a course done only when its own row is done", () => {
    const rows = byKey(
      buildResidencyRows({
        training: [
          course(ONBOARDING, "done"),
          course(CULTURE, "in_progress"),
          course("mentorship_mentee_onboarding", "done"),
        ],
      }),
    );

    expect(rows.onboarding).toMatchObject({
      state: RowState.DONE,
      hint: COPY.done,
      action: null,
    });
    expect(rows.culture).toMatchObject({
      state: RowState.TODO,
      action: { label: COPY.goToTraining, to: TRAINING_PATH },
    });
  });

  it("treats a course with no training row as not done", () => {
    const rows = byKey(
      buildResidencyRows({ training: [course(CULTURE, "done")] }),
    );

    expect(rows.onboarding.state).toBe(RowState.TODO);
  });

  it("counts any submitted mentee application, whatever its outcome", () => {
    const rows = byKey(
      buildResidencyRows({
        applications: [{ ...menteeApp, stage: "rejected" }],
      }),
    );

    expect(rows.mentee).toMatchObject({ state: RowState.DONE, action: null });
  });

  it("does not count a mentor or employment application", () => {
    const rows = byKey(
      buildResidencyRows({
        applications: [
          { jobId: 2, jobKind: "activity", mentorshipRole: "mentor" },
          { jobId: 3, jobKind: "employment", mentorshipRole: null },
        ],
      }),
    );

    expect(rows.mentee.state).toBe(RowState.TODO);
  });

  it("continues a saved mentee draft rather than counting it", () => {
    const rows = byKey(
      buildResidencyRows({
        drafts: [{ ...menteeApp, jobId: 58, acceptingApplications: true }],
        openJobs: [menteeJob(58)],
      }),
    );

    expect(rows.mentee).toMatchObject({
      state: RowState.TODO,
      hint: COPY.draftSaved,
      action: {
        label: COPY.continueApplication,
        to: ROUTE_PATHS.RECRUITING_JOB_APPLY(58),
      },
    });
  });

  it("skips a draft whose posting has closed and points at the open one", () => {
    const rows = byKey(
      buildResidencyRows({
        drafts: [{ ...menteeApp, jobId: 58, acceptingApplications: false }],
        openJobs: [menteeJob(64)],
      }),
    );

    expect(rows.mentee.action).toEqual({
      label: COPY.apply,
      to: ROUTE_PATHS.RECRUITING_JOB_APPLY(64),
    });
  });

  it("sends someone to the one open mentee posting", () => {
    const rows = byKey(
      buildResidencyRows({
        openJobs: [
          { id: 70, kind: "activity", mentorshipRole: "mentor" },
          menteeJob(71),
        ],
      }),
    );

    expect(rows.mentee).toMatchObject({
      hint: null,
      action: { label: COPY.apply, to: ROUTE_PATHS.RECRUITING_JOB_APPLY(71) },
    });
  });

  it("sends someone to the browse page when several mentee postings are open", () => {
    const rows = byKey(
      buildResidencyRows({ openJobs: [menteeJob(71), menteeJob(72)] }),
    );

    expect(rows.mentee).toMatchObject({
      hint: null,
      action: { label: COPY.apply, to: ROUTE_PATHS.RECRUITING_JOBS_BROWSE },
    });
  });

  it("says so when no mentee posting is open", () => {
    const rows = byKey(buildResidencyRows({ openJobs: [] }));

    expect(rows.mentee).toMatchObject({
      hint: COPY.noMenteePosting,
      action: {
        label: COPY.browsePositions,
        to: ROUTE_PATHS.RECRUITING_JOBS_BROWSE,
      },
    });
  });
});
