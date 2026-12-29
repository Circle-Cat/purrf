import { describe, it, expect, vi, beforeEach, onTestFinished } from "vitest";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { toast } from "sonner";
import ApplicationDetailPage from "@/pages/Recruiting/applications/ApplicationDetailPage";
import * as api from "@/api/recruitingApi";
import * as adminApi from "@/api/adminAccountsApi";

vi.mock("@/api/recruitingApi");
// Blocking is no longer a recruiting call: the page raises a request against
// the account-admin API and never blocks anyone itself.
vi.mock("@/api/adminAccountsApi");
// Bazel-sandbox module resolution: `vi.mock("sonner", factory)` doesn't
// intercept the module the component resolved at import time. Spy on the
// real toast instead, matching the rest of the recruiting page tests.
vi.spyOn(toast, "error").mockImplementation(() => {});
vi.spyOn(toast, "success").mockImplementation(() => {});

// The current user id is read via useAuth(); a hoisted mutable holder lets
// each test flip who is viewing (owner / assignee / neither) before render.
// `permissions` defaults to holding the recruiting advance grant (see
// beforeEach) so owner-flow tests exercise a fully-empowered owner; the
// permission-gating tests empty it explicitly.
const authState = vi.hoisted(() => ({ userId: 999, permissions: [] }));
vi.mock("@/context/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { userId: authState.userId },
    permissions: authState.permissions,
  }),
}));

const OWNER_ID = 500;
// The signature block the templates endpoint now ships on its own, so the
// composer can prefill it into an empty body.
const SIGNATURE_HTML =
  "<p>Best,<br><strong>Jane Smith</strong><br>Circle Cat Inc.</p>";
const ASSIGNEE_ID = 10;

/** The interview-evaluator pool offered by the owner-side pickers. */
const INTERVIEW_POOL = [
  { userId: 10, name: "Eve Evaluator", email: "eve@example.com" },
  { userId: 11, name: "Ivan Interviewer", email: "ivan@example.com" },
];

/** The job whose pipeline config carries per-stage default assignees. */
const JOB = {
  id: 1,
  title: "Mentor",
  kind: "employment",
  pipelineConfig: {
    ownerIds: [OWNER_ID],
    stages: [
      { stage: "recruiter_screening", rounds: 1, defaultAssigneeId: 10 },
      { stage: "behavioral", rounds: 1, defaultAssigneeId: 11 },
      { stage: "tech", rounds: 1 },
    ],
  },
};

const SUBMISSION = {
  personal: {
    firstName: "Alice",
    lastName: "Smith",
    linkedin: "https://linkedin.com/in/alice",
    timezone: "America/New_York",
  },
  education: [
    {
      institution: "State University",
      degree: "BS",
      field: "CS",
      startMonth: "August",
      startYear: "2016",
      endMonth: "May",
      endYear: "2020",
      isCurrentlyWorking: false,
    },
  ],
  experience: [
    {
      company: "Acme Corp",
      title: "Engineer",
      startMonth: "June",
      startYear: "2020",
      isCurrentlyWorking: true,
    },
  ],
  answers: { q1: "Yes", q2: "Remote", q3: "First line.\nSecond line." },
};

/** A second job's snapshot, for another-application aggregation fixtures. */
const OTHER_SUBMISSION = {
  personal: { firstName: "Alice", lastName: "Smith" },
  education: [],
  experience: [],
  answers: { q9: "Yes" },
};

/** Build an OtherApplicationDto-shaped payload. */
const makeOtherApplication = ({
  id = 201,
  jobTitle = "Backend Engineer",
  jobKind = "employment",
  stage = "tech",
  resumeAvailable = false,
  emailsVisible = false,
  evaluations = [],
  activity = [],
  comments = [],
  submittedAt,
} = {}) => ({
  application: {
    id,
    jobId: 2,
    userId: 5,
    stage,
    subStatus: "pending",
    tags: null,
    currentRound: 1,
    current: {
      version: 1,
      submission: OTHER_SUBMISSION,
      submittedAt,
    },
  },
  jobTitle,
  jobKind,
  resumeAvailable,
  emailsVisible,
  evaluations,
  activity,
  comments,
  formSchema: {
    questions: [{ id: "q9", type: "short_text", label: "Availability?" }],
  },
});

/** Build an ApplicationDetailDto-shaped payload for a given role/stage. */
const makeDetail = ({
  isOwner = false,
  canView = isOwner,
  assigneeId = ASSIGNEE_ID,
  stage = "recruiter_screening",
  resumeAvailable = true,
  currentRound,
  interview = null,
  viewerTimezone = "America/Los_Angeles",
} = {}) => ({
  application: {
    id: 101,
    jobId: 1,
    userId: 5,
    stage,
    subStatus: "pending",
    tags: null,
    currentRound,
    current: { version: 1, submission: SUBMISSION },
  },
  applicantName: "Alice Smith",
  applicantEmail: "alice@example.com",
  resumeAvailable,
  formSchema: {
    questions: [
      { id: "q1", type: "short_text", label: "Are you authorized to work?" },
      { id: "q3", type: "long_text", label: "Anything else?" },
    ],
  },
  isOwner,
  canView,
  assigneeId,
  interview,
  viewerTimezone,
});

/** An InterviewDto-shaped fixture, as the detail endpoint's `interview` field. */
const INTERVIEW_FIXTURE = {
  interviewId: 7,
  stage: "behavioral",
  round: 1,
  startAt: "2026-08-05T21:00:00Z",
  endAt: "2026-08-05T21:45:00Z",
  meetLink: "https://meet.google.com/abc-defg-hij",
  assigneeId: ASSIGNEE_ID,
  assigneeName: "Eve Evaluator",
  scheduledByName: "Jane Smith",
};

/**
 * Build a confirmed evaluation row for a stage+round, as returned by
 * getEvaluationsForApplication — what the advance-without-evaluation soft
 * reminder checks for before letting an advance through silently.
 */
const confirmedEval = (stage, round = 1, evaluatorId = ASSIGNEE_ID) => ({
  id: 900 + round,
  applicationId: 101,
  stage,
  round,
  evaluatorId,
  responses: {},
  isConfirmed: true,
  confirmedAt: "2026-07-18T00:00:00Z",
});

beforeEach(() => {
  vi.clearAllMocks();
  authState.userId = 999;
  authState.permissions = ["recruiting.application.advance"];
  adminApi.getBlockPreflight.mockResolvedValue({
    data: { applicationCount: 0, interviewTimes: [] },
  });
  adminApi.getUserAdmins.mockResolvedValue({ data: [] });
  // The page reads back any open block request this caller raised, so the
  // automocked module needs a promise here or every test on this page dies in
  // the effect before it renders.
  adminApi.getRaisedBlockRequests.mockResolvedValue({ data: [] });
  api.resumeUrl.mockImplementation(
    (id) => `/api/recruiting/applications/${id}/resume`,
  );
  api.listInterviewPool.mockResolvedValue({ data: INTERVIEW_POOL });
  api.getJob.mockResolvedValue({ data: JOB });
  api.getEvaluationsForApplication.mockResolvedValue({ data: [] });
  api.getApplicationActivity.mockResolvedValue({ data: [] });
  api.getApplicationComments.mockResolvedValue({ data: [] });
  api.getMentionableUsers.mockResolvedValue({ data: [] });
  api.getOtherApplications.mockResolvedValue({
    data: { otherJobs: [], previousSameJob: [] },
  });
  api.getApplicationEmails.mockResolvedValue({
    data: { threads: [], defaultTo: null },
  });
  api.sendApplicationEmail.mockResolvedValue({
    data: { threads: [], defaultTo: null },
  });
  api.getApplicationEmailTemplates.mockResolvedValue({
    data: { templates: [], signatureHtml: "" },
  });
  api.scheduleInterview.mockResolvedValue({ data: {} });
  api.updateInterview.mockResolvedValue({ data: {} });
  api.cancelInterview.mockResolvedValue({ data: null });
});

/** Render the page at the detail route for a given application id. */
const renderPage = (applicationId = 101, search = "") => {
  const router = createMemoryRouter(
    [
      {
        path: "/recruiting/applications/:applicationId",
        element: <ApplicationDetailPage />,
      },
    ],
    { initialEntries: [`/recruiting/applications/${applicationId}${search}`] },
  );
  return { ...render(<RouterProvider router={router} />), router };
};

/** Render the page in the evaluator-only view (the My Interview Evaluations link). */
const renderEvaluatorPage = (applicationId = 101) =>
  renderPage(applicationId, "?mode=evaluate");

/** Wait until the applicant identity has rendered (page has loaded). */
const waitLoaded = () =>
  waitFor(() =>
    expect(screen.getByText("alice@example.com")).toBeInTheDocument(),
  );

describe("ApplicationDetailPage — interview times follow the viewer", () => {
  it("renders the meeting in the zone the payload says the viewer is in", async () => {
    // Same instant as every other fixture; a reader in Taipei sees 21:00Z as
    // 05:00 the NEXT day. Mutation check -- render a fixed zone and this fails.
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "behavioral",
        interview: INTERVIEW_FIXTURE,
        viewerTimezone: "Asia/Taipei",
      }),
    });
    renderPage();
    await waitLoaded();

    expect(await screen.findByText(/2026-08-06/)).toBeInTheDocument();
    expect(screen.getByText(/05:00 - 05:45/)).toBeInTheDocument();
    expect(screen.getByText(/Asia\/Taipei/)).toBeInTheDocument();
  });

  it("falls back to the browser zone when the viewer has set none", async () => {
    // A profile with no timezone must still read as local time, not as
    // somebody else's zone and not as UTC-by-accident.
    const resolved = Intl.DateTimeFormat().resolvedOptions();
    const spy = vi
      .spyOn(Intl, "DateTimeFormat")
      .mockImplementation((locale, options) =>
        options
          ? new Intl.DateTimeFormat.prototype.constructor(locale, options)
          : {
              resolvedOptions: () => ({ ...resolved, timeZone: "Asia/Taipei" }),
            },
      );
    try {
      authState.userId = OWNER_ID;
      api.getApplicationDetail.mockResolvedValue({
        data: makeDetail({
          isOwner: true,
          stage: "behavioral",
          interview: INTERVIEW_FIXTURE,
          viewerTimezone: null,
        }),
      });
      renderPage();
      await waitLoaded();

      expect(await screen.findByText(/Asia\/Taipei/)).toBeInTheDocument();
    } finally {
      spy.mockRestore();
    }
  });
});

describe("ApplicationDetailPage — loading & snapshot", () => {
  it("shows a loading state before the detail resolves", () => {
    api.getApplicationDetail.mockReturnValue(new Promise(() => {}));
    renderPage();
    expect(screen.getByText("Loading…")).toBeInTheDocument();
  });

  it("shows an error with Retry and recovers when the fetch fails", async () => {
    const user = userEvent.setup();
    api.getApplicationDetail
      .mockRejectedValueOnce(new Error("Network error"))
      .mockResolvedValue({ data: makeDetail({ isOwner: false }) });
    authState.userId = ASSIGNEE_ID;
    renderPage();

    await waitFor(() =>
      expect(
        screen.getByText("Couldn't load this application."),
      ).toBeInTheDocument(),
    );
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitLoaded();
  });

  it("renders the snapshot sections from detail.application.current.submission", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false }),
    });
    renderPage();

    await waitLoaded();
    expect(
      screen.getByRole("heading", { name: "Alice Smith" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/https:\/\/linkedin\.com\/in\/alice/),
    ).toBeInTheDocument();
    expect(screen.getByText(/America\/New_York/)).toBeInTheDocument();
    expect(screen.getByText(/State University/)).toBeInTheDocument();
    expect(screen.getByText(/Acme Corp/)).toBeInTheDocument();
    // A question still on the live form uses its label.
    expect(
      screen.getByText(/Are you authorized to work\?/),
    ).toBeInTheDocument();
    // An answer whose question was removed is kept, not dropped.
    expect(screen.getByText("Other recorded answers")).toBeInTheDocument();
    expect(screen.getByText("q2")).toBeInTheDocument();
    // A long answer keeps its line breaks.
    expect(screen.getByText(/First line\./).textContent).toBe(
      "First line.\nSecond line.",
    );
  });

  it("shows the current stage next to the applicant's name", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, stage: "recruiter_screening" }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByText("Recruiter screening")).toBeInTheDocument();
  });

  it("renders the resume iframe only when resumeAvailable is true", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, resumeAvailable: true }),
    });
    const { unmount } = renderPage();
    await waitLoaded();
    expect(screen.getByTitle("Résumé")).toHaveAttribute(
      "src",
      "/api/recruiting/applications/101/resume",
    );
    unmount();

    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, resumeAvailable: false }),
    });
    renderPage();
    await waitLoaded();
    expect(screen.queryByTitle("Résumé")).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — role-adaptive right column", () => {
  it("owner-only viewer sees the decision footer + evaluation summary, no rubric form", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 1,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: ASSIGNEE_ID,
          responses: {
            bg_match: { value: true },
            bg_strength: { value: 4, notes: "solid background" },
          },
          isConfirmed: true,
        },
      ],
    });
    renderPage();
    await waitLoaded();

    // Decision footer (owner)
    expect(
      screen.getByRole("button", { name: "Request block" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Reassign" }),
    ).toBeInTheDocument();

    // Evaluation summary built from the full list, in the (default-active)
    // Evaluations tab
    expect(
      screen.getByRole("tab", { name: "Evaluations" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Timeline" })).toBeInTheDocument();
    expect(screen.getByText(/solid background/)).toBeInTheDocument();
    expect(screen.getByText(/Evaluated by: Eve Evaluator/)).toBeInTheDocument();

    // No rubric form for a viewer who is not the current-stage assignee
    expect(
      screen.queryByRole("button", { name: "Confirm & Submit" }),
    ).not.toBeInTheDocument();
  });

  it("owner at the Offer stage sees no Reassign button (Offer is not assignable)", async () => {
    authState.userId = OWNER_ID;
    // Offer carries no assignment, so the backend returns a null assigneeId.
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "offer", assigneeId: null }),
    });
    renderPage();
    await waitLoaded();

    // The decision footer still renders, but Offer has no rubric/assignee, so
    // the Reassign control is hidden (the backend rejects a reassign there).
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Reassign" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/^Assigned to:/)).not.toBeInTheDocument();
  });

  it("owner-only viewer sees no How-it-works button", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    expect(
      screen.queryByRole("button", { name: "How it works" }),
    ).not.toBeInTheDocument();
  });

  // Wording lives in the glossary and is asserted there; what this pins is
  // that the Status label is a hint trigger at all.
  it("states how far the block reaches before the request is sent", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    // An empty pre-flight is what proves the blast-radius wording is
    // unconditional rather than riding on the counts it comes back with.
    adminApi.getBlockPreflight.mockResolvedValue({
      data: { applicationCount: 0, interviewTimes: [] },
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Request block" }));

    expect(
      await screen.findByText(/including any already hired/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/reinstates none of the above/),
    ).toBeInTheDocument();
  });

  it("assignee-only viewer in evaluator mode sees no How-it-works button", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 2,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: ASSIGNEE_ID,
          responses: {},
          isConfirmed: false,
        },
      ],
    });
    renderEvaluatorPage();
    await waitLoaded();

    expect(
      screen.queryByRole("button", { name: "How it works" }),
    ).not.toBeInTheDocument();
  });

  it("a viewer who is neither owner/read.all nor the current-stage assignee sees no How-it-works button", async () => {
    authState.userId = 999;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: false,
        canView: false,
        assigneeId: ASSIGNEE_ID,
      }),
    });
    renderPage();
    await waitLoaded();

    expect(
      screen.queryByRole("button", { name: "How it works" }),
    ).not.toBeInTheDocument();
  });

  it("sorts evaluations newest-first by id", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 1,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: 10,
          responses: { bg_strength: { value: 2, notes: "older note" } },
          isConfirmed: true,
        },
        {
          id: 2,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: 11,
          responses: { bg_strength: { value: 5, notes: "newer note" } },
          isConfirmed: true,
        },
      ],
    });
    renderPage();
    await waitLoaded();

    const notes = screen.getAllByText(/note$/);
    expect(notes[0]).toHaveTextContent("newer note");
    expect(notes[1]).toHaveTextContent("older note");
  });

  it('falls back to "User {id}" when the evaluator isn\'t in the interview pool', async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 1,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: 77,
          responses: { bg_strength: { value: 3, notes: "a note" } },
          isConfirmed: true,
        },
      ],
    });
    renderPage();
    await waitLoaded();

    // Bare, unlike an owner/assignee site's unresolved label: a historical
    // evaluator can't be removed, so no action suffix belongs here. Exact
    // match (not a substring regex) so an appended suffix would fail this.
    expect(screen.getByText("Evaluated by: User 77")).toBeInTheDocument();
  });

  it("owner's evaluation summary leaves out drafts", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: OWNER_ID }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 1,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: 77,
          responses: { bg_strength: { value: 3, notes: "confirmed note" } },
          isConfirmed: true,
        },
        {
          id: 2,
          applicationId: 101,
          stage: "tech",
          round: 1,
          evaluatorId: OWNER_ID,
          responses: { bg_strength: { value: 2, notes: "unfinished note" } },
          isConfirmed: false,
        },
      ],
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByText(/confirmed note/)).toBeInTheDocument();
    expect(screen.queryByText(/unfinished note/)).not.toBeInTheDocument();
    expect(screen.getAllByText(/^Evaluated by:/)).toHaveLength(1);
  });

  it("evaluation summary keeps a code snippet's indentation and a note's line breaks", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    const code = "def two_sum(nums, target):\n    seen = {}\n    return seen";
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 1,
          applicationId: 101,
          stage: "tech",
          round: 1,
          evaluatorId: 77,
          responses: {
            problem_statement: { notes: "Two sum\nReturn the indices" },
            code_snippet: { notes: code },
          },
          isConfirmed: true,
        },
      ],
    });
    renderPage();
    await waitLoaded();

    const codeBlock = screen.getByText(
      (_, el) => el?.tagName === "CODE" && el.textContent === code,
    );
    expect(codeBlock.closest("pre")).toHaveClass("font-mono");
    const note = screen.getByText(
      (_, el) =>
        el?.tagName === "P" && el.textContent === "Two sum\nReturn the indices",
    );
    expect(note).toHaveClass("whitespace-pre-wrap");
  });

  it("owner sees the empty state when the only evaluation is a draft", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: OWNER_ID }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 2,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: OWNER_ID,
          responses: { bg_strength: { value: 2, notes: "unfinished note" } },
          isConfirmed: false,
        },
      ],
    });
    renderPage();
    await waitLoaded();

    expect(
      screen.getByText("No evaluations submitted yet."),
    ).toBeInTheDocument();
  });

  it("assignee-only viewer sees the rubric form pre-filled from their draft, no decision footer", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 2,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: ASSIGNEE_ID,
          responses: { bg_strength: { value: 3, notes: "draft note" } },
          isConfirmed: false,
        },
      ],
    });
    renderEvaluatorPage();
    await waitLoaded();

    // Rubric form present and editable
    expect(
      screen.getByRole("button", { name: "Confirm & Submit" }),
    ).toBeInTheDocument();
    // Pre-filled from the caller's own draft
    expect(screen.getByDisplayValue("draft note")).toBeInTheDocument();

    // No owner decision footer
    expect(
      screen.queryByRole("button", { name: "Request block" }),
    ).not.toBeInTheDocument();
    // Owner-only follow-up fetches are skipped for a non-owner...
    expect(api.getJob).not.toHaveBeenCalled();
    // ...but the evaluator DOES fetch the candidate aggregate + (best-effort)
    // interview pool for the history panels.
    expect(api.getOtherApplications).toHaveBeenCalledWith("101");
    expect(api.listInterviewPool).toHaveBeenCalled();
  });

  it("an owner who is also the current-stage assignee sees only the decision footer on the plain detail link", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    expect(
      screen.getByRole("button", { name: "Request block" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Confirm & Submit" }),
    ).not.toBeInTheDocument();
  });

  it("the same owner+assignee sees only the rubric form via the evaluator link", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderEvaluatorPage();
    await waitLoaded();

    expect(
      screen.queryByRole("button", { name: "Request block" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Confirm & Submit" }),
    ).toBeInTheDocument();
  });

  it("a viewer in evaluator mode who isn't the current-stage assignee sees an explanatory message, not owner actions", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderEvaluatorPage();
    await waitLoaded();

    expect(
      screen.getByText(
        "You are not currently assigned to evaluate this application.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Request block" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Confirm & Submit" }),
    ).not.toBeInTheDocument();
  });

  it("an already-confirmed assignee sees their rubric read-only", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 3,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: ASSIGNEE_ID,
          responses: { bg_match: { value: true } },
          isConfirmed: true,
        },
      ],
    });
    renderEvaluatorPage();
    await waitLoaded();

    // Read-only: no draft/submit actions, and inputs disabled
    expect(
      screen.queryByRole("button", { name: "Confirm & Submit" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Save draft" }),
    ).not.toBeInTheDocument();
    screen
      .getAllByRole("button", { name: "Pass" })
      .forEach((button) => expect(button).toBeDisabled());
  });

  it("a round-1-confirmed evaluator on round 2 gets a fresh editable rubric, not the locked round-1 one", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: false,
        assigneeId: ASSIGNEE_ID,
        stage: "recruiter_screening",
        currentRound: 2,
      }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [
        {
          id: 4,
          applicationId: 101,
          stage: "recruiter_screening",
          round: 1,
          evaluatorId: ASSIGNEE_ID,
          responses: { bg_match: { value: true } },
          isConfirmed: true,
        },
      ],
    });
    renderEvaluatorPage();
    await waitLoaded();

    // Round 2 has no evaluation yet: the rubric must be fresh and editable,
    // not the round-1 confirmed row (which would render read-only).
    expect(
      screen.getByRole("button", { name: "Confirm & Submit" }),
    ).toBeInTheDocument();
    screen
      .getAllByRole("button", { name: "Pass" })
      .forEach((button) => expect(button).not.toBeDisabled());
  });

  it("submits a draft evaluation via submitEvaluation when the assignee saves", async () => {
    const user = userEvent.setup();
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    api.submitEvaluation.mockResolvedValue({ data: {} });
    renderEvaluatorPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() =>
      expect(api.submitEvaluation).toHaveBeenCalledWith("101", {
        responses: {},
        confirm: false,
      }),
    );
  });

  const renderMeetingRubric = async (stage, interview) => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, stage, interview }),
    });
    renderEvaluatorPage();
    await waitLoaded();
  };
  /** Hover the disabled submit button's wrapper and read its tooltip. */
  const submitHint = async () => {
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    await userEvent.hover(
      screen.getByRole("button", { name: "Confirm & Submit" }).parentElement,
    );
    return screen.findByRole("tooltip");
  };
  const interviewAt = (startAt, endAt) => ({
    ...INTERVIEW_FIXTURE,
    startAt,
    endAt,
  });

  it.each(["behavioral", "tech"])(
    "closes submitting but not drafts on %s while no interview is booked",
    async (stage) => {
      await renderMeetingRubric(stage, null);

      expect(
        screen.getByRole("button", { name: "Confirm & Submit" }),
      ).toBeDisabled();
      expect(screen.getByRole("button", { name: "Save draft" })).toBeEnabled();
      expect(await submitHint()).toHaveTextContent(
        "The interview isn't booked yet. You can save a draft for now.",
      );
    },
  );

  it("closes submitting until the booked interview starts", async () => {
    await renderMeetingRubric(
      "tech",
      interviewAt("2099-08-05T21:00:00Z", "2099-08-05T21:45:00Z"),
    );

    expect(
      screen.getByRole("button", { name: "Confirm & Submit" }),
    ).toBeDisabled();
    expect(await submitHint()).toHaveTextContent(
      "You can submit once the interview starts. You can save a draft for now.",
    );
  });

  it("opens submitting while the interview is still running", async () => {
    await renderMeetingRubric(
      "tech",
      interviewAt("2000-08-05T21:00:00Z", "2099-08-05T21:45:00Z"),
    );

    expect(
      screen.getByRole("button", { name: "Confirm & Submit" }),
    ).toBeEnabled();
  });

  it("opens submitting when the interview starts, keeping what was typed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.setSystemTime(new Date("2030-01-01T12:00:00Z"));
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      await renderMeetingRubric(
        "tech",
        interviewAt("2030-01-01T12:05:00Z", "2030-01-01T12:50:00Z"),
      );
      await user.type(screen.getAllByPlaceholderText("Notes")[0], "two sum");
      expect(
        screen.getByRole("button", { name: "Confirm & Submit" }),
      ).toBeDisabled();

      act(() => vi.advanceTimersByTime(5 * 60 * 1000));

      expect(
        screen.getByRole("button", { name: "Confirm & Submit" }),
      ).toBeEnabled();
      expect(screen.getByDisplayValue("two sum")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("asks for no interview on recruiter screening", async () => {
    await renderMeetingRubric("recruiter_screening", null);

    expect(
      screen.getByRole("button", { name: "Confirm & Submit" }),
    ).toBeEnabled();
  });

  it("disables Save draft and Confirm & Submit while a submission is in flight, to prevent a double-submit", async () => {
    const user = userEvent.setup();
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    let resolveSubmit;
    api.submitEvaluation.mockReturnValue(
      new Promise((resolve) => {
        resolveSubmit = resolve;
      }),
    );
    renderEvaluatorPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Save draft" }));

    expect(screen.getByRole("button", { name: "Save draft" })).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Confirm & Submit" }),
    ).toBeDisabled();

    resolveSubmit({ data: {} });
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Save draft" }),
      ).not.toBeDisabled(),
    );
  });
});

describe("ApplicationDetailPage — advance-time assignee dialog", () => {
  // Exercised via "board_review": an interview target that isn't a
  // PREFILL_TARGET_STAGES member, so it always starts on "Decide later".
  // Behavioral/tech targets are covered with the interview meeting card.
  const jobWithBoardReview = {
    ...JOB,
    pipelineConfig: {
      ...JOB.pipelineConfig,
      stages: [
        ...JOB.pipelineConfig.stages,
        { stage: "board_review", rounds: 1 },
      ],
    },
  };

  beforeEach(() => {
    api.getJob.mockResolvedValue({ data: jobWithBoardReview });
    // Exercise the assignee dialog itself; seed a confirmed evaluation for
    // the stage advanced from so the no-evaluation reminder (covered by its
    // own describe) stays out of the way.
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("tech")],
    });
  });

  it("clicking Advance to Board review opens a dialog defaulting to Decide later", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "tech",
      }),
    });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Board review" }),
    );

    expect(screen.getByRole("radio", { name: /decide later/i })).toBeChecked();
    expect(
      screen.getByRole("button", { name: "Confirm advance" }),
    ).not.toBeDisabled();
  });

  it("advances with no assignee when the picker is left blank, instead of blocking the confirm", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "tech",
      }),
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Board review" }),
    );
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));
    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "board_review",
        assigneeId: undefined,
      }),
    );
  });

  it("advances with a manually picked assignee", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "tech",
      }),
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Board review" }),
    );
    await user.click(screen.getByRole("radio", { name: /ivan interviewer/i }));
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));
    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "board_review",
        assigneeId: 11,
      }),
    );
  });

  it("Cancel closes the dialog without calling the API", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "tech",
      }),
    });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Board review" }),
    );
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(
      screen.queryByRole("button", { name: "Confirm advance" }),
    ).not.toBeInTheDocument();
    expect(api.changeApplicationStage).not.toHaveBeenCalled();
  });
});

describe("ApplicationDetailPage — reassign dialog", () => {
  it("opens on a radio list with no pick and Confirm reassign disabled, and no 'decide later' option", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Reassign" }));

    expect(
      screen.getByRole("radio", { name: /eve evaluator/i }),
    ).not.toBeChecked();
    expect(
      screen.getByRole("radio", { name: /ivan interviewer/i }),
    ).not.toBeChecked();
    expect(
      screen.queryByRole("radio", { name: /decide later/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Confirm reassign" }),
    ).toBeDisabled();
  });

  it("picking someone enables Confirm reassign and calls reassignApplication", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.reassignApplication.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Reassign" }));
    await user.click(screen.getByRole("radio", { name: /ivan interviewer/i }));
    expect(
      screen.getByRole("button", { name: "Confirm reassign" }),
    ).not.toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Confirm reassign" }));
    await waitFor(() =>
      expect(api.reassignApplication).toHaveBeenCalledWith("101", 11),
    );
  });

  it("Cancel closes the dialog without calling the API", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Reassign" }));
    await user.click(screen.getByRole("radio", { name: /ivan interviewer/i }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(
      screen.queryByRole("button", { name: "Confirm reassign" }),
    ).not.toBeInTheDocument();
    expect(api.reassignApplication).not.toHaveBeenCalled();
  });
});

describe("ApplicationDetailPage — operate row", () => {
  it("labels the decision row Operate, with Request block/Reject/Advance on it", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByText("Operate:")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Request block" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Advance to Behavioral" }),
    ).toBeInTheDocument();
  });

  it("disables Request block for an owner without the recruiting advance grant", async () => {
    // Disabled and explained, not hidden: an owner who cannot raise one still
    // needs to see that raising one is a thing this page does.
    authState.userId = OWNER_ID;
    authState.permissions = [];
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    const requestButton = screen.getByRole("button", { name: "Request block" });
    expect(requestButton).toBeDisabled();
    expect(requestButton).toHaveAttribute(
      "title",
      "Requires the recruiting advance permission",
    );
  });

  it("keeps Request block enabled for an owner holding the recruiting advance grant", async () => {
    authState.userId = OWNER_ID;
    authState.permissions = ["recruiting.application.advance"];
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    const requestButton = screen.getByRole("button", { name: "Request block" });
    expect(requestButton).toBeEnabled();
    expect(requestButton).not.toHaveAttribute("title");
  });

  it("shows a single Advance button that advances the round while one remains, not both round and stage buttons", async () => {
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({
      data: {
        ...JOB,
        pipelineConfig: {
          ...JOB.pipelineConfig,
          stages: JOB.pipelineConfig.stages.map((s) =>
            s.stage === "recruiter_screening" ? { ...s, rounds: 2 } : s,
          ),
        },
      },
    });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "recruiter_screening",
        currentRound: 1,
      }),
    });
    renderPage();
    await waitLoaded();

    expect(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Advance to Behavioral" }),
    ).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — owner without the advance grant", () => {
  // Every write on this page sits behind the advance grant at the route, so
  // an owner who lost it keeps seeing the controls but cannot press them.
  const HINT = "Requires the recruiting advance permission";

  const expectClosed = (button) => {
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("title", HINT);
  };

  const THREAD = {
    threadId: 1,
    subject: "Interview Availability",
    messages: [
      {
        messageId: 11,
        direction: "outbound",
        fromAddress: "recruiting@circlecat.org",
        bodyHtml: "<p>Hello there</p>",
        bodyText: "Hello there",
        createdAt: "2026-07-23T00:00:00Z",
      },
    ],
  };

  beforeEach(() => {
    authState.userId = OWNER_ID;
    authState.permissions = [];
  });

  it("disables sub-status, Reassign, Reject and Advance with the hint", async () => {
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    expectClosed(screen.getByRole("button", { name: "Pending" }));
    expectClosed(screen.getByRole("button", { name: "Evaluated" }));
    expectClosed(screen.getByRole("button", { name: "Reassign" }));
    expectClosed(screen.getByRole("button", { name: "Reject" }));
    expectClosed(screen.getByRole("button", { name: "Advance to Behavioral" }));
  });

  it("disables the round advance with the hint", async () => {
    api.getJob.mockResolvedValue({
      data: {
        ...JOB,
        pipelineConfig: {
          ...JOB.pipelineConfig,
          stages: JOB.pipelineConfig.stages.map((s) =>
            s.stage === "recruiter_screening" ? { ...s, rounds: 2 } : s,
          ),
        },
      },
    });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "recruiter_screening",
        currentRound: 1,
      }),
    });
    renderPage();
    await waitLoaded();

    expectClosed(screen.getByRole("button", { name: "Advance to Session 2" }));
  });

  it("disables Edit and Cancel on a booked interview", async () => {
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "behavioral",
        interview: INTERVIEW_FIXTURE,
      }),
    });
    renderPage();
    await waitLoaded();

    expectClosed(screen.getByRole("button", { name: "Edit" }));
    expectClosed(screen.getByRole("button", { name: "Cancel" }));
  });

  it("disables Schedule meeting when nothing is booked", async () => {
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "behavioral" }),
    });
    renderPage();
    await waitLoaded();

    expectClosed(screen.getByRole("button", { name: "Schedule meeting" }));
  });

  it("disables Send email and Reply and never asks for templates", async () => {
    const user = userEvent.setup();
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getApplicationEmails.mockResolvedValue({
      data: { defaultTo: "cand@x.com", threads: [THREAD] },
    });
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));

    const send = await screen.findByRole("button", { name: "Send email" });
    expectClosed(send);
    expectClosed(
      screen.getByRole("button", { name: "Reply to Interview Availability" }),
    );
    fireEvent.click(send);
    expect(api.getApplicationEmailTemplates).not.toHaveBeenCalled();
  });

  it("keeps Send email and Reply disabled with the hint when the conversation cannot send", async () => {
    const user = userEvent.setup();
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getApplicationEmails.mockResolvedValue({
      data: { defaultTo: "cand@x.com", threads: [THREAD], canSend: false },
    });
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));

    expectClosed(await screen.findByRole("button", { name: "Send email" }));
    expectClosed(screen.getByRole("button", { name: /^Reply/ }));
  });

  it("leaves every control live and untitled for an owner holding the grant", async () => {
    const user = userEvent.setup();
    authState.permissions = ["recruiting.application.advance"];
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationEmails.mockResolvedValue({
      data: { defaultTo: "cand@x.com", threads: [THREAD] },
    });
    renderPage();
    await waitLoaded();

    for (const name of [
      "Pending",
      "Reassign",
      "Reject",
      "Advance to Behavioral",
    ]) {
      const button = screen.getByRole("button", { name });
      expect(button).toBeEnabled();
      expect(button).not.toHaveAttribute("title");
    }
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    for (const name of ["Send email", "Reply to Interview Availability"]) {
      const button = await screen.findByRole("button", { name });
      expect(button).toBeEnabled();
      expect(button).not.toHaveAttribute("title");
    }
  });

  it("gives a read.all non-owner without the grant no hint and no extra controls", async () => {
    authState.userId = 42;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: false,
        canView: true,
        assigneeId: ASSIGNEE_ID,
      }),
    });
    renderPage();
    await waitLoaded();

    const pending = screen.getByRole("button", { name: "Pending" });
    expect(pending).toBeDisabled();
    expect(pending).not.toHaveAttribute("title");
    expect(
      screen.queryByRole("button", { name: "Reassign" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Operate:")).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — reject dialog", () => {
  it("opens on a reason picker with Confirm reject disabled until a reason is chosen", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Reject" }));

    expect(
      screen.getByRole("combobox", { name: /rejection reason/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Confirm reject" }),
    ).toBeDisabled();
  });

  it("picking a reason and confirming calls changeApplicationStage with toStage rejected", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Reject" }));
    await user.click(
      screen.getByRole("combobox", { name: /rejection reason/i }),
    );
    await user.click(await screen.findByText("Insufficient experience"));
    await user.click(screen.getByRole("button", { name: "Confirm reject" }));

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "rejected",
        reason: "Insufficient experience",
        note: undefined,
      }),
    );
  });

  it("Cancel closes the dialog without calling the API", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Reject" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(
      screen.queryByRole("button", { name: "Confirm reject" }),
    ).not.toBeInTheDocument();
    expect(api.changeApplicationStage).not.toHaveBeenCalled();
  });

  describe("with no confirmed evaluation for the current session", () => {
    const renderOwnerWithAssignee = (assigneeId) => {
      authState.userId = OWNER_ID;
      api.getApplicationDetail.mockResolvedValue({
        data: makeDetail({ isOwner: true, assigneeId }),
      });
      return renderPage();
    };

    it("the interviewer-owner sees the callout and Write evaluation at the top", async () => {
      const user = userEvent.setup();
      renderOwnerWithAssignee(OWNER_ID);
      await waitLoaded();

      await user.click(screen.getByRole("button", { name: "Reject" }));

      expect(
        screen.getByText("This session has no confirmed evaluation yet."),
      ).toBeInTheDocument();
      expect(
        screen.getByText(
          "You're the interviewer — write your evaluation before deciding.",
        ),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Write evaluation" }),
      ).toBeInTheDocument();
    });

    it("Write evaluation rejects nothing and leaves the form empty for next time", async () => {
      const user = userEvent.setup();
      const { router } = renderOwnerWithAssignee(OWNER_ID);
      await waitLoaded();

      await user.click(screen.getByRole("button", { name: "Reject" }));
      await user.click(
        screen.getByRole("combobox", { name: /rejection reason/i }),
      );
      await user.click(await screen.findByText("Insufficient experience"));
      await user.type(
        screen.getByPlaceholderText("Note (optional)"),
        "weak answers",
      );
      await user.click(
        screen.getByRole("button", { name: "Write evaluation" }),
      );

      await waitFor(() =>
        expect(router.state.location.search).toBe("?mode=evaluate"),
      );
      expect(api.changeApplicationStage).not.toHaveBeenCalled();

      await act(() => router.navigate(-1));
      await waitLoaded();
      await user.click(screen.getByRole("button", { name: "Reject" }));

      expect(screen.getByText("Select a reason…")).toBeInTheDocument();
      expect(screen.getByPlaceholderText("Note (optional)")).toHaveValue("");
    });

    it("an owner who is not the interviewer sees only the reminder line", async () => {
      const user = userEvent.setup();
      renderOwnerWithAssignee(ASSIGNEE_ID);
      await waitLoaded();

      await user.click(screen.getByRole("button", { name: "Reject" }));

      expect(
        screen.getByText("This session has no confirmed evaluation yet."),
      ).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Write evaluation" }),
      ).not.toBeInTheDocument();
    });
  });

  it("a confirmed evaluation leaves the reject dialog unchanged", async () => {
    const user = userEvent.setup();
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("recruiter_screening")],
    });
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: OWNER_ID }),
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Reject" }));

    expect(
      screen.queryByText("This session has no confirmed evaluation yet."),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Write evaluation" }),
    ).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — advance round", () => {
  beforeEach(() => {
    // Round-advance mechanics under test, not the no-evaluation reminder:
    // seed a confirmed evaluation for the round being left.
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("tech", 1)],
    });
  });

  /** The base JOB fixture with one stage's `rounds` overridden. */
  const jobWithStageRounds = (stage, rounds) => ({
    ...JOB,
    pipelineConfig: {
      ...JOB.pipelineConfig,
      stages: JOB.pipelineConfig.stages.map((s) =>
        s.stage === stage ? { ...s, rounds } : s,
      ),
    },
  });
  const jobWithTechRounds = (rounds) => jobWithStageRounds("tech", rounds);

  it("shows the Advance Round button when the stage supports multiple rounds and the applicant hasn't reached the last one", async () => {
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({ data: jobWithTechRounds(3) });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "tech", currentRound: 1 }),
    });
    renderPage();
    await waitLoaded();

    expect(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    ).toBeInTheDocument();
  });

  it("hides the button for a single-round stage", async () => {
    authState.userId = OWNER_ID;
    // Default JOB fixture configures tech with rounds: 1.
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "tech", currentRound: 1 }),
    });
    renderPage();
    await waitLoaded();

    expect(
      screen.queryByRole("button", { name: /Advance to Session/ }),
    ).not.toBeInTheDocument();
  });

  it("hides the button once the applicant is already on the last configured round", async () => {
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({ data: jobWithTechRounds(2) });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "tech", currentRound: 2 }),
    });
    renderPage();
    await waitLoaded();

    expect(
      screen.queryByRole("button", { name: /Advance to Session/ }),
    ).not.toBeInTheDocument();
  });

  it("clicking Advance Round opens a dialog instead of advancing immediately, defaulting to Decide later", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({ data: jobWithTechRounds(3) });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "tech", currentRound: 1 }),
    });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );

    expect(screen.getByRole("radio", { name: /decide later/i })).toBeChecked();
    expect(
      screen.getByRole("button", { name: "Confirm advance session" }),
    ).not.toBeDisabled();
    expect(api.setApplicationRound).not.toHaveBeenCalled();
  });

  it("offers the same assignee picker for a round-advance on recruiter screening", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({
      data: jobWithStageRounds("recruiter_screening", 3),
    });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "recruiter_screening",
        currentRound: 1,
      }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("recruiter_screening", 1)],
    });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );

    expect(screen.getByRole("radio", { name: /decide later/i })).toBeChecked();
    expect(
      screen.getByRole("button", { name: "Confirm advance session" }),
    ).not.toBeDisabled();
    expect(api.setApplicationRound).not.toHaveBeenCalled();
  });

  it("confirming without picking an assignee advances the round unassigned", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({ data: jobWithTechRounds(3) });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "tech", currentRound: 1 }),
    });
    api.setApplicationRound.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );
    await user.click(
      screen.getByRole("button", { name: "Confirm advance session" }),
    );

    await waitFor(() =>
      expect(api.setApplicationRound).toHaveBeenCalledWith(
        "101",
        2,
        undefined,
        undefined,
      ),
    );
  });

  it("picking an assignee and confirming calls setApplicationRound with the assignee and updates the displayed round", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({
      data: jobWithStageRounds("recruiter_screening", 3),
    });
    api.getApplicationDetail.mockResolvedValueOnce({
      data: makeDetail({
        isOwner: true,
        stage: "recruiter_screening",
        currentRound: 1,
      }),
    });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "recruiter_screening",
        currentRound: 2,
      }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("recruiter_screening", 1)],
    });
    api.setApplicationRound.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );
    await user.click(screen.getByRole("radio", { name: /ivan interviewer/i }));
    const confirmButton = screen.getByRole("button", {
      name: "Confirm advance session",
    });
    expect(confirmButton).not.toBeDisabled();
    await user.click(confirmButton);

    await waitFor(() =>
      expect(api.setApplicationRound).toHaveBeenCalledWith(
        "101",
        2,
        11,
        undefined,
      ),
    );
    // Read back after the advance: the button now reflects round 2 -> 3.
    expect(
      await screen.findByRole("button", { name: "Advance to Session 3" }),
    ).toBeInTheDocument();
  });

  it("shows the new session's assignee and drops the old meeting after advancing", async () => {
    // The backend moves more than the round number: the assignee, the
    // sub-status and the meeting all change, so the page must read it again.
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({ data: jobWithTechRounds(3) });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("tech", 1)],
    });
    api.getApplicationDetail.mockResolvedValueOnce({
      data: makeDetail({
        isOwner: true,
        stage: "tech",
        currentRound: 1,
        interview: { ...INTERVIEW_FIXTURE, stage: "tech" },
      }),
    });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "tech",
        currentRound: 2,
        assigneeId: 11,
        interview: null,
      }),
    });
    api.setApplicationRound.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();
    expect(screen.getByText("Assigned to: Eve Evaluator")).toBeInTheDocument();
    expect(screen.getByText(/2026-08-05/)).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );
    await user.click(screen.getByRole("radio", { name: /ivan interviewer/i }));
    await user.click(
      screen.getByRole("button", { name: "Confirm advance session" }),
    );

    expect(
      await screen.findByText("Assigned to: Ivan Interviewer"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/2026-08-05/)).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Advance to Session 3" }),
    ).toBeInTheDocument();
  });

  it("Cancel in the round-advance picker reverts to the trigger button without calling the API", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({ data: jobWithTechRounds(3) });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "tech", currentRound: 1 }),
    });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(
      screen.queryByRole("button", { name: "Confirm advance session" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    ).toBeInTheDocument();
    expect(api.setApplicationRound).not.toHaveBeenCalled();
  });

  it("surfaces a toast error when advancing the round fails", async () => {
    // Uses recruiter_screening so the assignee picker is present to pick
    // from, mirroring the "picking an assignee" test above.
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({
      data: jobWithStageRounds("recruiter_screening", 3),
    });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "recruiter_screening",
        currentRound: 1,
      }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("recruiter_screening", 1)],
    });
    api.setApplicationRound.mockRejectedValue(new Error("Round update failed"));
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );
    await user.click(screen.getByRole("radio", { name: /ivan interviewer/i }));
    await user.click(
      screen.getByRole("button", { name: "Confirm advance session" }),
    );
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Round update failed"),
    );
  });
});

describe("ApplicationDetailPage — activity timeline", () => {
  it("shows the activity timeline under its own tab, inactive by default", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.stage_changed",
          details: { fromStage: "recruiter_screening", toStage: "tech" },
          actorId: OWNER_ID,
          actorName: "Owen Owner",
          createdAt: "2026-07-04T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    // Not shown until the Timeline tab is selected (Evaluations is default).
    expect(screen.queryByText(/Advanced from/)).not.toBeInTheDocument();
  });

  it("clicking the Timeline tab shows each entry described by actor and event", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.stage_changed",
          details: { fromStage: "recruiter_screening", toStage: "tech" },
          actorId: OWNER_ID,
          actorName: "Owen Owner",
          createdAt: "2026-07-04T12:00:00Z",
        },
        {
          id: 2,
          eventType: "recruiting.reassigned",
          details: {
            stage: "tech",
            fromAssigneeId: null,
            toAssigneeId: 11,
            toAssigneeName: "Ivan Interviewer",
          },
          actorId: OWNER_ID,
          actorName: "Owen Owner",
          createdAt: "2026-07-04T11:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      screen.getByText(
        /Advanced from Recruiter screening to Tech, by Owen Owner/,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Reassigned on Tech to Ivan Interviewer, by Owen Owner/),
    ).toBeInTheDocument();
  });

  it("shows each timeline entry's timestamp with the viewer's timezone name", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.stage_changed",
          details: { fromStage: "recruiter_screening", toStage: "tech" },
          actorId: OWNER_ID,
          actorName: "Owen Owner",
          createdAt: "2026-07-04T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    // Noon UTC is early morning in America/Los_Angeles (PDT, UTC-7 in July).
    expect(
      screen.getByText("2026-07-04 05:00 America/Los_Angeles"),
    ).toBeInTheDocument();
  });

  it("narrates email_sent and email_received timeline entries", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.email_sent",
          details: {
            subject: "Interview Availability",
            to: ["cand@x.com"],
            direction: "outbound",
          },
          actorId: OWNER_ID,
          actorName: "Owen Owner",
          createdAt: "2026-07-04T12:00:00Z",
        },
        {
          id: 2,
          eventType: "recruiting.email_received",
          details: {
            subject: "Re: Interview Availability",
            from: "cand@x.com",
            direction: "inbound",
          },
          actorId: 3,
          actorName: "Cara Candidate",
          createdAt: "2026-07-04T13:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      screen.getByText(
        /Sent email "Interview Availability" to cand@x\.com, by Owen Owner/,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /Received reply "Re: Interview Availability" from cand@x\.com, by Cara Candidate/,
      ),
    ).toBeInTheDocument();
  });

  it("narrates email_bounced as a delivery failure by the system", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.email_bounced",
          details: {
            subject: "Delivery Status Notification (Failure)",
            failedRecipients: ["bad@x.com", "gone@y.com"],
            direction: "inbound",
          },
          actorId: null,
          actorName: null,
          createdAt: "2026-10-03T12:00:00Z",
        },
        {
          id: 2,
          eventType: "recruiting.email_bounced",
          details: { failedRecipients: [], direction: "inbound" },
          actorId: null,
          actorName: null,
          createdAt: "2026-10-03T13:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      screen.getByText(
        /Email could not be delivered to bad@x\.com, gone@y\.com, by the system/,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/— Email could not be delivered, by the system/),
    ).toBeInTheDocument();
  });

  it("shows a rejection's reason and note in the timeline", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.stage_changed",
          details: {
            fromStage: "tech",
            toStage: "rejected",
            reason: "Did not meet the technical bar",
            note: "weak on systems design",
          },
          actorId: OWNER_ID,
          actorName: "Owen Owner",
          createdAt: "2026-07-04T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      screen.getByText(
        /Rejected from Tech: Did not meet the technical bar — weak on systems design/,
      ),
    ).toBeInTheDocument();
  });

  it("attributes an entry with no actor to the system", async () => {
    // The pipeline's own rules record events under no actor at all, so
    // actorName arrives null and there is nobody to name. Without a
    // fallback the line trailed off after "by".
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.auto_assigned",
          details: {
            stage: "recruiter_screening",
            round: 1,
            assigneeId: ASSIGNEE_ID,
            assigneeName: "Ann Assignee",
          },
          actorId: null,
          actorName: null,
          createdAt: "2026-08-18T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    // Scoped to the timeline panel: the page renders other <li> lists
    // (education, experience) that a bare listitem query also matches.
    const timeline = within(screen.getByRole("tabpanel"));
    expect(timeline.getByRole("listitem").textContent).toContain(
      ", by the system",
    );
  });

  it("shows an empty state when there's no activity yet", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({ data: [] });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(screen.getByText("No activity yet.")).toBeInTheDocument();
  });

  it("does not fetch or render the timeline for a non-owner viewer", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    renderEvaluatorPage();
    await waitLoaded();

    expect(api.getApplicationActivity).not.toHaveBeenCalled();
    expect(
      screen.queryByRole("tab", { name: "Timeline" }),
    ).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — activity timeline assignee names", () => {
  /** Render, open the Timeline tab, and return once it's visible. */
  const renderTimelineWith = async (entry) => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({ data: [entry] });
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Timeline" }));
  };

  it("shows the assignee name when advancing into a stage with one picked", async () => {
    await renderTimelineWith({
      id: 1,
      eventType: "recruiting.stage_changed",
      details: {
        fromStage: "recruiter_screening",
        toStage: "tech",
        assigneeId: 11,
        assigneeName: "Ivan Interviewer",
      },
      actorId: OWNER_ID,
      actorName: "Owen Owner",
      createdAt: "2026-07-04T12:00:00Z",
    });

    expect(
      screen.getByText(
        /Advanced from Recruiter screening to Tech, assigned to Ivan Interviewer, by Owen Owner/,
      ),
    ).toBeInTheDocument();
  });

  it("shows the assignee name when round-advancing with one picked", async () => {
    await renderTimelineWith({
      id: 1,
      eventType: "recruiting.round_advanced",
      details: {
        stage: "tech",
        fromRound: 1,
        toRound: 2,
        assigneeId: 11,
        assigneeName: "Ivan Interviewer",
      },
      actorId: OWNER_ID,
      actorName: "Owen Owner",
      createdAt: "2026-07-04T12:00:00Z",
    });

    expect(
      screen.getByText(
        /Advanced to session 2 of Tech, assigned to Ivan Interviewer, by Owen Owner/,
      ),
    ).toBeInTheDocument();
  });

  it("shows both names when reassigning from a previous assignee", async () => {
    await renderTimelineWith({
      id: 1,
      eventType: "recruiting.reassigned",
      details: {
        stage: "tech",
        fromAssigneeId: 7,
        fromAssigneeName: "Eve Evaluator",
        toAssigneeId: 11,
        toAssigneeName: "Ivan Interviewer",
      },
      actorId: OWNER_ID,
      actorName: "Owen Owner",
      createdAt: "2026-07-04T12:00:00Z",
    });

    expect(
      screen.getByText(
        /Reassigned on Tech from Eve Evaluator to Ivan Interviewer, by Owen Owner/,
      ),
    ).toBeInTheDocument();
  });

  it("shows that the onboarding reminder was sent", async () => {
    await renderTimelineWith({
      id: 1,
      eventType: "recruiting.new_member_expected",
      details: {},
      actorId: OWNER_ID,
      actorName: "Owen Owner",
      createdAt: "2026-07-04T12:00:00Z",
    });

    expect(
      screen.getByText(/Sent the onboarding reminder, by Owen Owner/),
    ).toBeInTheDocument();
  });

  it("shows the auto_assigned event with the assignee name and the candidate as actor", async () => {
    await renderTimelineWith({
      id: 1,
      eventType: "recruiting.auto_assigned",
      details: {
        stage: "recruiter_screening",
        assigneeId: 11,
        assigneeName: "Ivan Interviewer",
      },
      actorId: 5,
      actorName: "Alice Smith",
      createdAt: "2026-07-04T12:00:00Z",
    });

    expect(
      screen.getByText(
        /Automatically assigned to Ivan Interviewer on Recruiter screening, by Alice Smith/,
      ),
    ).toBeInTheDocument();
  });

  it("applies the shared by-actor suffix to an event type with no assignee concept", async () => {
    await renderTimelineWith({
      id: 1,
      eventType: "recruiting.sub_status_changed",
      details: {
        stage: "tech",
        fromSubStatus: "pending",
        toSubStatus: "in_progress",
      },
      actorId: OWNER_ID,
      actorName: "Owen Owner",
      createdAt: "2026-07-04T12:00:00Z",
    });

    expect(
      screen.getByText(
        /Status changed from Pending to In progress on Tech, by Owen Owner/,
      ),
    ).toBeInTheDocument();
  });

  it("omits the assignee clause when advancing with no assignee picked", async () => {
    await renderTimelineWith({
      id: 1,
      eventType: "recruiting.stage_changed",
      details: { fromStage: "recruiter_screening", toStage: "tech" },
      actorId: OWNER_ID,
      actorName: "Owen Owner",
      createdAt: "2026-07-04T12:00:00Z",
    });

    expect(
      screen.getByText(
        /Advanced from Recruiter screening to Tech, by Owen Owner/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/assigned to/)).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — comments", () => {
  it("owner view shows a Comments tab alongside Evaluations and Timeline", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationComments.mockResolvedValue({
      data: [
        {
          id: 1,
          authorId: OWNER_ID,
          authorName: "Owen Owner",
          body: "Strong candidate.",
          createdAt: "2026-07-07T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByRole("tab", { name: "Comments" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Comments" }));

    expect(
      screen.getByText(/Owen Owner: Strong candidate\./),
    ).toBeInTheDocument();
  });

  it("shows each comment's timestamp with the viewer's timezone name", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationComments.mockResolvedValue({
      data: [
        {
          id: 1,
          authorId: OWNER_ID,
          authorName: "Owen Owner",
          body: "Strong candidate.",
          createdAt: "2026-07-07T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Comments" }));

    // Noon UTC is early morning in America/Los_Angeles (PDT, UTC-7 in July).
    expect(
      screen.getByText("2026-07-07 05:00 America/Los_Angeles"),
    ).toBeInTheDocument();
  });

  it("shows an empty state when there are no comments yet", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Comments" }));

    expect(screen.getByText("No comments yet.")).toBeInTheDocument();
  });

  it("posting a comment prepends it to the list and clears the input", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.postComment.mockResolvedValue({
      data: {
        id: 2,
        authorId: OWNER_ID,
        authorName: "Owen Owner",
        body: "New note",
        createdAt: "2026-07-07T13:00:00Z",
        mentions: [],
      },
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Comments" }));
    await user.type(screen.getByPlaceholderText("Add a comment…"), "New note");
    await user.click(screen.getByRole("button", { name: "Post" }));

    await waitFor(() =>
      expect(screen.getByText(/Owen Owner: New note/)).toBeInTheDocument(),
    );
    expect(api.postComment).toHaveBeenCalledWith("101", { body: "New note" });
    expect(screen.getByPlaceholderText("Add a comment…")).toHaveValue("");
  });

  it("typing @ opens a picker of mentionable users and inserts a token on selection", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getMentionableUsers.mockResolvedValue({
      data: [{ userId: ASSIGNEE_ID, name: "Eve Evaluator" }],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Comments" }));
    await user.type(screen.getByPlaceholderText("Add a comment…"), "Hey @Ev");

    expect(await screen.findByText("Eve Evaluator")).toBeInTheDocument();
    await user.click(screen.getByText("Eve Evaluator"));

    expect(screen.getByPlaceholderText("Add a comment…")).toHaveValue(
      `Hey @[${ASSIGNEE_ID}] `,
    );
  });

  it("renders a resolved mention as highlighted text", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationComments.mockResolvedValue({
      data: [
        {
          id: 1,
          authorId: OWNER_ID,
          authorName: "Owen Owner",
          body: `cc @[${ASSIGNEE_ID}] please review`,
          createdAt: "2026-07-07T12:00:00Z",
          mentions: [{ userId: ASSIGNEE_ID, name: "Eve Evaluator" }],
        },
      ],
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Comments" }));

    expect(screen.getByText("@Eve Evaluator")).toBeInTheDocument();
  });

  it("disables the Post button while a comment is being posted", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    let resolvePost;
    api.postComment.mockReturnValue(
      new Promise((resolve) => {
        resolvePost = resolve;
      }),
    );
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Comments" }));
    await user.type(screen.getByPlaceholderText("Add a comment…"), "In flight");
    await user.click(screen.getByRole("button", { name: "Post" }));

    expect(screen.getByRole("button", { name: "Post" })).toBeDisabled();

    resolvePost({
      data: {
        id: 3,
        authorId: OWNER_ID,
        authorName: "Owen Owner",
        body: "In flight",
        createdAt: "2026-07-07T14:00:00Z",
      },
    });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Post" })).not.toBeDisabled(),
    );
  });

  it("assignee view shows Your evaluation and Comments tabs, and can post a comment", async () => {
    const user = userEvent.setup();
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    api.postComment.mockResolvedValue({
      data: {
        id: 4,
        authorId: ASSIGNEE_ID,
        authorName: "Eve Evaluator",
        body: "Scheduling now.",
        createdAt: "2026-07-07T15:00:00Z",
      },
    });
    renderEvaluatorPage();
    await waitLoaded();

    expect(
      screen.getByRole("tab", { name: "Your evaluation" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Comments" })).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Comments" }));
    await user.type(
      screen.getByPlaceholderText("Add a comment…"),
      "Scheduling now.",
    );
    await user.click(screen.getByRole("button", { name: "Post" }));

    await waitFor(() =>
      expect(
        screen.getByText(/Eve Evaluator: Scheduling now\./),
      ).toBeInTheDocument(),
    );
  });

  it("fetches comments (harmless) but shows no Comments tab in the not-currently-assigned explanatory branch", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    renderEvaluatorPage();
    await waitLoaded();

    expect(api.getApplicationComments).toHaveBeenCalled();
    expect(
      screen.queryByRole("tab", { name: "Comments" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(
        "You are not currently assigned to evaluate this application.",
      ),
    ).toBeInTheDocument();
  });

  it("keeps the draft text in the textarea when posting a comment fails", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.postComment.mockRejectedValue(new Error("boom"));
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Comments" }));
    await user.type(
      screen.getByPlaceholderText("Add a comment…"),
      "Don't lose me",
    );
    await user.click(screen.getByRole("button", { name: "Post" }));

    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(screen.getByPlaceholderText("Add a comment…")).toHaveValue(
      "Don't lose me",
    );
  });
});

describe("ApplicationDetailPage — Scheduled requires an assignee", () => {
  it("blocks marking a behavioral application as Scheduled when unassigned and shows a warning", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: null,
        stage: "behavioral",
      }),
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Scheduled" }));

    expect(
      screen.getByText(
        "Assign an interviewer first with Reassign, then book the meeting on the Interview Meeting card.",
      ),
    ).toBeInTheDocument();
    expect(api.setApplicationSubStatus).not.toHaveBeenCalled();
  });

  it("OK closes the warning dialog", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: null,
        stage: "behavioral",
      }),
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Scheduled" }));
    await user.click(screen.getByRole("button", { name: "OK" }));

    expect(
      screen.queryByText(
        "Assign an interviewer first with Reassign, then book the meeting on the Interview Meeting card.",
      ),
    ).not.toBeInTheDocument();
  });

  it("allows marking a tech application as Scheduled once an assignee is set", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "tech",
      }),
    });
    api.setApplicationSubStatus.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Scheduled" }));

    await waitFor(() =>
      expect(api.setApplicationSubStatus).toHaveBeenCalledWith(
        "101",
        "scheduled",
      ),
    );
    expect(
      screen.queryByText(
        "Assign an interviewer first with Reassign, then book the meeting on the Interview Meeting card.",
      ),
    ).not.toBeInTheDocument();
  });

  it("does not guard other sub-status values even when unassigned", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: null,
        stage: "behavioral",
      }),
    });
    api.setApplicationSubStatus.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Scheduling" }));

    await waitFor(() =>
      expect(api.setApplicationSubStatus).toHaveBeenCalledWith(
        "101",
        "scheduling",
      ),
    );
    expect(
      screen.queryByText(
        "Assign an interviewer first with Reassign, then book the meeting on the Interview Meeting card.",
      ),
    ).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — Offer is a fixed step before Hired", () => {
  beforeEach(() => {
    // Advancing out of tech (the last interview stage here) would otherwise
    // trip the no-evaluation reminder.
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("tech")],
    });
  });

  it("advances from the last configured stage to Offer, not Hired", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "tech",
      }),
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Offer" }));

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "offer",
        assigneeId: undefined,
      }),
    );
  });

  it("advances from Offer to Hired", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "offer",
      }),
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Hired" }));

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "hired",
        assigneeId: undefined,
      }),
    );
  });

  it("allows rejecting from Offer with the candidate-declined reason", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "offer",
      }),
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Reject" }));
    await user.click(
      screen.getByRole("combobox", { name: /rejection reason/i }),
    );
    await user.click(await screen.findByText("Candidate declined the offer"));
    await user.click(screen.getByRole("button", { name: "Confirm reject" }));

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "rejected",
        reason: "Candidate declined the offer",
        note: undefined,
      }),
    );
  });

  it("shows no Status selector for Offer", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "offer",
      }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.queryByText("Status:")).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — activity jobs have no Offer step", () => {
  const ACTIVITY_JOB = { ...JOB, kind: "activity" };

  beforeEach(() => {
    // Advancing tech -> Admitted would otherwise trip the no-evaluation
    // reminder (activity jobs get it too, by design).
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("tech")],
    });
  });

  it("advances from the last configured stage straight to Admitted (hired)", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({ data: ACTIVITY_JOB });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "tech",
      }),
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Admitted" }),
    );

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "hired",
        assigneeId: undefined,
      }),
    );
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Advanced to Admitted."),
    );
  });

  // Each row is labelled by its OWN job's kind: an activity row reads
  // Admitted, an employment row still reads Hired.
  const mixedOtherApplications = () => ({
    data: {
      otherJobs: [
        makeOtherApplication({
          id: 201,
          jobTitle: "Spring Volunteer Week",
          jobKind: "activity",
          stage: "hired",
        }),
        makeOtherApplication({
          id: 202,
          jobTitle: "Backend Engineer",
          jobKind: "employment",
          stage: "hired",
        }),
      ],
      previousSameJob: [
        makeOtherApplication({
          id: 301,
          jobTitle: ACTIVITY_JOB.title,
          jobKind: "activity",
          stage: "hired",
        }),
      ],
    },
  });

  it("labels hired rows of other and previous applications by their own job kind", async () => {
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({ data: ACTIVITY_JOB });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getOtherApplications.mockResolvedValue(mixedOtherApplications());
    renderPage();
    await waitLoaded();

    expect(
      await screen.findByText("Spring Volunteer Week — Admitted"),
    ).toBeInTheDocument();
    expect(screen.getByText("Backend Engineer — Hired")).toBeInTheDocument();
    expect(screen.getByText(/Applied .* — Admitted/)).toBeInTheDocument();
  });

  it("labels them the same way for an evaluator", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getJob.mockResolvedValue({ data: ACTIVITY_JOB });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    api.getOtherApplications.mockResolvedValue(mixedOtherApplications());
    renderEvaluatorPage();
    await waitLoaded();

    expect(
      await screen.findByText("Spring Volunteer Week — Admitted"),
    ).toBeInTheDocument();
    expect(screen.getByText("Backend Engineer — Hired")).toBeInTheDocument();
    expect(screen.getByText(/Applied .* — Admitted/)).toBeInTheDocument();
  });

  it("shows the stage badge as Admitted for a hired application", async () => {
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({ data: ACTIVITY_JOB });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "hired" }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByText("Admitted")).toBeInTheDocument();
    expect(screen.queryByText("Hired")).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — read.all non-owner view", () => {
  it("fetches job config, interview pool, and activity for a canView viewer even when not the real owner", async () => {
    authState.userId = 42;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, canView: true }),
    });
    renderPage();
    await waitLoaded();

    expect(api.getJob).toHaveBeenCalled();
    expect(api.listInterviewPool).toHaveBeenCalled();
    expect(api.getApplicationActivity).toHaveBeenCalled();
  });

  it("shows the info panel with every actionable control absent or disabled", async () => {
    authState.userId = 42;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: false,
        canView: true,
        assigneeId: ASSIGNEE_ID,
      }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByText("Status:")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pending" })).toBeDisabled();
    expect(screen.getByText(/Assigned to: Eve Evaluator/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Reassign" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Operate:")).not.toBeInTheDocument();
    expect(
      screen.getByRole("tab", { name: "Evaluations" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Timeline" })).toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — read.all non-owner comments", () => {
  // The backend lets a read.all holder list, post and @-mention on any
  // application's comments. Super admins hold read.all implicitly, so this is
  // also what an admin who neither owns the job nor holds the stage sees.
  beforeEach(() => {
    authState.userId = 42;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: false,
        canView: true,
        assigneeId: ASSIGNEE_ID,
      }),
    });
  });

  it("reads and shows the comments others posted", async () => {
    const user = userEvent.setup();
    api.getApplicationComments.mockResolvedValue({
      data: [
        {
          id: 1,
          authorId: OWNER_ID,
          authorName: "Owen Owner",
          body: "Strong candidate.",
          createdAt: "2026-07-07T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Comments" }));

    expect(
      await screen.findByText(/Owen Owner: Strong candidate\./),
    ).toBeInTheDocument();
    expect(api.getMentionableUsers).toHaveBeenCalledWith("101");
  });

  it("can post a comment", async () => {
    const user = userEvent.setup();
    api.postComment.mockResolvedValue({
      data: {
        id: 2,
        authorId: 42,
        authorName: "Rae Reader",
        body: "Looks fine",
        createdAt: "2026-07-07T13:00:00Z",
        mentions: [],
      },
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Comments" }));
    await user.type(
      screen.getByPlaceholderText("Add a comment…"),
      "Looks fine",
    );
    await user.click(screen.getByRole("button", { name: "Post" }));

    await waitFor(() =>
      expect(api.postComment).toHaveBeenCalledWith("101", {
        body: "Looks fine",
      }),
    );
  });
});

describe("ApplicationDetailPage — candidate aggregation", () => {
  it("does not render the other-applications section when there are none", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.queryByText("Other applications")).not.toBeInTheDocument();
  });

  it("lists the candidate's other applications inline, without needing a click first", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: {
        otherJobs: [
          makeOtherApplication({ jobTitle: "Backend Engineer", stage: "tech" }),
        ],
        previousSameJob: [],
      },
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByText("Other applications")).toBeInTheDocument();
    expect(screen.getByText(/Backend Engineer — Tech/)).toBeInTheDocument();
  });

  it("expands a row inline to show its snapshot and evaluations, without navigating", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: {
        otherJobs: [
          makeOtherApplication({
            id: 201,
            evaluations: [
              {
                id: 900,
                applicationId: 201,
                stage: "tech",
                round: 1,
                evaluatorId: ASSIGNEE_ID,
                responses: { overall: { value: 5, notes: "Strong" } },
                isConfirmed: true,
              },
            ],
          }),
        ],
        previousSameJob: [],
      },
    });
    const { router } = renderPage();
    await waitLoaded();

    await user.click(screen.getByText(/Backend Engineer — Tech/));

    expect(screen.getByText("Strong")).toBeInTheDocument();
    // Expanding is in-place, not a route change: createMemoryRouter's own
    // location (not window.location, which it never touches) must still be
    // the currently-viewed application's detail route.
    expect(router.state.location.pathname).toBe("/recruiting/applications/101");
  });

  it("labels an expanded other application's answers with its own job's form", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: { otherJobs: [makeOtherApplication({})], previousSameJob: [] },
    });
    renderPage();
    await waitLoaded();

    await userEvent.click(screen.getByRole("button", { name: /View/ }));

    expect(screen.getByText("Availability?")).toBeInTheDocument();
  });

  it("shows previous applications for the same posting", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: {
        otherJobs: [],
        previousSameJob: [makeOtherApplication({ id: 301, stage: "rejected" })],
      },
    });
    renderPage();
    await waitLoaded();

    expect(
      await screen.findByText("Previous applications for this posting"),
    ).toBeInTheDocument();
    expect(screen.getByText(/Applied .* — Rejected/)).toBeInTheDocument();
  });

  it("shows the previous application's date with the viewer's timezone name", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: {
        otherJobs: [],
        previousSameJob: [
          makeOtherApplication({
            id: 301,
            stage: "rejected",
            submittedAt: "2026-06-10T00:00:00Z",
          }),
        ],
      },
    });
    renderPage();
    await waitLoaded();

    // Midnight UTC is still the previous evening in America/Los_Angeles (PDT).
    expect(
      await screen.findByText(
        "Applied 2026-06-09 America/Los_Angeles — Rejected",
      ),
    ).toBeInTheDocument();
  });

  it("still shows other-job applications alongside same-posting history", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: {
        otherJobs: [
          makeOtherApplication({ jobTitle: "Backend Mentor", stage: "tech" }),
        ],
        previousSameJob: [makeOtherApplication({ id: 301, stage: "rejected" })],
      },
    });
    renderPage();
    await waitLoaded();

    expect(await screen.findByText(/Backend Mentor — /)).toBeInTheDocument();
    expect(
      screen.getByText("Previous applications for this posting"),
    ).toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — history row timeline and comments", () => {
  /** Render as owner with one cross-job entry, expand it, return its <li>. */
  const renderAndExpand = async (user, entry) => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: { otherJobs: [entry], previousSameJob: [] },
    });
    renderPage();
    await waitLoaded();
    const label = screen.getByText(/Backend Engineer — /);
    await user.click(label);
    return label.closest("li");
  };

  it("shows Evaluations, Timeline, Comments and Emails tabs in an expanded row", async () => {
    const user = userEvent.setup();
    const row = await renderAndExpand(user, makeOtherApplication());

    expect(
      within(row).getByRole("tab", { name: "Evaluations" }),
    ).toBeInTheDocument();
    expect(
      within(row).getByRole("tab", { name: "Timeline" }),
    ).toBeInTheDocument();
    expect(
      within(row).getByRole("tab", { name: "Comments" }),
    ).toBeInTheDocument();
    expect(
      within(row).getByRole("tab", { name: "Emails" }),
    ).toBeInTheDocument();
  });

  it("narrates the rejection reason in the row's Timeline tab", async () => {
    const user = userEvent.setup();
    const row = await renderAndExpand(
      user,
      makeOtherApplication({
        stage: "rejected",
        activity: [
          {
            id: 2,
            eventType: "recruiting.stage_changed",
            details: {
              fromStage: "tech",
              toStage: "rejected",
              reason: "Not a fit",
              note: "Weak coding round",
            },
            actorId: OWNER_ID,
            actorName: "Olga Owner",
            createdAt: "2026-07-05T12:00:00Z",
          },
        ],
      }),
    );

    await user.click(within(row).getByRole("tab", { name: "Timeline" }));

    expect(
      within(row).getByText(
        /Rejected from Tech: Not a fit — Weak coding round/,
      ),
    ).toBeInTheDocument();
  });

  it("labels timeline stages by the row's own job kind, not the viewed job's", async () => {
    // The viewed job (JOB fixture) is employment-kind; this cross-job entry
    // is an activity posting, so its hired stage must narrate as "Admitted".
    const user = userEvent.setup();
    const row = await renderAndExpand(
      user,
      makeOtherApplication({
        jobKind: "activity",
        stage: "hired",
        activity: [
          {
            id: 3,
            eventType: "recruiting.stage_changed",
            details: { fromStage: "tech", toStage: "hired" },
            actorId: OWNER_ID,
            actorName: "Olga Owner",
            createdAt: "2026-07-05T12:00:00Z",
          },
        ],
      }),
    );

    await user.click(within(row).getByRole("tab", { name: "Timeline" }));

    expect(
      within(row).getByText(/Advanced from Tech to Admitted/),
    ).toBeInTheDocument();
  });

  it("renders the row's comments read-only, with no input box", async () => {
    const user = userEvent.setup();
    const row = await renderAndExpand(
      user,
      makeOtherApplication({
        comments: [
          {
            id: 5,
            applicationId: 201,
            authorId: OWNER_ID,
            authorName: "Olga Owner",
            body: "Discussed with the panel.",
            createdAt: "2026-07-06T12:00:00Z",
            mentions: [],
          },
        ],
      }),
    );

    await user.click(within(row).getByRole("tab", { name: "Comments" }));

    expect(
      within(row).getByText(/Discussed with the panel\./),
    ).toBeInTheDocument();
    expect(
      within(row).queryByPlaceholderText("Add a comment…"),
    ).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — history row emails", () => {
  /** Render as owner with one cross-job entry, expand it, return its <li>. */
  const renderAndExpand = async (user, entry) => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: { otherJobs: [entry], previousSameJob: [] },
    });
    renderPage();
    await waitLoaded();
    const label = screen.getByText(/Backend Engineer — /);
    await user.click(label);
    api.getApplicationEmails.mockClear();
    return label.closest("li");
  };

  it("renders the conversation when the caller may read it", async () => {
    const user = userEvent.setup();
    const row = await renderAndExpand(
      user,
      makeOtherApplication({ emailsVisible: true }),
    );
    api.getApplicationEmails.mockResolvedValue({
      data: {
        threads: [
          {
            threadId: "t9",
            subject: "Interview invite",
            messages: [
              {
                messageId: "m9",
                from: "hr@circlecat.org",
                to: ["cand@example.com"],
                subject: "Interview invite",
                bodyText: "Are you free Thursday?",
                bodyHtml: null,
                sentAt: "2026-07-05T12:00:00Z",
              },
            ],
          },
        ],
        defaultTo: "cand@example.com",
      },
    });

    await user.click(within(row).getByRole("tab", { name: "Emails" }));

    expect(
      await within(row).findByText("Interview invite"),
    ).toBeInTheDocument();
    expect(
      within(row).getByText(/Are you free Thursday\?/),
    ).toBeInTheDocument();
    expect(api.getApplicationEmails).toHaveBeenCalledWith(201);
  });

  it("says the emails are withheld rather than absent, and does not request them", async () => {
    const user = userEvent.setup();
    const row = await renderAndExpand(
      user,
      makeOtherApplication({ emailsVisible: false }),
    );

    await user.click(within(row).getByRole("tab", { name: "Emails" }));

    expect(
      within(row).getByText(
        "You do not have permission to read emails for this application.",
      ),
    ).toBeInTheDocument();
    // "No emails yet." would be a lie here, and the request would 400.
    expect(within(row).queryByText("No emails yet.")).not.toBeInTheDocument();
    expect(api.getApplicationEmails).not.toHaveBeenCalled();
  });

  it("distinguishes an empty inbox from a withheld one", async () => {
    const user = userEvent.setup();
    const row = await renderAndExpand(
      user,
      makeOtherApplication({ emailsVisible: true }),
    );
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@example.com" },
    });

    await user.click(within(row).getByRole("tab", { name: "Emails" }));

    expect(await within(row).findByText("No emails yet.")).toBeInTheDocument();
  });

  it("is read-only: no Send, Reply or Refresh in a history row", async () => {
    const user = userEvent.setup();
    const row = await renderAndExpand(
      user,
      makeOtherApplication({ emailsVisible: true }),
    );
    api.getApplicationEmails.mockResolvedValue({
      data: {
        threads: [
          {
            threadId: "t9",
            subject: "Interview invite",
            messages: [
              {
                messageId: "m9",
                from: "hr@circlecat.org",
                to: ["cand@example.com"],
                subject: "Interview invite",
                bodyText: "Are you free Thursday?",
                bodyHtml: null,
                sentAt: "2026-07-05T12:00:00Z",
              },
            ],
          },
        ],
        defaultTo: "cand@example.com",
      },
    });

    await user.click(within(row).getByRole("tab", { name: "Emails" }));
    await within(row).findByText("Interview invite");

    expect(
      within(row).queryByRole("button", { name: "Send email" }),
    ).not.toBeInTheDocument();
    expect(
      within(row).queryByRole("button", { name: /^Reply/ }),
    ).not.toBeInTheDocument();
    expect(
      within(row).queryByRole("button", { name: "Refresh" }),
    ).not.toBeInTheDocument();
  });

  it("fetches a row's conversation once across tab switches", async () => {
    const user = userEvent.setup();
    const row = await renderAndExpand(
      user,
      makeOtherApplication({ emailsVisible: true }),
    );
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: null },
    });

    await user.click(within(row).getByRole("tab", { name: "Emails" }));
    await within(row).findByText("No emails yet.");
    await user.click(within(row).getByRole("tab", { name: "Timeline" }));
    await user.click(within(row).getByRole("tab", { name: "Emails" }));
    await within(row).findByText("No emails yet.");

    // Radix unmounts inactive tab content; without the cache this would be 2.
    expect(api.getApplicationEmails).toHaveBeenCalledTimes(1);
  });

  it("does not fetch a conversation just because the row was expanded", async () => {
    const user = userEvent.setup();
    await renderAndExpand(user, makeOtherApplication({ emailsVisible: true }));

    expect(api.getApplicationEmails).not.toHaveBeenCalled();
  });

  it("reports a failed load without claiming the inbox is empty", async () => {
    const user = userEvent.setup();
    const row = await renderAndExpand(
      user,
      makeOtherApplication({ emailsVisible: true }),
    );
    api.getApplicationEmails.mockRejectedValue(new Error("boom"));

    await user.click(within(row).getByRole("tab", { name: "Emails" }));

    expect(
      await within(row).findByText("Could not load emails."),
    ).toBeInTheDocument();
    expect(within(row).queryByText("No emails yet.")).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — screen-rule activity messages", () => {
  it("distinguishes a screen-rule auto-reject from a blocked-applicant auto-reject", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.auto_rejected",
          details: { reason: "screen_rule", ruleId: "r1" },
          actorId: OWNER_ID,
          actorName: "Casey Candidate",
          createdAt: "2026-07-08T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      screen.getByText(/Automatically rejected by screening rule/),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/Automatically rejected \(blocked applicant\)/),
    ).not.toBeInTheDocument();
  });

  it("names the landing stage on an unscreened submission entry", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.application_submitted",
          details: { stage: "recruiter_screening" },
          actorId: OWNER_ID,
          actorName: "Casey Candidate",
          createdAt: "2026-07-08T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      screen.getByText(/Submitted — landed on Recruiter screening/),
    ).toBeInTheDocument();
  });

  it("notes a screen-rule auto-hire on the submission entry", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.application_submitted",
          details: { stage: "hired", screenAutoHireRuleId: "r1" },
          actorId: OWNER_ID,
          actorName: "Casey Candidate",
          createdAt: "2026-07-08T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      screen.getByText(
        /Submitted — auto-approved by screening rule \(landed on Hired\)/,
      ),
    ).toBeInTheDocument();
  });

  it("shows which rule auto-hired on the submission entry", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.application_submitted",
          details: {
            stage: "hired",
            screenAutoHireRuleId: "r1",
            screenAutoHireRuleLabel: "email domain in google.com",
          },
          actorId: OWNER_ID,
          actorName: "Casey Candidate",
          createdAt: "2026-07-08T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      await screen.findByText(
        /Submitted — auto-approved by screening rule "email domain in google\.com" \(landed on Hired\)/,
      ),
    ).toBeInTheDocument();
  });

  it("shows which rule auto-rejected in the timeline", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.auto_rejected",
          details: {
            reason: "screen_rule",
            ruleId: "r1",
            ruleLabel: "email domain not in google.com",
          },
          actorId: OWNER_ID,
          actorName: "Casey Candidate",
          createdAt: "2026-07-08T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      await screen.findByText(
        /Automatically rejected by screening rule "email domain not in google\.com"/,
      ),
    ).toBeInTheDocument();
  });

  it("falls back to generic text when no rule label is present", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.auto_rejected",
          details: { reason: "screen_rule", ruleId: "r1" },
          actorId: OWNER_ID,
          actorName: "Casey Candidate",
          createdAt: "2026-07-08T12:00:00Z",
        },
      ],
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      await screen.findByText(/Automatically rejected by screening rule,/),
    ).toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — advance-without-evaluation soft reminder", () => {
  const renderOwner = (detailOverrides = {}) => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, ...detailOverrides }),
    });
    return renderPage();
  };

  it("clicking Advance with no confirmed evaluation opens the reminder instead of the assignee dialog", async () => {
    const user = userEvent.setup();
    renderOwner({ stage: "recruiter_screening" });
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Behavioral" }),
    );

    expect(
      screen.getByText("This session has no confirmed evaluation yet."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Confirm advance" }),
    ).not.toBeInTheDocument();
    expect(api.changeApplicationStage).not.toHaveBeenCalled();
  });

  it("Advance anyway on a behavioral target resumes into the assignee dialog", async () => {
    const user = userEvent.setup();
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderOwner({ stage: "recruiter_screening" });
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Behavioral" }),
    );
    await user.click(screen.getByRole("button", { name: "Advance anyway" }));
    expect(api.changeApplicationStage).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "behavioral",
        assigneeId: 11,
      }),
    );
  });

  it("Cancel closes the reminder without advancing", async () => {
    const user = userEvent.setup();
    renderOwner({ stage: "recruiter_screening" });
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Behavioral" }),
    );
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(
      screen.queryByText("This session has no confirmed evaluation yet."),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Confirm advance" }),
    ).not.toBeInTheDocument();
    expect(api.changeApplicationStage).not.toHaveBeenCalled();
  });

  it("a confirmed evaluation for the current session skips the reminder", async () => {
    const user = userEvent.setup();
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("recruiter_screening")],
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderOwner({ stage: "recruiter_screening" });
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Behavioral" }),
    );

    expect(
      screen.queryByText("This session has no confirmed evaluation yet."),
    ).not.toBeInTheDocument();
    // Straight into the assignee dialog, with nothing advanced yet.
    expect(api.changeApplicationStage).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));
    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "behavioral",
        assigneeId: 11,
      }),
    );
  });

  it("a draft-only evaluation still triggers the reminder", async () => {
    const user = userEvent.setup();
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [{ ...confirmedEval("recruiter_screening"), isConfirmed: false }],
    });
    renderOwner({ stage: "recruiter_screening" });
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Behavioral" }),
    );

    expect(
      screen.getByText("This session has no confirmed evaluation yet."),
    ).toBeInTheDocument();
  });

  it("Advance anyway on a direct advance (no assignee dialog) calls the API straight away", async () => {
    const user = userEvent.setup();
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderOwner({ stage: "tech" });
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Offer" }));
    await user.click(screen.getByRole("button", { name: "Advance anyway" }));

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "offer",
        assigneeId: undefined,
      }),
    );
  });

  it("Advance Round shows the reminder and continues into the round dialog on Advance anyway", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getJob.mockResolvedValue({
      data: {
        ...JOB,
        pipelineConfig: {
          ...JOB.pipelineConfig,
          stages: JOB.pipelineConfig.stages.map((s) =>
            s.stage === "tech" ? { ...s, rounds: 3 } : s,
          ),
        },
      },
    });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "tech", currentRound: 1 }),
    });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );
    expect(
      screen.getByText("This session has no confirmed evaluation yet."),
    ).toBeInTheDocument();
    expect(api.setApplicationRound).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Advance anyway" }));
    expect(
      screen.getByRole("button", { name: "Confirm advance session" }),
    ).toBeInTheDocument();
  });

  it("disables the Evaluated status button while the current session has no confirmed evaluation", async () => {
    renderOwner({ stage: "recruiter_screening" });
    await waitLoaded();

    expect(screen.getByRole("button", { name: "Evaluated" })).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "In progress" }),
    ).not.toBeDisabled();
  });

  it("enables the Evaluated status button once the current session has a confirmed evaluation", async () => {
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("recruiter_screening")],
    });
    renderOwner({ stage: "recruiter_screening" });
    await waitLoaded();

    expect(
      screen.getByRole("button", { name: "Evaluated" }),
    ).not.toBeDisabled();
  });

  it("marks advances recorded without an evaluation in the timeline", async () => {
    const user = userEvent.setup();
    api.getApplicationActivity.mockResolvedValue({
      data: [
        {
          id: 1,
          eventType: "recruiting.stage_changed",
          details: {
            fromStage: "recruiter_screening",
            toStage: "tech",
            advancedWithoutEvaluation: true,
          },
          actorId: OWNER_ID,
          actorName: "Owen Owner",
          createdAt: "2026-07-18T12:00:00Z",
        },
        {
          id: 2,
          eventType: "recruiting.round_advanced",
          details: {
            stage: "tech",
            fromRound: 1,
            toRound: 2,
            advancedWithoutEvaluation: true,
          },
          actorId: OWNER_ID,
          actorName: "Owen Owner",
          createdAt: "2026-07-18T11:00:00Z",
        },
      ],
    });
    renderOwner({ stage: "tech" });
    await waitLoaded();

    await user.click(screen.getByRole("tab", { name: "Timeline" }));

    expect(
      screen.getByText(
        /Advanced from Recruiter screening to Tech \(no evaluation recorded\), by Owen Owner/,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /Advanced to session 2 of Tech \(no evaluation recorded\), by Owen Owner/,
      ),
    ).toBeInTheDocument();
  });

  describe("when the owner is also this session's interviewer", () => {
    const renderOwnerAssignee = (detailOverrides = {}) => {
      authState.userId = OWNER_ID;
      api.getApplicationDetail.mockResolvedValue({
        data: makeDetail({
          isOwner: true,
          assigneeId: OWNER_ID,
          ...detailOverrides,
        }),
      });
      return renderPage();
    };

    it("shows Write evaluation in the reminder, focused", async () => {
      const user = userEvent.setup();
      renderOwnerAssignee({ stage: "recruiter_screening" });
      await waitLoaded();

      await user.click(
        screen.getByRole("button", { name: "Advance to Behavioral" }),
      );

      expect(
        screen.getByText(
          "You're the interviewer — write your evaluation before deciding.",
        ),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Write evaluation" }),
      ).toHaveFocus();
    });

    it("Write evaluation opens the evaluate view without advancing", async () => {
      const user = userEvent.setup();
      const { router } = renderOwnerAssignee({ stage: "recruiter_screening" });
      await waitLoaded();

      await user.click(
        screen.getByRole("button", { name: "Advance to Behavioral" }),
      );
      await user.click(
        screen.getByRole("button", { name: "Write evaluation" }),
      );

      await waitFor(() =>
        expect(router.state.location.search).toBe("?mode=evaluate"),
      );
      expect(
        await screen.findByRole("tab", { name: "Your evaluation" }),
      ).toBeInTheDocument();
      expect(
        screen.queryByText("No evaluation recorded"),
      ).not.toBeInTheDocument();
      expect(api.changeApplicationStage).not.toHaveBeenCalled();
    });

    it("Advance anyway still advances", async () => {
      const user = userEvent.setup();
      api.changeApplicationStage.mockResolvedValue({ data: {} });
      renderOwnerAssignee({ stage: "recruiter_screening" });
      await waitLoaded();

      await user.click(
        screen.getByRole("button", { name: "Advance to Behavioral" }),
      );
      await user.click(screen.getByRole("button", { name: "Advance anyway" }));
      await user.click(screen.getByRole("button", { name: "Confirm advance" }));

      await waitFor(() =>
        expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
          toStage: "behavioral",
          assigneeId: 11,
        }),
      );
    });

    it("the round-advance reminder also offers Write evaluation", async () => {
      const user = userEvent.setup();
      api.getJob.mockResolvedValue({
        data: {
          ...JOB,
          pipelineConfig: {
            ...JOB.pipelineConfig,
            stages: JOB.pipelineConfig.stages.map((s) =>
              s.stage === "tech" ? { ...s, rounds: 3 } : s,
            ),
          },
        },
      });
      renderOwnerAssignee({
        stage: "tech",
        currentRound: 1,
        interview: {
          ...INTERVIEW_FIXTURE,
          stage: "tech",
          startAt: "2000-08-05T21:00:00Z",
          endAt: "2000-08-05T21:45:00Z",
        },
      });
      await waitLoaded();

      await user.click(
        screen.getByRole("button", { name: "Advance to Session 2" }),
      );

      expect(
        screen.getByRole("button", { name: "Write evaluation" }),
      ).toBeInTheDocument();
    });

    it("offers no Write evaluation while the evaluation can't be submitted yet", async () => {
      const user = userEvent.setup();
      renderOwnerAssignee({ stage: "tech", interview: null });
      await waitLoaded();

      await user.click(screen.getByRole("button", { name: /^Advance to/ }));

      expect(
        screen.getByText("This session has no confirmed evaluation yet."),
      ).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Write evaluation" }),
      ).not.toBeInTheDocument();
    });
  });

  it("an owner who is not the interviewer gets no Write evaluation button", async () => {
    const user = userEvent.setup();
    renderOwner({ stage: "recruiter_screening" });
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Behavioral" }),
    );

    expect(
      screen.queryByRole("button", { name: "Write evaluation" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(
        "You're the interviewer — write your evaluation before deciding.",
      ),
    ).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — evaluator candidate history", () => {
  // A previous attempt at THIS posting, carrying a prior evaluation.
  const previousAttempt = makeOtherApplication({
    id: 301,
    jobTitle: "Mentor",
    stage: "tech",
    evaluations: [
      {
        id: 50,
        stage: "tech",
        round: 1,
        evaluatorId: 77, // deliberately not in INTERVIEW_POOL
        // "correctness" (not "bg_strength") is a valid tech-rubric field id,
        // matching this fixture's "tech" stage (rubricFor("tech") has no
        // bg_strength field, so that id would silently render nothing).
        responses: { correctness: { value: 2, notes: "prior-attempt note" } },
        isConfirmed: true,
      },
    ],
    activity: [], // backend empties these for a pure assignee
    comments: [],
  });

  it("shows the history panels to the current-stage assignee in evaluate mode", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: { otherJobs: [], previousSameJob: [previousAttempt] },
    });
    renderEvaluatorPage();
    await waitLoaded();

    expect(
      screen.getByText("Previous applications for this posting"),
    ).toBeInTheDocument();
    expect(api.getOtherApplications).toHaveBeenCalledWith("101");
    // Must NOT pull the current application's own audit timeline for an assignee.
    expect(api.getApplicationActivity).not.toHaveBeenCalled();
  });

  it("expands a history entry to show evaluations but no Timeline/Comments tabs", async () => {
    const user = userEvent.setup();
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: { otherJobs: [], previousSameJob: [previousAttempt] },
    });
    renderEvaluatorPage();
    await waitLoaded();

    const viewButton = screen.getByRole("button", { name: /View/ });
    await user.click(viewButton);
    // Scoped to the expanded row: the page's own rubric-form Tabs also has
    // a "Comments" tab trigger (unrelated to this history row), so an
    // unscoped query would find that one instead.
    const row = viewButton.closest("li");

    // Prior evaluation (with score/notes) is shown...
    expect(within(row).getByText(/prior-attempt note/)).toBeInTheDocument();
    // ...but the reduced view exposes no audit/comment tabs.
    expect(
      within(row).queryByRole("tab", { name: "Timeline" }),
    ).not.toBeInTheDocument();
    expect(
      within(row).queryByRole("tab", { name: "Comments" }),
    ).not.toBeInTheDocument();
  });

  it("does not show history to an evaluate-mode viewer who is not the current assignee", async () => {
    authState.userId = 999; // neither owner nor assignee
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: false,
        canView: false,
        assigneeId: ASSIGNEE_ID,
      }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: { otherJobs: [], previousSameJob: [previousAttempt] },
    });
    renderEvaluatorPage();
    await waitLoaded();

    expect(
      screen.getByText(
        "You are not currently assigned to evaluate this application.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Previous applications for this posting"),
    ).not.toBeInTheDocument();
    expect(api.getOtherApplications).not.toHaveBeenCalled();
  });

  it("degrades to 'User {id}' and still loads when the interview pool is unreadable", async () => {
    const user = userEvent.setup();
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    api.getOtherApplications.mockResolvedValue({
      data: { otherJobs: [], previousSameJob: [previousAttempt] },
    });
    api.listInterviewPool.mockRejectedValue(new Error("Forbidden"));
    renderEvaluatorPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: /View/ }));
    expect(screen.getByText(/Evaluated by: User 77/)).toBeInTheDocument();
  });

  it("renders no history panel when the candidate has none", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    // beforeEach already stubs getOtherApplications -> empty.
    renderEvaluatorPage();
    await waitLoaded();

    expect(
      screen.queryByText("Previous applications for this posting"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Other applications")).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — Emails tab", () => {
  const ownerViewing = () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
  };

  it("owner sees the Emails tab and stored threads render", async () => {
    ownerViewing();
    api.getApplicationEmails.mockResolvedValue({
      data: {
        defaultTo: "cand@x.com",
        threads: [
          {
            threadId: 1,
            subject: "Interview Availability",
            messages: [
              {
                messageId: 11,
                direction: "outbound",
                fromAddress: "recruiting@circlecat.org",
                bodyHtml: "<p>Hello there</p>",
                bodyText: "Hello there",
                createdAt: "2026-07-23T00:00:00Z",
              },
            ],
          },
        ],
      },
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    expect(screen.getByText("Interview Availability")).toBeInTheDocument();
    expect(screen.getByText("Hello there")).toBeInTheDocument();
  });

  const kindThread = (overrides = {}) => ({
    threadId: 1,
    subject: "Interview Availability",
    needsReply: true,
    openBounce: { bouncedTo: "a@x.example" },
    replyAlias: "recruiting@circlecat.org",
    messages: [
      {
        messageId: 11,
        direction: "outbound",
        fromAddress: "recruiting@circlecat.org",
        toAddresses: "Cand <a@x.example>",
        inboundKind: null,
        bodyText: "Hello there",
        createdAt: "2026-07-23T00:00:00Z",
      },
      {
        messageId: 12,
        direction: "inbound",
        fromAddress: "cand@x.example",
        toAddresses: "recruiting@circlecat.org",
        inboundKind: "human",
        bodyText: "Sounds good",
        createdAt: "2026-07-23T00:01:00Z",
      },
      {
        messageId: 13,
        direction: "inbound",
        fromAddress: "noreply@x.example",
        toAddresses: "recruiting@circlecat.org",
        inboundKind: "auto_reply",
        bodyText: "Out of office",
        createdAt: "2026-07-23T00:02:00Z",
      },
      {
        messageId: 14,
        direction: "inbound",
        fromAddress: "mailer-daemon@googlemail.com",
        toAddresses: "recruiting@circlecat.org",
        inboundKind: "bounce",
        bodyText: "Address not found",
        createdAt: "2026-07-23T00:03:00Z",
      },
    ],
    ...overrides,
  });

  const openEmails = async (thread) => {
    ownerViewing();
    api.getApplicationEmails.mockResolvedValue({
      data: { defaultTo: "cand@x.com", threads: [thread] },
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
  };

  it("shows From and To, kind tags, the bounce banner and Needs reply", async () => {
    await openEmails(kindThread());

    expect(screen.getAllByText("From")).toHaveLength(4);
    expect(screen.getAllByText("To")).toHaveLength(4);
    expect(screen.getByText("Cand <a@x.example>")).toBeInTheDocument();
    expect(screen.getByText("cand@x.example")).toBeInTheDocument();
    expect(screen.getAllByText("Auto-reply")).toHaveLength(1);
    expect(screen.getAllByText("Delivery failed")).toHaveLength(1);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Delivery failed: your email to a@x.example was not delivered",
    );
    expect(screen.getByText("Needs reply")).toBeInTheDocument();
    expect(screen.queryByText("Not delivered")).not.toBeInTheDocument();
  });

  it("tags a message with failedRecipients as a bounce when inboundKind is absent", async () => {
    await openEmails(
      kindThread({
        openBounce: null,
        messages: [
          {
            messageId: 21,
            direction: "inbound",
            fromAddress: "mailer-daemon@googlemail.com",
            toAddresses: "recruiting@circlecat.org",
            failedRecipients: ["a@x.example"],
            bodyText: "Address not found",
            createdAt: "2026-07-23T00:03:00Z",
          },
        ],
      }),
    );

    expect(screen.getAllByText("Delivery failed")).toHaveLength(1);
  });

  it("shows no banner or Needs reply when the thread has neither", async () => {
    await openEmails(
      kindThread({
        needsReply: false,
        openBounce: null,
        messages: kindThread().messages.slice(0, 2),
      }),
    );

    expect(screen.queryByText("Needs reply")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText("Auto-reply")).not.toBeInTheDocument();
    expect(screen.getByText("Sounds good")).toBeInTheDocument();
  });

  it("shows each message's timestamp with the viewer's timezone name", async () => {
    ownerViewing();
    api.getApplicationEmails.mockResolvedValue({
      data: {
        defaultTo: "cand@x.com",
        threads: [
          {
            threadId: 1,
            subject: "Interview Availability",
            messages: [
              {
                messageId: 11,
                direction: "outbound",
                fromAddress: "recruiting@circlecat.org",
                bodyHtml: "<p>Hello there</p>",
                bodyText: "Hello there",
                createdAt: "2026-07-23T00:00:00Z",
              },
            ],
          },
        ],
      },
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));

    // Midnight UTC is still the previous evening in America/Los_Angeles (PDT).
    expect(
      screen.getByText(/· 2026-07-22 17:00 America\/Los_Angeles/),
    ).toBeInTheDocument();
  });

  it("styles a received body so paragraphs, lists and links stay readable", async () => {
    // Tailwind's preflight zeroes <p> margins, drops list markers and strips
    // link underlines and colour. A mail body rendered without these hooks
    // arrives as one dense block with invisible bullets and links that look
    // exactly like ordinary text.
    ownerViewing();
    api.getApplicationEmails.mockResolvedValue({
      data: {
        defaultTo: "cand@x.com",
        threads: [
          {
            threadId: 1,
            subject: "Interview Availability",
            messages: [
              {
                messageId: 11,
                direction: "inbound",
                fromAddress: "cand@x.com",
                bodyHtml:
                  "<style>body{display:none}</style>" +
                  "<p>first para</p><p>second para</p><ul><li>bullet</li></ul>" +
                  '<p><a href="https://x.test">a link</a></p>',
                bodyText: "first para",
                createdAt: "2026-07-23T00:00:00Z",
              },
            ],
          },
        ],
      },
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    const body = screen.getByText("first para").parentElement;
    expect(body.className).toContain("[&_p]:my-3");
    expect(body.className).toContain("[&_ul]:list-disc");
    expect(body.className).toContain("[&_ol]:list-decimal");
    expect(body.className).toContain("[&_a]:underline");
    expect(body.className).toContain("[contain:paint]");
    expect(body.querySelector("style")).toBeNull();
  });

  it("spaces the paragraphs of a template applied into the compose body", async () => {
    // Templates are paragraphs of HTML, and Tailwind's preflight zeroes <p>
    // margins — without a spacing hook an applied template collapses into one
    // block in the editor, even though the mail itself goes out fine.
    ownerViewing();
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    await user.click(screen.getByRole("button", { name: "Send email" }));
    const editor = screen.getByRole("textbox", { name: "Message" });
    expect(editor.className).toContain("[&_p]:my-3");
  });

  it("owner composes and sends a new email", async () => {
    ownerViewing();
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    await user.click(screen.getByRole("button", { name: "Send email" }));
    await user.type(screen.getByLabelText("Subject"), "Hi there");
    await user.type(screen.getByLabelText("Message"), "welcome");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(api.sendApplicationEmail).toHaveBeenCalledWith("101", {
        to: ["cand@x.com"],
        subject: "Hi there",
        body: "welcome",
        threadId: null,
      }),
    );
    expect(toast.success).toHaveBeenCalledWith("Email sent.");
  });

  it("compose has no Cc field, for a new email or a reply", async () => {
    ownerViewing();
    api.getApplicationEmails.mockResolvedValue({
      data: {
        defaultTo: "cand@x.com",
        threads: [
          {
            threadId: 1,
            subject: "Interview Availability",
            messages: [
              {
                messageId: 11,
                direction: "outbound",
                fromAddress: "recruiting@circlecat.org",
                bodyHtml: "<p>Hello there</p>",
                bodyText: "Hello there",
                createdAt: "2026-07-23T00:00:00Z",
              },
            ],
          },
        ],
      },
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));

    await user.click(screen.getByRole("button", { name: "Send email" }));
    expect(screen.getByRole("checkbox", { name: /cand@x\.com/ })).toBeChecked();
    expect(screen.queryByLabelText("Cc")).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    await user.click(
      screen.getByRole("button", { name: "Reply to Interview Availability" }),
    );
    expect(screen.getByLabelText("Subject")).toHaveValue(
      "Re: Interview Availability",
    );
    expect(screen.queryByLabelText("Cc")).not.toBeInTheDocument();
  });

  it("the Emails tab has no Refresh button, for an owner either", async () => {
    ownerViewing();
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    expect(
      await screen.findByRole("button", { name: "Send email" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Refresh" }),
    ).not.toBeInTheDocument();
  });

  /**
   * Render the page as the application's owner, switch to the Emails tab and
   * open the compose dialog (Reply on the first thread when `replyThread`,
   * otherwise a fresh Send email). Query with `screen.*` afterwards.
   *
   * @param {{replyThread?: boolean}} [options]
   */
  const renderComposeOpen = async ({ replyThread = false } = {}) => {
    ownerViewing();
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    await user.click(
      screen.getByRole("button", {
        name: replyThread ? /^Reply to / : "Send email",
      }),
    );
    return user;
  };

  /**
   * Put HTML into the contenteditable body. There is no execCommand in jsdom
   * and userEvent cannot type markup, so write innerHTML and fire the input
   * event the component listens on.
   *
   * @param {string} html
   */
  const setEditorHtml = (html) => {
    const editor = screen.getByRole("textbox", { name: "Message" });
    editor.innerHTML = html;
    fireEvent.input(editor);
    return editor;
  };

  const editorEl = () => screen.getByRole("textbox", { name: "Message" });

  it("prefills the signature into a new email", async () => {
    // The signature only ever lived inside the templates, so anything
    // written from scratch went out unsigned.
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: { templates: [], signatureHtml: SIGNATURE_HTML },
    });
    await renderComposeOpen();
    await waitFor(() => expect(editorEl().innerHTML).toBe(SIGNATURE_HTML));
  });

  it("highlights an unfilled marker inside the prefilled signature", async () => {
    // A sender with no name anywhere gets [YOUR NAME] in the signature. The
    // send-time warning already counts it, but it has to be *visible* too —
    // that is the whole reason the backend renders a marker instead of a blank.
    const unnamed =
      "<p>Best,<br><strong>[YOUR NAME]</strong><br>Circle Cat Inc.</p>";
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: { templates: [], signatureHtml: unnamed },
    });
    await renderComposeOpen();
    await waitFor(() =>
      expect(editorEl().innerHTML).toContain("<mark>[YOUR NAME]</mark>"),
    );
  });

  it("prefills the signature into a reply too", async () => {
    // Replies never apply a template (they keep their `Re:` subject), so
    // without this every single reply went out unsigned.
    api.getApplicationEmails.mockResolvedValue({
      data: {
        defaultTo: "cand@x.com",
        threads: [
          {
            threadId: 1,
            subject: "Interview Availability",
            messages: [
              {
                messageId: 11,
                direction: "inbound",
                fromAddress: "cand@x.com",
                bodyHtml: "<p>Hello there</p>",
                bodyText: "Hello there",
                createdAt: "2026-07-23T00:00:00Z",
              },
            ],
          },
        ],
      },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: { templates: [], signatureHtml: SIGNATURE_HTML },
    });
    await renderComposeOpen({ replyThread: true });
    await waitFor(() => expect(editorEl().innerHTML).toBe(SIGNATURE_HTML));
  });

  it("does not ask to overwrite when the body is only the prefilled signature", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: {
        templates: [
          {
            key: "rejection",
            label: "Rejection",
            subject: "Your Application to Circle Cat",
            bodyHtml: `<p>Dear Ana,</p>${SIGNATURE_HTML}`,
          },
        ],
        signatureHtml: SIGNATURE_HTML,
      },
    });
    const user = await renderComposeOpen();
    await waitFor(() => expect(editorEl().innerHTML).toBe(SIGNATURE_HTML));
    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(screen.getByRole("option", { name: "Rejection" }));
    // Applied straight away: an untouched prefill is not the recruiter's draft.
    expect(
      screen.queryByRole("button", { name: "Replace" }),
    ).not.toBeInTheDocument();
    await waitFor(() => expect(editorEl().textContent).toContain("Dear Ana,"));
  });

  it("keeps text typed before the signature arrives", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    let resolveTemplates;
    api.getApplicationEmailTemplates.mockReturnValue(
      new Promise((resolve) => {
        resolveTemplates = resolve;
      }),
    );
    await renderComposeOpen();
    setEditorHtml("<p>my own draft</p>");
    resolveTemplates({
      data: { templates: [], signatureHtml: SIGNATURE_HTML },
    });
    await waitFor(() => expect(editorEl().innerHTML).toContain("my own draft"));
    expect(editorEl().innerHTML).not.toContain("Circle Cat Inc.");
  });

  it("sends the contenteditable HTML, not escaped text", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen();
    setEditorHtml(
      '<p>Hello <b>Ana</b>, see <a href="https://x.com">this</a></p>',
    );
    await user.type(screen.getByLabelText("Subject"), "Hi");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(api.sendApplicationEmail).toHaveBeenCalledWith("101", {
        to: ["cand@x.com"],
        subject: "Hi",
        body: '<p>Hello <b>Ana</b>, see <a href="https://x.com">this</a></p>',
        threadId: null,
      }),
    );
  });

  it("strips disallowed markup before sending", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen();
    setEditorHtml('<p onclick="x()">Hi<script>bad()</script></p>');
    await user.type(screen.getByLabelText("Subject"), "Hi");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(api.sendApplicationEmail).toHaveBeenCalled());
    const sent = api.sendApplicationEmail.mock.calls[0][1].body;
    expect(sent).not.toContain("script");
    expect(sent).not.toContain("onclick");
    expect(sent).toContain("Hi");
  });

  it("keeps Send disabled while the editor has no text", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen();
    await user.type(screen.getByLabelText("Subject"), "Hi");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    // Markup without text (an empty paragraph) still counts as no message.
    setEditorHtml("<p></p>");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    setEditorHtml("<p>Now there is text</p>");
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("clears the editor between composes", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen();
    setEditorHtml("<p>First draft</p>");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByRole("button", { name: "Send email" }));
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveTextContent(
      "",
    );
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("fills subject and body from the chosen template on a new email", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: {
        templates: [
          {
            key: "rejection",
            label: "Rejection",
            subject: "Your Application to Circle Cat",
            bodyHtml: "<p>Dear Ana,</p>",
          },
        ],
        signatureHtml: SIGNATURE_HTML,
      },
    });
    const user = await renderComposeOpen();
    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(screen.getByRole("option", { name: "Rejection" }));

    expect(screen.getByLabelText(/subject/i)).toHaveValue(
      "Your Application to Circle Cat",
    );
    expect(
      screen.getByRole("textbox", { name: /message/i }).innerHTML,
    ).toContain("Dear Ana,");
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("keeps the reply subject when a template is applied", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: {
        defaultTo: "cand@x.com",
        threads: [
          {
            threadId: 9,
            subject: "Circle Cat Program - Interview Availability",
            messages: [
              {
                messageId: 1,
                direction: "inbound",
                fromAddress: "cand@x.com",
                bodyHtml: "<p>Hi</p>",
                bodyText: "Hi",
                createdAt: "2026-07-23T00:00:00Z",
              },
            ],
          },
        ],
      },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: {
        templates: [
          {
            key: "offer_onboarding",
            label: "Offer and onboarding",
            subject: "Welcome to Circle Cat — Onboarding & Next Steps",
            bodyHtml: "<p>Dear Ana,</p>",
          },
        ],
        signatureHtml: SIGNATURE_HTML,
      },
    });
    const user = await renderComposeOpen({ replyThread: true });
    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(
      screen.getByRole("option", { name: "Offer and onboarding" }),
    );

    expect(screen.getByLabelText(/subject/i)).toHaveValue(
      "Re: Circle Cat Program - Interview Availability",
    );
  });

  it("asks before overwriting a body the sender already typed", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: {
        templates: [
          {
            key: "rejection",
            label: "Rejection",
            subject: "S",
            bodyHtml: "<p>T</p>",
          },
        ],
        signatureHtml: SIGNATURE_HTML,
      },
    });
    const user = await renderComposeOpen();
    const editor = setEditorHtml("<p>my own draft</p>");

    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(screen.getByRole("option", { name: "Rejection" }));

    expect(
      screen.getByText(/replace what you have written/i),
    ).toBeInTheDocument();
    expect(editor.innerHTML).toContain("my own draft");

    await user.click(screen.getByRole("button", { name: /replace/i }));
    expect(editor.innerHTML).toContain("T");
  });

  it("leaves the template trigger unchanged after Cancel", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: {
        templates: [
          {
            key: "rejection",
            label: "Rejection",
            subject: "S",
            bodyHtml: "<p>T</p>",
          },
        ],
        signatureHtml: SIGNATURE_HTML,
      },
    });
    const user = await renderComposeOpen();
    setEditorHtml("<p>my own draft</p>");

    const trigger = screen.getByRole("combobox", { name: /template/i });
    await user.click(trigger);
    await user.click(screen.getByRole("option", { name: "Rejection" }));
    const confirmDialog = screen.getByRole("dialog", {
      name: /replace the current message/i,
    });

    await user.click(
      within(confirmDialog).getByRole("button", { name: "Cancel" }),
    );

    // The trigger is a pure action control now (its committed value never
    // leaves ""), so it can never name a template; the "Applied: <label>"
    // text beside it is the only thing that reports an application, and a
    // cancelled overwrite must not produce it either.
    expect(trigger).not.toHaveTextContent("Rejection");
    expect(screen.queryByText(/applied:/i)).not.toBeInTheDocument();
    expect(
      screen.queryByText(/replace what you have written/i),
    ).not.toBeInTheDocument();
  });

  it("prompts again when the same template is re-picked after Cancel", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: {
        templates: [
          {
            key: "rejection",
            label: "Rejection",
            subject: "S",
            bodyHtml: "<p>T</p>",
          },
        ],
        signatureHtml: SIGNATURE_HTML,
      },
    });
    const user = await renderComposeOpen();
    setEditorHtml("<p>my own draft</p>");

    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(screen.getByRole("option", { name: "Rejection" }));
    const firstConfirmDialog = screen.getByRole("dialog", {
      name: /replace the current message/i,
    });
    await user.click(
      within(firstConfirmDialog).getByRole("button", { name: "Cancel" }),
    );
    expect(
      screen.queryByText(/replace what you have written/i),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(screen.getByRole("option", { name: "Rejection" }));

    expect(
      screen.getByText(/replace what you have written/i),
    ).toBeInTheDocument();
  });

  it("re-applies the same template when it is picked again after the body was edited", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: {
        templates: [
          {
            key: "rejection",
            label: "Rejection",
            subject: "S",
            bodyHtml: "<p>Template body</p>",
          },
        ],
        signatureHtml: SIGNATURE_HTML,
      },
    });
    const user = await renderComposeOpen();
    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(screen.getByRole("option", { name: "Rejection" }));
    expect(
      screen.getByRole("textbox", { name: /message/i }).innerHTML,
    ).toContain("Template body");
    expect(screen.getByText("Applied: Rejection")).toBeInTheDocument();

    // Hand-edit the applied template into something the sender wants thrown
    // away, then reach for the very same template again.
    const editor = setEditorHtml("<p>mangled draft</p>");
    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(screen.getByRole("option", { name: "Rejection" }));

    // The pick has to register even though the same template is already
    // applied: the Select's committed value is held at "", so Radix's
    // controlled-setter guard sees "rejection" !== "" and forwards
    // onValueChange. Were the applied key the Select's value, this pick would
    // be a silent no-op and the sender would be stuck with the mangled body.
    expect(
      screen.getByText(/replace what you have written/i),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /replace/i }));
    expect(editor.innerHTML).toContain("Template body");
    expect(editor.innerHTML).not.toContain("mangled draft");
    expect(screen.getByText("Applied: Rejection")).toBeInTheDocument();
  });

  it("highlights unfilled bracket markers in the editor", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: {
        templates: [
          {
            key: "interview_rescheduled",
            label: "Interview rescheduled",
            subject: "S",
            bodyHtml: "<p>rescheduled to [INTERVIEW DATE/TIME].</p>",
          },
        ],
        signatureHtml: SIGNATURE_HTML,
      },
    });
    const user = await renderComposeOpen();
    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(
      screen.getByRole("option", { name: "Interview rescheduled" }),
    );

    const editor = screen.getByRole("textbox", { name: /message/i });
    expect(editor.querySelectorAll("mark")).toHaveLength(1);
    expect(editor.querySelector("mark").textContent).toBe(
      "[INTERVIEW DATE/TIME]",
    );
  });

  it("warns once before sending a body with unfilled markers", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen();
    setEditorHtml("<p>on [INTERVIEW DATE/TIME] with [MANAGER NAME]</p>");
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    await user.click(screen.getByRole("button", { name: /^send$/i }));

    expect(screen.getByText(/2 placeholders/i)).toBeInTheDocument();
    expect(api.sendApplicationEmail).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: /send anyway/i }));
    expect(api.sendApplicationEmail).toHaveBeenCalledTimes(1);
  });

  it("uses singular wording when exactly one placeholder is left", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen();
    // One marker is the common case: interview_rescheduled carries exactly one.
    setEditorHtml("<p>rescheduled to [INTERVIEW DATE/TIME]</p>");
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    await user.click(screen.getByRole("button", { name: /^send$/i }));

    expect(
      screen.getByText(/still has 1 placeholder in square brackets/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/1 placeholders/i)).not.toBeInTheDocument();
  });

  it("keeps Send disabled while no recipient is ticked or the subject is empty, body text notwithstanding", async () => {
    // A candidate with no contact email: nothing is ticked when the composer
    // opens, and the Purrf address has to be ticked by hand.
    api.getApplicationEmails.mockResolvedValue({
      data: {
        threads: [],
        defaultTo: null,
        recipientOptions: [{ address: "cand@x.com", label: "Alternative" }],
      },
    });
    const user = await renderComposeOpen();
    setEditorHtml("<p>Ready to go</p>");
    const send = screen.getByRole("button", { name: /^send$/i });
    expect(send).toBeDisabled();

    // Body plus subject is still not enough without a recipient — handleSubmit
    // would return silently, so the button must not invite the click.
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    expect(send).toBeDisabled();

    await user.click(screen.getByRole("checkbox", { name: /cand@x\.com/ }));
    expect(send).toBeEnabled();

    await user.clear(screen.getByLabelText(/subject/i));
    expect(send).toBeDisabled();
  });

  it("does not strip the marker text itself when sending anyway", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen();
    setEditorHtml("<p>on <mark>[INTERVIEW DATE/TIME]</mark></p>");
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    await user.click(screen.getByRole("button", { name: /^send$/i }));
    await user.click(screen.getByRole("button", { name: /send anyway/i }));

    const sent = api.sendApplicationEmail.mock.calls[0][1].body;
    expect(sent).not.toContain("<mark>");
    expect(sent).toContain("[INTERVIEW DATE/TIME]");
  });

  it("sends straight away when no markers remain", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen();
    setEditorHtml("<p>all filled in</p>");
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    await user.click(screen.getByRole("button", { name: /^send$/i }));

    expect(api.sendApplicationEmail).toHaveBeenCalledTimes(1);
  });

  it("recognizes only fully-uppercase brackets as markers, not ordinary bracketed prose", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const MUST_MATCH = [
      "[INTERVIEW DATE/TIME]",
      "[SOFTWARE ENGINEER VOLUNTEER / SOFTWARE ENGINEER INTERN]",
      "[MANAGER NAME]",
      "[MANAGER EMAIL]",
      "[START DATE]",
    ];
    const MUST_NOT_MATCH = [
      "[See attached resume]",
      "[Note: pending]",
      "[Re: interview]",
    ];
    api.getApplicationEmailTemplates.mockResolvedValue({
      data: {
        templates: [
          {
            key: "mixed",
            label: "Mixed brackets",
            subject: "S",
            bodyHtml: `<p>${[...MUST_MATCH, ...MUST_NOT_MATCH].join(" ")}</p>`,
          },
        ],
        signatureHtml: SIGNATURE_HTML,
      },
    });
    const user = await renderComposeOpen();
    await user.click(screen.getByRole("combobox", { name: /template/i }));
    await user.click(screen.getByRole("option", { name: "Mixed brackets" }));

    // highlightBrackets: only the 5 real markers get wrapped, in order, and
    // the regex's shared `lastIndex` (it carries the `g` flag) doesn't skip
    // any of them when they all appear in a single pass.
    const editor = screen.getByRole("textbox", { name: /message/i });
    const marks = Array.from(editor.querySelectorAll("mark"));
    expect(marks.map((m) => m.textContent)).toEqual(MUST_MATCH);

    // countUnfilledBrackets: sending should warn about exactly the 5 real
    // markers, not the 8 total bracketed phrases in the body.
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    await user.click(screen.getByRole("button", { name: /^send$/i }));
    expect(screen.getByText(/5 placeholders/i)).toBeInTheDocument();
  });

  it("does not warn when the body only has ordinary bracketed prose, no real markers", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen();
    setEditorHtml(
      "<p>[See attached resume] [Note: pending] [Re: interview]</p>",
    );
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    await user.click(screen.getByRole("button", { name: /^send$/i }));

    expect(api.sendApplicationEmail).toHaveBeenCalledTimes(1);
    expect(
      screen.queryByText(/unfilled placeholders/i),
    ).not.toBeInTheDocument();
  });

  it("disables Send anyway while the send is in flight, to prevent a double-submit", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    let resolveSend;
    api.sendApplicationEmail.mockReturnValue(
      new Promise((resolve) => {
        resolveSend = resolve;
      }),
    );
    const user = await renderComposeOpen();
    setEditorHtml("<p>on [INTERVIEW DATE/TIME]</p>");
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    await user.click(screen.getByRole("button", { name: /^send$/i }));

    const sendAnyway = screen.getByRole("button", { name: /send anyway/i });
    await user.click(sendAnyway);
    expect(sendAnyway).toBeDisabled();

    // A second click while the first send is still pending must not fire again.
    await user.click(sendAnyway);
    expect(api.sendApplicationEmail).toHaveBeenCalledTimes(1);

    resolveSend({ data: {} });
    await waitFor(() =>
      expect(
        screen.queryByText(/unfilled placeholders/i),
      ).not.toBeInTheDocument(),
    );
  });

  it("blocks Escape from dismissing the warning dialog while the send is in flight", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [], defaultTo: "cand@x.com" },
    });
    let resolveSend;
    api.sendApplicationEmail.mockReturnValue(
      new Promise((resolve) => {
        resolveSend = resolve;
      }),
    );
    const user = await renderComposeOpen();
    setEditorHtml("<p>on [INTERVIEW DATE/TIME]</p>");
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    await user.click(screen.getByRole("button", { name: /^send$/i }));
    await user.click(screen.getByRole("button", { name: /send anyway/i }));

    expect(
      screen.getByRole("dialog", { name: /unfilled placeholders/i }),
    ).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(
      screen.getByRole("dialog", { name: /unfilled placeholders/i }),
    ).toBeInTheDocument();

    resolveSend({ data: {} });
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: /unfilled placeholders/i }),
      ).not.toBeInTheDocument(),
    );
  });

  const threadChanged = () =>
    Object.assign(new Error("This thread has new messages."), {
      response: {
        status: 409,
        data: {
          success: false,
          message: "This thread has new messages.",
          data: { code: "THREAD_CHANGED" },
        },
      },
    });

  // Newest first, the order the backend sends a thread's messages in.
  const replyableThread = (extraMessages = []) => ({
    threadId: 1,
    subject: "Interview Availability",
    needsReply: true,
    replyTo: "cand.reply@x.com",
    messages: [
      ...extraMessages,
      {
        messageId: 12,
        direction: "inbound",
        fromAddress: "cand.reply@x.com",
        toAddresses: "recruiting@circlecat.org",
        bodyHtml: "<p>Sounds good</p>",
        bodyText: "Sounds good",
        createdAt: "2026-07-23T01:00:00Z",
        attachments: [{ name: "resume.pdf", size: 2048 }],
      },
      {
        messageId: 11,
        direction: "outbound",
        fromAddress: "recruiting@circlecat.org",
        toAddresses: "cand@x.com",
        bodyHtml: "<p>Hello there</p>",
        bodyText: "Hello there",
        createdAt: "2026-07-23T00:00:00Z",
      },
    ],
  });

  it("ticks the contact email by default and sends to every ticked address", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: {
        threads: [],
        defaultTo: "cand@x.com",
        canSend: true,
        recipientOptions: [
          { address: "cand@x.com", label: "Primary contact" },
          { address: "ana@purrf.example", label: "Alternative" },
        ],
      },
    });
    const user = await renderComposeOpen();
    expect(screen.getByRole("checkbox", { name: /cand@x\.com/ })).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: /ana@purrf\.example/ }),
    ).not.toBeChecked();
    await user.click(
      screen.getByRole("checkbox", { name: /ana@purrf\.example/ }),
    );
    setEditorHtml("<p>hello</p>");
    await user.type(screen.getByLabelText(/subject/i), "Hi");
    await user.click(screen.getByRole("button", { name: /^send$/i }));
    await waitFor(() =>
      expect(api.sendApplicationEmail).toHaveBeenCalledWith("101", {
        to: ["cand@x.com", "ana@purrf.example"],
        subject: "Hi",
        body: "<p>hello</p>",
        threadId: null,
      }),
    );
  });

  it("replies to the thread's reply address with the last message seen", async () => {
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [replyableThread()], defaultTo: "cand@x.com" },
    });
    const user = await renderComposeOpen({ replyThread: true });
    const dialog = screen.getByRole("dialog", { name: "Reply" });
    expect(within(dialog).getByText("cand.reply@x.com")).toBeInTheDocument();
    expect(within(dialog).queryByRole("checkbox")).not.toBeInTheDocument();
    setEditorHtml("<p>Thanks</p>");
    await user.click(within(dialog).getByRole("button", { name: /^send$/i }));
    await waitFor(() =>
      expect(api.sendApplicationEmail).toHaveBeenCalledWith("101", {
        to: ["cand.reply@x.com"],
        subject: "Re: Interview Availability",
        body: "<p>Thanks</p>",
        threadId: 1,
        lastSeenMessageId: 12,
      }),
    );
  });

  it("keeps the reply draft and shows the new message when the thread changed", async () => {
    const newer = {
      messageId: 13,
      direction: "inbound",
      fromAddress: "cand.reply@x.com",
      toAddresses: "recruiting@circlecat.org",
      bodyHtml: "<p>One more question</p>",
      bodyText: "One more question",
      createdAt: "2026-07-23T02:00:00Z",
    };
    api.getApplicationEmails
      .mockResolvedValueOnce({
        data: { threads: [replyableThread()], defaultTo: "cand@x.com" },
      })
      .mockResolvedValueOnce({
        data: { threads: [replyableThread([newer])], defaultTo: "cand@x.com" },
      });
    api.sendApplicationEmail.mockRejectedValueOnce(threadChanged());
    const user = await renderComposeOpen({ replyThread: true });
    const dialog = screen.getByRole("dialog", { name: "Reply" });
    setEditorHtml("<p>Thanks</p>");
    await user.click(within(dialog).getByRole("button", { name: /^send$/i }));

    expect(await within(dialog).findByRole("status")).toHaveTextContent(
      "Not sent: this thread has new messages since you opened it.",
    );
    expect(within(dialog).getByText("One more question")).toBeInTheDocument();
    expect(editorEl().innerHTML).toContain("Thanks");
    expect(toast.error).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole("button", { name: /^send$/i }));
    await waitFor(() =>
      expect(api.sendApplicationEmail).toHaveBeenLastCalledWith(
        "101",
        expect.objectContaining({ threadId: 1, lastSeenMessageId: 13 }),
      ),
    );
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Reply" }),
      ).not.toBeInTheDocument(),
    );
  });

  it("links each attachment to the application's download endpoint", async () => {
    api.applicationEmailAttachmentUrl.mockImplementation(
      (id, messageId, index) =>
        `/api/recruiting/applications/${id}/emails/messages/${messageId}/attachments/${index}`,
    );
    await openEmails(replyableThread());
    const link = screen.getByRole("link", { name: /resume\.pdf/ });
    expect(link).toHaveAttribute(
      "href",
      "/api/recruiting/applications/101/emails/messages/12/attachments/0",
    );
    expect(link).toHaveAttribute("download");
  });

  it("disables Send email and Reply with a setup hint when the conversation cannot send", async () => {
    ownerViewing();
    api.getApplicationEmails.mockResolvedValue({
      data: {
        threads: [replyableThread()],
        defaultTo: "cand@x.com",
        canSend: false,
      },
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    await screen.findByText("Interview Availability");
    for (const button of [
      screen.getByRole("button", { name: "Send email" }),
      screen.getByRole("button", { name: /^Reply/ }),
    ]) {
      expect(button).toBeDisabled();
      expect(button).toHaveAttribute(
        "title",
        "Sending email is not set up here",
      );
    }
  });

  it("closes the compose dialog on moving to another application", async () => {
    ownerViewing();
    api.getApplicationEmails.mockResolvedValue({
      data: { threads: [replyableThread()], defaultTo: "cand@x.com" },
    });
    const user = userEvent.setup();
    const { router } = renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    await user.click(screen.getByRole("button", { name: /^Reply/ }));
    expect(screen.getByRole("dialog", { name: "Reply" })).toBeInTheDocument();

    await act(() => router.navigate("/recruiting/applications/102"));
    await waitFor(() =>
      expect(api.getApplicationDetail).toHaveBeenCalledWith("102"),
    );
    await waitLoaded();
    // A dialog left open would make the rest of the page inert to user.click.
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Emails" }));
    await screen.findByText("Interview Availability");

    expect(
      screen.queryByRole("dialog", { name: "Reply" }),
    ).not.toBeInTheDocument();
  });

  it("read.all viewer who is not an owner sees no compose control", async () => {
    authState.userId = 999;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, canView: true }),
    });
    const user = userEvent.setup();
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Emails" }));
    expect(
      screen.queryByRole("button", { name: "Send email" }),
    ).not.toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — interview meeting card & scheduling", () => {
  beforeEach(() => {
    // Interview-card tests exercise the card/dialog themselves, not the
    // no-evaluation reminder, which only intercepts a STAGE/round advance.
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("recruiter_screening"), confirmedEval("tech")],
    });
  });

  it("renders the interview meeting card on a behavioral application", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "behavioral" }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByText("Interview Meeting")).toBeInTheDocument();
    expect(screen.getByText("Not scheduled")).toBeInTheDocument();
  });

  it("still renders the card with its terminal warning when the application was rejected with a meeting still on the calendar", async () => {
    // Defensive mount branch: the application moved off behavioral/tech
    // (rejected), but the interview row was never cancelled -- the card
    // must still mount (`showInterviewCard`'s `|| detail.interview != null`)
    // so the recruiter can see and cancel it, and it must show the
    // terminal warning with Edit dropped but Cancel kept.
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "rejected",
        interview: INTERVIEW_FIXTURE,
      }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByText(/still on the calendar/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Edit" }),
    ).not.toBeInTheDocument();
  });

  it("shows a read.all non-owner viewer the card's state with no controls", async () => {
    // Default authState.userId (999) is neither OWNER_ID nor the assignee --
    // a plain read.all (canView) viewer, same signal (`detail.isOwner`) the
    // rest of the page already uses to distinguish an owner from a read.all
    // holder (see canReassign, the Operate row, etc.).
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: false,
        canView: true,
        stage: "behavioral",
        interview: INTERVIEW_FIXTURE,
      }),
    });
    renderPage();
    await waitLoaded();

    // Same state an owner sees...
    expect(screen.getByText(/2026-08-05/)).toBeInTheDocument();
    expect(
      screen.getByText("meet.google.com/abc-defg-hij"),
    ).toBeInTheDocument();
    // ...none of the owner's controls.
    expect(
      screen.queryByRole("button", { name: "Edit" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Cancel" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Schedule meeting" }),
    ).not.toBeInTheDocument();
  });

  it("keeps the owner's controls on the same booked card", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "behavioral",
        interview: INTERVIEW_FIXTURE,
      }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
  });

  it("does not render the card on recruiter screening", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "recruiter_screening" }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.queryByText("Interview Meeting")).not.toBeInTheDocument();
  });

  it("does not render the card on board review", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "board_review" }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.queryByText("Interview Meeting")).not.toBeInTheDocument();
  });

  it("does not render the card in the assignee's evaluate-mode view", async () => {
    // An explicit scope boundary: evaluate mode (the "My Interview
    // Evaluations" link)
    // is a reduced, rubric-only view for the current-stage assignee -- it
    // never renders the owner/read.all info panel the card lives in, even
    // when the assignee's own stage is behavioral/tech.
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: false,
        canView: false,
        assigneeId: ASSIGNEE_ID,
        stage: "behavioral",
      }),
    });
    renderEvaluatorPage();
    await waitLoaded();

    expect(screen.queryByText("Interview Meeting")).not.toBeInTheDocument();
  });

  it("shows Reassign, enabled, on behavioral and tech while nothing is booked", async () => {
    authState.userId = OWNER_ID;
    for (const stage of ["behavioral", "tech"]) {
      api.getApplicationDetail.mockResolvedValue({
        data: makeDetail({ isOwner: true, stage }),
      });
      const { unmount } = renderPage();
      await waitLoaded();
      const reassign = screen.getByRole("button", { name: "Reassign" });
      expect(reassign).toBeEnabled();
      expect(reassign).not.toHaveAttribute("title");
      unmount();
    }
  });

  it("disables Reassign while the booked meeting has not ended", async () => {
    // Started but not over: the end time is what frees the interviewer.
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "behavioral",
        interview: {
          ...INTERVIEW_FIXTURE,
          startAt: "2000-08-05T21:00:00Z",
          endAt: "2099-08-05T21:45:00Z",
        },
      }),
    });
    renderPage();
    await waitLoaded();

    const reassign = screen.getByRole("button", { name: "Reassign" });
    expect(reassign).toBeDisabled();
    expect(reassign).toHaveAttribute(
      "title",
      "The interview is in progress. Change the interviewer after its scheduled end time.",
    );
  });

  it("says to cancel first when the booked meeting has not started", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "behavioral",
        interview: {
          ...INTERVIEW_FIXTURE,
          startAt: "2099-08-05T21:00:00Z",
          endAt: "2099-08-05T21:45:00Z",
        },
      }),
    });
    renderPage();
    await waitLoaded();

    expect(screen.getByRole("button", { name: "Reassign" })).toHaveAttribute(
      "title",
      "Cancel the booked interview before changing the interviewer.",
    );
    expect(screen.getByRole("button", { name: "Cancel" })).toBeEnabled();
  });

  it.each([
    ["nobody has submitted", [], false],
    [
      "only an earlier interviewer has submitted",
      [confirmedEval("behavioral", 1, 4242)],
      false,
    ],
    [
      "the interviewer submitted only another session",
      [confirmedEval("behavioral", 2)],
      false,
    ],
    [
      "the interviewer submitted only another stage",
      [confirmedEval("tech")],
      false,
    ],
    [
      "the interviewer has only a draft",
      [{ ...confirmedEval("behavioral"), isConfirmed: false }],
      false,
    ],
    [
      "the current interviewer has submitted",
      [confirmedEval("behavioral")],
      true,
    ],
  ])(
    "on a started meeting where %s, Cancel being open is as expected",
    async (_case, evaluations, open) => {
      authState.userId = OWNER_ID;
      api.getEvaluationsForApplication.mockResolvedValue({ data: evaluations });
      api.getApplicationDetail.mockResolvedValue({
        data: makeDetail({
          isOwner: true,
          stage: "behavioral",
          interview: {
            ...INTERVIEW_FIXTURE,
            startAt: "2000-08-05T21:00:00Z",
            endAt: "2000-08-05T21:45:00Z",
          },
        }),
      });
      renderPage();
      await waitLoaded();

      const cancel = screen.getByRole("button", { name: "Cancel" });
      if (open) {
        await waitFor(() => expect(cancel).toBeEnabled());
      } else {
        expect(cancel).toBeDisabled();
        await userEvent.hover(cancel.parentElement);
        expect(await screen.findByRole("tooltip")).toHaveTextContent(
          /can be cancelled only after the evaluation/,
        );
      }
    },
  );

  it("follows an open page through the interview's start and end", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.setSystemTime(new Date("2030-01-01T12:00:00Z"));
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      authState.userId = OWNER_ID;
      api.getApplicationDetail.mockResolvedValue({
        data: makeDetail({
          isOwner: true,
          stage: "behavioral",
          interview: {
            ...INTERVIEW_FIXTURE,
            startAt: "2030-01-01T12:05:00Z",
            endAt: "2030-01-01T12:50:00Z",
          },
        }),
      });
      renderPage();
      await waitLoaded();
      await user.click(screen.getByRole("button", { name: "Cancel" }));
      const confirm = screen.getByRole("button", { name: "Cancel meeting" });
      expect(confirm).toBeEnabled();

      act(() => vi.advanceTimersByTime(5 * 60 * 1000));
      expect(confirm).toBeDisabled();
      await user.click(screen.getByRole("button", { name: "Keep it" }));
      expect(screen.getByRole("button", { name: "Reassign" })).toBeDisabled();

      act(() => vi.advanceTimersByTime(45 * 60 * 1000));
      expect(screen.getByRole("button", { name: "Reassign" })).toBeEnabled();
    } finally {
      vi.useRealTimers();
    }
  });

  it("enables Reassign again once the booked meeting has ended", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "tech",
        interview: {
          ...INTERVIEW_FIXTURE,
          stage: "tech",
          startAt: "2000-08-05T21:00:00Z",
          endAt: "2000-08-05T21:45:00Z",
        },
      }),
    });
    renderPage();
    await waitLoaded();

    const reassign = screen.getByRole("button", { name: "Reassign" });
    expect(reassign).toBeEnabled();
    expect(reassign).not.toHaveAttribute("title");
  });

  it("still shows Reassign on recruiter screening and board review", async () => {
    authState.userId = OWNER_ID;
    for (const stage of ["recruiter_screening", "board_review"]) {
      api.getApplicationDetail.mockResolvedValue({
        data: makeDetail({ isOwner: true, stage }),
      });
      const { unmount } = renderPage();
      await waitLoaded();
      expect(
        screen.getByRole("button", { name: "Reassign" }),
      ).toBeInTheDocument();
      unmount();
    }
  });

  it("prefills the stage default when advancing into behavioral", async () => {
    // The screening assignee (10) differs from behavioral's default (11), so
    // carrying the current assignee forward would fail here.
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "recruiter_screening",
      }),
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Behavioral" }),
    );

    expect(
      screen.getByRole("radio", { name: /ivan interviewer/i }),
    ).toBeChecked();
    expect(
      screen.getByRole("radio", { name: /eve evaluator/i }),
    ).not.toBeChecked();
    expect(api.changeApplicationStage).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));
    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "behavioral",
        assigneeId: 11,
      }),
    );
  });

  it("opens the assignee picker with no prefill when advancing into tech", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("behavioral")],
    });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "behavioral",
      }),
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Tech" }));

    expect(screen.getByRole("radio", { name: /decide later/i })).toBeChecked();
    expect(
      screen.getByRole("radio", { name: /eve evaluator/i }),
    ).not.toBeChecked();
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));
    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "tech",
        assigneeId: undefined,
      }),
    );
  });

  it("keeps the assignee picker when advancing into board review", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    const jobWithBoardReview = {
      ...JOB,
      pipelineConfig: {
        ...JOB.pipelineConfig,
        stages: [
          ...JOB.pipelineConfig.stages,
          { stage: "board_review", rounds: 1 },
        ],
      },
    };
    api.getJob.mockResolvedValue({ data: jobWithBoardReview });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "tech",
      }),
    });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Board review" }),
    );

    expect(screen.getByRole("radio", { name: /decide later/i })).toBeChecked();
    expect(
      screen.getByRole("radio", { name: /ivan interviewer/i }),
    ).toBeInTheDocument();
  });

  it("blocks scheduling on an unassigned behavioral round", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: null,
        stage: "behavioral",
      }),
    });
    renderPage();
    await waitLoaded();

    expect(
      screen.getByRole("button", { name: "Schedule meeting" }),
    ).toBeDisabled();
    expect(
      screen.getByText("Assign an interviewer before booking the interview."),
    ).toBeInTheDocument();
  });

  it("schedules a meeting with the round's assignee and refreshes the detail", async () => {
    // The assignee (10) differs from behavioral's stage default (11), so a
    // fallback to the default would send the wrong interviewer.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-08-01T12:00:00Z"));
    onTestFinished(() => {
      vi.useRealTimers();
    });
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail
      .mockResolvedValueOnce({
        data: makeDetail({
          isOwner: true,
          assigneeId: ASSIGNEE_ID,
          stage: "behavioral",
        }),
      })
      .mockResolvedValue({
        data: makeDetail({
          isOwner: true,
          assigneeId: ASSIGNEE_ID,
          stage: "behavioral",
          interview: INTERVIEW_FIXTURE,
        }),
      });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Schedule meeting" }));
    expect(screen.getByText("Interviewer: Eve Evaluator")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Date"), {
      target: { value: "2026-08-05" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "14:00" },
    });
    await user.click(screen.getByRole("button", { name: "Schedule" }));

    await waitFor(() =>
      expect(api.scheduleInterview).toHaveBeenCalledWith("101", {
        assigneeId: ASSIGNEE_ID,
        date: "2026-08-05",
        startTime: "14:00",
        durationMinutes: 45,
        timezone: "America/Los_Angeles",
      }),
    );
    expect(toast.success).toHaveBeenCalled();
    // The refreshed detail carries the booked meeting.
    await waitFor(() =>
      expect(screen.getByText(/2026-08-05/)).toBeInTheDocument(),
    );
  });

  it("confirms before cancelling and calls the API", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "behavioral",
        interview: {
          ...INTERVIEW_FIXTURE,
          startAt: "2099-08-05T21:00:00Z",
          endAt: "2099-08-05T21:45:00Z",
        },
      }),
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(
      screen.getByText("Cancel this interview meeting?"),
    ).toBeInTheDocument();
    expect(api.cancelInterview).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Cancel meeting" }));
    await waitFor(() =>
      expect(api.cancelInterview).toHaveBeenCalledWith("101"),
    );
  });

  it("surfaces the backend message when the calendar event is gone", async () => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        assigneeId: ASSIGNEE_ID,
        stage: "behavioral",
        interview: INTERVIEW_FIXTURE,
      }),
    });
    api.updateInterview.mockRejectedValue(
      new Error(
        "This meeting no longer exists on the calendar. Cancel it here and schedule a new one.",
      ),
    );
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Edit" }));
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "This meeting no longer exists on the calendar. Cancel it here and schedule a new one.",
      ),
    );
  });

  /** Render the Timeline tab with one activity row and return the user. */
  const renderTimelineWith = async (row) => {
    const user = userEvent.setup();
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, stage: "behavioral" }),
    });
    api.getApplicationActivity.mockResolvedValue({ data: [row] });
    renderPage();
    await waitLoaded();
    await user.click(screen.getByRole("tab", { name: "Timeline" }));
    return user;
  };

  it("describes interview_scheduled with the resolved zone, time and interviewer", async () => {
    await renderTimelineWith({
      id: 1,
      eventType: "recruiting.interview_scheduled",
      details: {
        stage: "behavioral",
        round: 1,
        assigneeId: 10,
        assigneeName: "Bob Lee",
        startAt: "2026-08-05T21:00:00Z",
        endAt: "2026-08-05T21:45:00Z",
        timezone: "America/Los_Angeles",
        googleEventId: "evt-1",
      },
      actorName: "Jane Smith",
      createdAt: "2026-07-20T00:00:00Z",
    });

    // 21:00Z is 14:00 in America/Los_Angeles; IANA name verbatim, no PDT/PST.
    expect(
      screen.getByText(
        /Scheduled the Behavioral interview meeting for 2026-08-05 14:00 America\/Los_Angeles with Bob Lee, by Jane Smith/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/PDT|PST/)).toBeNull();
  });

  it("describes interview_cancelled with what was cancelled and when", async () => {
    await renderTimelineWith({
      id: 3,
      eventType: "recruiting.interview_cancelled",
      details: {
        stage: "behavioral",
        round: 1,
        assigneeId: 10,
        assigneeName: "Bob Lee",
        startAt: "2026-08-05T21:00:00Z",
        endAt: "2026-08-05T21:45:00Z",
        timezone: "America/Los_Angeles",
        googleEventId: "evt-1",
      },
      actorName: "Jane Smith",
      createdAt: "2026-07-22T00:00:00Z",
    });

    expect(
      screen.getByText(
        /Cancelled the Behavioral interview meeting that was set for 2026-08-05 14:00 America\/Los_Angeles, by Jane Smith/,
      ),
    ).toBeInTheDocument();
  });

  it("describes interview_updated as a reschedule when only the time moved", async () => {
    await renderTimelineWith({
      id: 2,
      eventType: "recruiting.interview_updated",
      details: {
        stage: "behavioral",
        round: 1,
        assigneeId: 10,
        assigneeName: "Bob Lee",
        startAt: "2026-08-06T22:00:00Z",
        endAt: "2026-08-06T22:45:00Z",
        timezone: "America/Los_Angeles",
        googleEventId: "evt-1",
        fromStartAt: "2026-08-05T21:00:00Z",
        fromEndAt: "2026-08-05T21:45:00Z",
        fromAssigneeId: 10,
      },
      actorName: "Jane Smith",
      createdAt: "2026-07-21T00:00:00Z",
    });

    expect(
      screen.getByText(
        /Rescheduled the Behavioral interview meeting from 2026-08-05 14:00 America\/Los_Angeles to 2026-08-06 15:00 America\/Los_Angeles, by Jane Smith/,
      ),
    ).toBeInTheDocument();
  });

  it("describes interview_updated as a reassignment when only the interviewer swapped", async () => {
    await renderTimelineWith({
      id: 2,
      eventType: "recruiting.interview_updated",
      details: {
        stage: "behavioral",
        round: 1,
        assigneeId: 11,
        assigneeName: "Ivan Interviewer",
        startAt: "2026-08-05T21:00:00Z",
        endAt: "2026-08-05T21:45:00Z",
        timezone: "America/Los_Angeles",
        googleEventId: "evt-1",
        fromStartAt: "2026-08-05T21:00:00Z",
        fromEndAt: "2026-08-05T21:45:00Z",
        fromAssigneeId: 10,
        fromAssigneeName: "Bob Lee",
      },
      actorName: "Jane Smith",
      createdAt: "2026-07-21T00:00:00Z",
    });

    expect(
      screen.getByText(
        /Reassigned the Behavioral interview meeting from Bob Lee to Ivan Interviewer, by Jane Smith/,
      ),
    ).toBeInTheDocument();
  });

  it("describes interview_updated as both when the time and the interviewer both changed", async () => {
    await renderTimelineWith({
      id: 2,
      eventType: "recruiting.interview_updated",
      details: {
        stage: "behavioral",
        round: 1,
        assigneeId: 11,
        assigneeName: "Ivan Interviewer",
        startAt: "2026-08-06T22:00:00Z",
        endAt: "2026-08-06T22:45:00Z",
        timezone: "America/Los_Angeles",
        googleEventId: "evt-1",
        fromStartAt: "2026-08-05T21:00:00Z",
        fromEndAt: "2026-08-05T21:45:00Z",
        fromAssigneeId: 10,
        fromAssigneeName: "Bob Lee",
      },
      actorName: "Jane Smith",
      createdAt: "2026-07-21T00:00:00Z",
    });

    expect(
      screen.getByText(
        /Rescheduled the Behavioral interview meeting from 2026-08-05 14:00 America\/Los_Angeles to 2026-08-06 15:00 America\/Los_Angeles, and reassigned it from Bob Lee to Ivan Interviewer, by Jane Smith/,
      ),
    ).toBeInTheDocument();
  });
});

describe("ApplicationDetailPage — ghost meeting cleanup", () => {
  // Dated far from any real "now" in both directions, so these never become
  // time bombs the way a fixture a week out would.
  const upcomingInterview = (stage = "behavioral") => ({
    ...INTERVIEW_FIXTURE,
    stage,
    startAt: "2099-08-05T21:00:00Z",
    endAt: "2099-08-05T21:45:00Z",
  });
  // makeDetail pins viewerTimezone to America/Los_Angeles, so 21:00Z reads as
  // 14:00 -- the copy below is in the READER's zone, not the booker's.
  const startedInterview = (stage = "behavioral") => ({
    ...INTERVIEW_FIXTURE,
    stage,
    startAt: "2000-08-05T21:00:00Z",
    endAt: "2000-08-05T21:45:00Z",
  });
  const CANCEL_BOX =
    /Cancel the Behavioral interview meeting scheduled for 2099-08-05 14:00 America\/Los_Angeles/;

  beforeEach(() => {
    authState.userId = OWNER_ID;
    // The ghost-meeting prompt is what's under test, not the soft
    // no-evaluation reminder that would otherwise intercept the advance.
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("behavioral", 1)],
    });
    api.changeApplicationStage.mockResolvedValue({ data: {} });
    api.setApplicationRound.mockResolvedValue({ data: {} });
  });

  const onBehavioral = (interview, currentRound = 1) =>
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "behavioral",
        currentRound,
        interview,
      }),
    });

  /** The base JOB fixture with behavioral opened up to several rounds. */
  const jobWithBehavioralRounds = (rounds) => ({
    ...JOB,
    pipelineConfig: {
      ...JOB.pipelineConfig,
      stages: JOB.pipelineConfig.stages.map((s) =>
        s.stage === "behavioral" ? { ...s, rounds } : s,
      ),
    },
  });

  it("asks before stranding an upcoming meeting, ticked by default", async () => {
    const user = userEvent.setup();
    onBehavioral(upcomingInterview());
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Tech" }));

    expect(screen.getByRole("checkbox", { name: CANCEL_BOX })).toBeChecked();
    expect(api.changeApplicationStage).not.toHaveBeenCalled();
  });

  it("cancels the meeting together with the stage advance", async () => {
    const user = userEvent.setup();
    onBehavioral(upcomingInterview());
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Tech" }));
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "tech",
        assigneeId: undefined,
        cancelInterview: true,
      }),
    );
  });

  it("keeps the meeting when the box is unticked", async () => {
    const user = userEvent.setup();
    onBehavioral(upcomingInterview());
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Tech" }));
    await user.click(screen.getByRole("checkbox", { name: CANCEL_BOX }));
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "tech",
        assigneeId: undefined,
        cancelInterview: false,
      }),
    );
  });

  it("never offers to cancel a meeting that has already started", async () => {
    // A finished interview is history, not a ghost -- cancelling it would mail
    // every attendee a cancellation for a meeting that already happened.
    const user = userEvent.setup();
    onBehavioral(startedInterview());
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Tech" }));

    // The tech target's assignee dialog opens, with no box to tick.
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));
    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "tech",
        assigneeId: undefined,
      }),
    );
  });

  it("offers no cancel box when no meeting is booked", async () => {
    const user = userEvent.setup();
    onBehavioral(null);
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Tech" }));

    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm advance" }));
    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "tech",
        assigneeId: undefined,
      }),
    );
  });

  it("offers the same box on reject", async () => {
    const user = userEvent.setup();
    onBehavioral(upcomingInterview());
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Reject" }));
    await user.click(
      screen.getByRole("combobox", { name: /rejection reason/i }),
    );
    await user.click(await screen.findByText("Insufficient experience"));
    expect(screen.getByRole("checkbox", { name: CANCEL_BOX })).toBeChecked();
    await user.click(screen.getByRole("button", { name: "Confirm reject" }));

    await waitFor(() =>
      expect(api.changeApplicationStage).toHaveBeenCalledWith("101", {
        toStage: "rejected",
        reason: "Insufficient experience",
        note: undefined,
        cancelInterview: true,
      }),
    );
  });

  it("offers the same box on a round advance", async () => {
    const user = userEvent.setup();
    api.getJob.mockResolvedValue({ data: jobWithBehavioralRounds(3) });
    onBehavioral(upcomingInterview());
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );
    expect(screen.getByRole("checkbox", { name: CANCEL_BOX })).toBeChecked();
    await user.click(
      screen.getByRole("button", { name: "Confirm advance session" }),
    );

    await waitFor(() =>
      expect(api.setApplicationRound).toHaveBeenCalledWith(
        "101",
        2,
        undefined,
        true,
      ),
    );
  });

  it("leaves a started meeting alone on a round advance too", async () => {
    const user = userEvent.setup();
    api.getJob.mockResolvedValue({ data: jobWithBehavioralRounds(3) });
    onBehavioral(startedInterview());
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Session 2" }),
    );
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Confirm advance session" }),
    );

    await waitFor(() =>
      expect(api.setApplicationRound).toHaveBeenCalledWith(
        "101",
        2,
        undefined,
        undefined,
      ),
    );
  });

  it("shows the assignee picker and the cancel box together when the target needs one", async () => {
    // Board review picks its evaluator at advance time, so that dialog must
    // carry both controls rather than one replacing the other. It is the one
    // remaining INTERVIEW_STAGES member whose assignee is still picked there,
    // and it has to be added to the pipeline to become tech's advance target.
    const user = userEvent.setup();
    api.getJob.mockResolvedValue({
      data: {
        ...JOB,
        pipelineConfig: {
          ...JOB.pipelineConfig,
          stages: [
            ...JOB.pipelineConfig.stages,
            { stage: "board_review", rounds: 1 },
          ],
        },
      },
    });
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({
        isOwner: true,
        stage: "tech",
        currentRound: 1,
        interview: upcomingInterview("tech"),
      }),
    });
    api.getEvaluationsForApplication.mockResolvedValue({
      data: [confirmedEval("tech", 1)],
    });
    renderPage();
    await waitLoaded();

    await user.click(
      screen.getByRole("button", { name: "Advance to Board review" }),
    );

    expect(screen.getByRole("radio", { name: /decide later/i })).toBeChecked();
    expect(
      screen.getByRole("checkbox", {
        name: /Cancel the Tech interview meeting scheduled for 2099-08-05 14:00 America\/Los_Angeles/,
      }),
    ).toBeChecked();
  });

  it("re-ticks the box for the next decision after one is dismissed", async () => {
    // The box is a per-decision choice, not a sticky preference: unticking it
    // and backing out must not silently carry that over.
    const user = userEvent.setup();
    onBehavioral(upcomingInterview());
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Advance to Tech" }));
    await user.click(screen.getByRole("checkbox", { name: CANCEL_BOX }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByRole("button", { name: "Advance to Tech" }));

    expect(screen.getByRole("checkbox", { name: CANCEL_BOX })).toBeChecked();
  });
});

describe("ApplicationDetailPage — block-request reads are deferred", () => {
  beforeEach(() => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true, assigneeId: ASSIGNEE_ID }),
    });
  });

  it("reads neither the pre-flight nor the reviewer list on page load", async () => {
    // Every owner loads this page; nobody should pay for two account-admin
    // queries unless they actually reach for the button.
    renderPage();
    await waitLoaded();

    expect(adminApi.getBlockPreflight).not.toHaveBeenCalled();
    expect(adminApi.getUserAdmins).not.toHaveBeenCalled();
  });

  it("still lets the request go out when the pre-flight cannot be read", async () => {
    // The reviewer sees the same pre-flight before they decide, so a failed
    // read here is a caveat, not a gate.
    const user = userEvent.setup();
    adminApi.getBlockPreflight.mockRejectedValue(new Error("boom"));
    adminApi.getUserAdmins.mockResolvedValue({
      data: [{ userId: 77, name: "Rita Reviewer" }],
    });
    adminApi.createBlockRequest.mockResolvedValue({
      data: { id: 3, reviewerId: 77, reviewerName: "Rita Reviewer" },
    });
    renderPage();
    await waitLoaded();

    await user.click(screen.getByRole("button", { name: "Request block" }));
    expect(
      await screen.findByText(/Couldn't read what this will affect/i),
    ).toBeInTheDocument();

    await user.selectOptions(await screen.findByLabelText("Reviewer"), "77");
    await user.type(screen.getByLabelText(/^Reason/), "spamming");
    await user.click(screen.getByRole("button", { name: "Send request" }));

    await waitFor(() =>
      expect(adminApi.createBlockRequest).toHaveBeenCalledWith(
        { userId: 5, reason: "spamming", reviewerId: 77 },
        "recruiting_application",
        101,
      ),
    );
  });
});

describe("ApplicationDetailPage — getting back to where you came from", () => {
  it("offers an owner a link back to their board, pointed at this job and applicant", async () => {
    authState.userId = OWNER_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: true }),
    });
    renderPage(101);
    await waitLoaded();

    // JOB.id is 1 and the fixture's application id is 101.
    expect(
      screen.getByRole("link", { name: "Applications Board" }),
    ).toHaveAttribute("href", "/recruiting/board?jobId=1&focus=101");
  });

  it("offers an evaluator a link back to My Interview Evaluations instead", async () => {
    authState.userId = ASSIGNEE_ID;
    api.getApplicationDetail.mockResolvedValue({
      data: makeDetail({ isOwner: false, assigneeId: ASSIGNEE_ID }),
    });
    renderEvaluatorPage(101);
    await waitLoaded();

    expect(
      screen.getByRole("link", { name: "My Interview Evaluations" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Applications Board" }),
    ).not.toBeInTheDocument();
  });
});
