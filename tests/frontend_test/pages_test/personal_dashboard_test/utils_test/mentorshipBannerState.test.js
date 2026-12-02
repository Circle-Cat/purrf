import { describe, it, expect } from "vitest";

import {
  BannerAction,
  BannerKind,
  BannerTone,
  RowState,
  mentorshipBannerState,
} from "@/pages/PersonalDashboard/utils/mentorshipBannerState";

// The viewer's zone is behind UTC, so a date formatted in UTC by mistake
// lands on the wrong calendar day in every assertion below.
const TZ = "America/New_York";

const REG_ROUND = {
  id: 42,
  name: "2027 Spring",
  status: "active",
  timeline: {
    promotionStartAt: "2026-12-18T08:00:00Z",
    onboardingDeadlineAt: "2027-01-20T03:00:00Z", // Jan 19, 22:00 in New York
    matchNotificationAt: "2027-02-13T03:30:00Z", // Feb 12, 22:30 in New York
  },
};
const DEADLINE = REG_ROUND.timeline.onboardingDeadlineAt;

const PAST_ROUND = {
  id: 41,
  name: "2026 Fall",
  status: "completed",
  timeline: { promotionStartAt: "2026-08-18T07:00:00Z" },
};
// Marked upcoming but already promoted: status is not what picks the next round.
const UPCOMING_BY_STATUS_ONLY = {
  id: 43,
  name: "Upcoming By Status",
  status: "upcoming",
  timeline: { promotionStartAt: "2026-11-01T07:00:00Z" },
};
const LATER_ROUND = {
  id: 45,
  name: "2027 Fall",
  status: "upcoming",
  timeline: { promotionStartAt: "2027-08-18T07:00:00Z" },
};
const NEXT_ROUND = {
  id: 44,
  name: "2027 Summer",
  status: "upcoming",
  timeline: { promotionStartAt: "2027-04-18T07:00:00Z" },
};
const UNDATED_ROUND = {
  id: 46,
  name: "Undated",
  status: "upcoming",
  timeline: { promotionStartAt: null },
};
const ROUNDS = [
  LATER_ROUND,
  PAST_ROUND,
  UPCOMING_BY_STATUS_ONLY,
  REG_ROUND,
  UNDATED_ROUND,
  NEXT_ROUND,
];

const OPEN_NOW = new Date("2027-01-05T15:00:00Z");

// One mentee course unless a test says otherwise, done exactly when
// isTrainingDone says so -- the page derives the two together.
const build = (overrides = {}) =>
  mentorshipBannerState({
    trainingRoles: [
      { role: "mentee", isDone: Boolean(overrides.isTrainingDone) },
    ],
    now: OPEN_NOW,
    timezone: TZ,
    regRoundId: REG_ROUND.id,
    regRoundName: REG_ROUND.name,
    regTimeline: REG_ROUND.timeline,
    isRegistrationOpen: true,
    registrationDeadlineAt: DEADLINE,
    isRegistered: false,
    isTrainingDone: false,
    canViewMatch: false,
    matchStatus: null,
    rounds: ROUNDS,
    ...overrides,
  });

const rowsOf = (state) =>
  state.rows?.map((r) => [r.key, r.state, r.hint, r.tone]);

describe("mentorshipBannerState", () => {
  describe("no round open", () => {
    it("names the earliest round whose promotion is still ahead", () => {
      const state = build({ regRoundId: null, regRoundName: "" });

      expect(state.kind).toBe(BannerKind.NO_ROUND);
      expect(state.title).toBe("Mentorship");
      expect(state.rows).toBeNull();
      expect(state.lead).toBe("Next:");
      expect(state.next).toBe(
        "registration for 2027 Summer opens Apr 18. We'll email you when it does.",
      );
      expect(state.action).toBeNull();
      expect(state.showProfileLine).toBe(false);
    });

    it("ignores rounds that are upcoming by status but already promoted", () => {
      const state = build({
        regRoundId: null,
        rounds: [PAST_ROUND, UPCOMING_BY_STATUS_ONLY, UNDATED_ROUND],
      });

      expect(state.next).toBe(
        "register when the next round opens. We'll email you when it does.",
      );
    });

    it("says only that one will open when no round is scheduled", () => {
      const state = build({ regRoundId: null, rounds: [] });

      expect(state.kind).toBe(BannerKind.NO_ROUND);
      expect(state.next).toBe(
        "register when the next round opens. We'll email you when it does.",
      );
    });

    it("treats a registered round whose cycle is over as no round open", () => {
      const state = build({
        now: new Date("2027-03-20T00:00:00Z"),
        isRegistrationOpen: false,
        isRegistered: true,
        isTrainingDone: true,
        canViewMatch: false,
        matchStatus: "matched",
      });

      expect(state.kind).toBe(BannerKind.NO_ROUND);
      expect(state.title).toBe("Mentorship");
      expect(state.next).toMatch(/2027 Summer opens Apr 18/);
    });

    it("treats an unregistered viewer as no round open once matches are announced", () => {
      const state = build({
        now: new Date("2027-02-14T00:00:00Z"),
        isRegistrationOpen: false,
        canViewMatch: true,
      });

      expect(state.kind).toBe(BannerKind.NO_ROUND);
    });

    it("treats an unregistered viewer as no round open once the announcement date passes", () => {
      const state = build({
        now: new Date("2027-02-13T03:30:00Z"),
        isRegistrationOpen: false,
      });

      expect(state.kind).toBe(BannerKind.NO_ROUND);
    });
  });

  describe("registration open, not registered", () => {
    it("lists Register by the deadline in the viewer's zone, with no box", () => {
      const state = build();

      expect(state.kind).toBe(BannerKind.REGISTER);
      expect(state.title).toBe("2027 Spring");
      expect(state.tone).toBe(BannerTone.NORMAL);
      expect(state.next).toBeNull();
      expect(state.action).toBeNull();
      expect(state.showProfileLine).toBe(true);
      // Training has no due date until a registration stamps one.
      expect(rowsOf(state)).toEqual([
        ["register", RowState.TODO, "Register by Jan 19", BannerTone.NORMAL],
        ["training-mentee", RowState.TODO, null, BannerTone.NORMAL],
      ]);
      expect(state.rows[1].label).toBe(
        "Complete the Mentee onboarding training",
      );
    });

    it("is not amber with exactly 3 days left", () => {
      const state = build({ now: new Date("2027-01-17T03:00:00Z") });

      expect(state.tone).toBe(BannerTone.NORMAL);
      expect(state.rows[0].hint).toBe("Register by Jan 19");
    });

    it("turns the Register row amber with under 3 days left and counts calendar days", () => {
      const state = build({ now: new Date("2027-01-17T03:01:00Z") });

      expect(state.tone).toBe(BannerTone.AMBER);
      expect(state.rows[0].hint).toBe("Register by Jan 19 (in 3 days)");
      expect(state.rows[0].tone).toBe(BannerTone.AMBER);
      expect(state.next).toBeNull();
    });

    it("says in 1 day the day before", () => {
      const state = build({ now: new Date("2027-01-19T02:00:00Z") });

      expect(state.rows[0].hint).toBe("Register by Jan 19 (in 1 day)");
    });

    it("says today on the deadline's own day in the viewer's zone", () => {
      // Still Jan 19 in New York though already Jan 19 15:00 UTC.
      const state = build({ now: new Date("2027-01-19T15:00:00Z") });

      expect(state.tone).toBe(BannerTone.AMBER);
      expect(state.rows[0].hint).toBe("Register by Jan 19 (today)");
    });

    it("ticks training done before registering", () => {
      const state = build({ isTrainingDone: true });

      expect(rowsOf(state)).toEqual([
        ["register", RowState.TODO, "Register by Jan 19", BannerTone.NORMAL],
        ["training-mentee", RowState.DONE, "Done", BannerTone.NORMAL],
      ]);
      expect(state.next).toBeNull();
    });

    it("lists one training row per admitted role, each ticked on its own", () => {
      const state = build({
        trainingRoles: [
          { role: "mentor", isDone: true },
          { role: "mentee", isDone: false },
        ],
      });

      expect(rowsOf(state)).toEqual([
        ["register", RowState.TODO, "Register by Jan 19", BannerTone.NORMAL],
        ["training-mentor", RowState.DONE, "Done", BannerTone.NORMAL],
        ["training-mentee", RowState.TODO, null, BannerTone.NORMAL],
      ]);
      expect(state.rows[1].label).toBe(
        "Complete the Mentor onboarding training",
      );
    });

    it("falls back to the round's onboarding deadline", () => {
      const state = build({ registrationDeadlineAt: null });

      expect(state.rows[0].hint).toBe("Register by Jan 19");
    });
  });

  describe("registration closed, not registered", () => {
    it("strikes Register and keeps training open", () => {
      const state = build({
        now: new Date("2027-01-25T00:00:00Z"),
        isRegistrationOpen: false,
      });

      expect(state.kind).toBe(BannerKind.REGISTRATION_CLOSED);
      expect(state.tone).toBe(BannerTone.MUTED);
      expect(state.lead).toBeNull();
      expect(state.next).toBe(
        "Registration for 2027 Spring has closed. You can register when the next round opens. We'll email you when it does.",
      );
      expect(state.action).toBeNull();
      expect(state.showProfileLine).toBe(false);
      // A finished course still counts next round, so training keeps its
      // row, with no due date.
      expect(rowsOf(state)).toEqual([
        ["register", RowState.MISSED, "Registration closed", BannerTone.MUTED],
        ["training-mentee", RowState.TODO, null, BannerTone.NORMAL],
      ]);
    });
  });

  describe("registered, training not done", () => {
    const registered = { isRegistered: true };

    it("puts the due date on the training row, with no box", () => {
      const state = build(registered);

      expect(state.kind).toBe(BannerKind.TRAINING);
      expect(state.tone).toBe(BannerTone.NORMAL);
      expect(state.next).toBeNull();
      expect(state.action).toBeNull();
      expect(state.showProfileLine).toBe(true);
      expect(rowsOf(state)).toEqual([
        ["register", RowState.DONE, "Registered", BannerTone.NORMAL],
        ["training-mentee", RowState.TODO, "Due Jan 19", BannerTone.NORMAL],
      ]);
    });

    it("turns amber within 3 days and warns in the box", () => {
      const state = build({
        ...registered,
        now: new Date("2027-01-18T12:00:00Z"),
      });

      expect(state.tone).toBe(BannerTone.AMBER);
      expect(state.rows[1].hint).toBe("Due Jan 19 (in 1 day)");
      expect(state.rows[1].tone).toBe(BannerTone.AMBER);
      expect(state.lead).toBeNull();
      expect(state.next).toBe(
        "Finish your training before matching, or you can't be matched this round.",
      );
    });

    it("stays on training once registration has closed", () => {
      const state = build({
        ...registered,
        isRegistrationOpen: false,
        now: new Date("2027-01-19T15:00:00Z"),
      });

      expect(state.kind).toBe(BannerKind.TRAINING);
      expect(state.rows[1].hint).toBe("Due Jan 19 (today)");
    });

    it("is overdue after the deadline and names the matching date", () => {
      const state = build({
        ...registered,
        isRegistrationOpen: false,
        now: new Date("2027-01-20T03:00:00Z"),
      });

      expect(state.kind).toBe(BannerKind.TRAINING_OVERDUE);
      expect(state.tone).toBe(BannerTone.AMBER);
      expect(state.lead).toBe("Overdue:");
      expect(state.next).toBe(
        "your onboarding training was due Jan 19. Finish it before matches are made on Feb 12, or you can't be matched this round.",
      );
      expect(state.action).toBeNull();
      expect(state.showProfileLine).toBe(true);
      expect(rowsOf(state)[1]).toEqual([
        "training-mentee",
        RowState.TODO,
        "Was due Jan 19",
        BannerTone.AMBER,
      ]);
    });

    it("is overdue without a matching date when the round has none", () => {
      const state = build({
        ...registered,
        isRegistrationOpen: false,
        now: new Date("2027-01-25T00:00:00Z"),
        regTimeline: { ...REG_ROUND.timeline, matchNotificationAt: null },
      });

      expect(state.next).toBe(
        "your onboarding training was due Jan 19. Finish it before matches are made, or you can't be matched this round.",
      );
    });
  });

  describe("registered and trained, before matches", () => {
    it("says all set and names the announcement date", () => {
      const state = build({ isRegistered: true, isTrainingDone: true });

      expect(state.kind).toBe(BannerKind.AWAITING_MATCHES);
      expect(state.tone).toBe(BannerTone.NORMAL);
      expect(state.lead).toBeNull();
      expect(state.next).toBe("You're all set. Matches are announced Feb 12.");
      expect(state.action).toBeNull();
      expect(state.showProfileLine).toBe(true);
      expect(rowsOf(state)).toEqual([
        ["register", RowState.DONE, "Registered", BannerTone.NORMAL],
        ["training-mentee", RowState.DONE, "Done", BannerTone.NORMAL],
      ]);
    });

    it("says soon when the round has no announcement date", () => {
      const state = build({
        isRegistered: true,
        isTrainingDone: true,
        regTimeline: { ...REG_ROUND.timeline, matchNotificationAt: null },
      });

      expect(state.next).toBe(
        "You're all set. Matches will be announced soon.",
      );
    });
  });

  describe("matches announced, registered", () => {
    const announced = {
      now: new Date("2027-02-14T00:00:00Z"),
      isRegistrationOpen: false,
      isRegistered: true,
      isTrainingDone: true,
      canViewMatch: true,
    };

    it("points a matched viewer at the result with no checklist", () => {
      const state = build({ ...announced, matchStatus: "matched" });

      expect(state.kind).toBe(BannerKind.MATCHED);
      expect(state.rows).toBeNull();
      expect(state.next).toBe(
        "see who you're matched with. Your meetings for this round are in Mentorship Participation below.",
      );
      expect(state.action).toBe(BannerAction.MATCH_RESULT);
      expect(state.showProfileLine).toBe(false);
    });

    it("tells an unmatched viewer, greyed and without an action", () => {
      const state = build({ ...announced, matchStatus: "unmatched" });

      expect(state.kind).toBe(BannerKind.UNMATCHED);
      expect(state.rows).toBeNull();
      expect(state.tone).toBe(BannerTone.MUTED);
      expect(state.lead).toBeNull();
      expect(state.next).toBe(
        "You weren't matched this round. You may still be matched with someone this round if a partner is available. You can register again when the next round opens.",
      );
      expect(state.action).toBeNull();
      expect(state.showProfileLine).toBe(false);
    });

    // Partners as the match result reports them: a pairing has ended when
    // its partner is explicitly inactive.
    const LIVE = { id: 7, isActive: true };
    const ENDED = { id: 8, isActive: false };
    const ENDED_TOO = { id: 9, isActive: false };

    /** Asserts the shape every finished status shares. */
    const expectFinished = (state) => {
      expect(state.rows).toBeNull();
      expect(state.tone).toBe(BannerTone.MUTED);
      expect(state.lead).toBeNull();
      expect(state.action).toBeNull();
      expect(state.showProfileLine).toBe(false);
    };

    it("keeps a matched viewer on the result while any pairing is live", () => {
      const state = build({
        ...announced,
        matchStatus: "matched",
        partners: [ENDED, LIVE],
      });

      expect(state.kind).toBe(BannerKind.MATCHED);
      expect(state.action).toBe(BannerAction.MATCH_RESULT);
    });

    it("keeps a matched viewer on the result when partner activity is unknown", () => {
      const state = build({
        ...announced,
        matchStatus: "matched",
        partners: [{ id: 7, isActive: null }],
      });

      expect(state.kind).toBe(BannerKind.MATCHED);
    });

    it("says a matched viewer's pairing ended once every pairing has, with no result link", () => {
      const state = build({
        ...announced,
        matchStatus: "matched",
        partners: [ENDED, ENDED_TOO],
      });

      expect(state.kind).toBe(BannerKind.PAIRING_ENDED);
      expectFinished(state);
      expect(state.next).toBe(
        "Your pairing for 2027 Spring has ended. You can register again when the next round opens.",
      );
      expect(state.showRegistrationEntry).toBe(true);
    });

    it("says an unmatched viewer who was paired had their pairing end, not that they went unmatched", () => {
      const state = build({
        ...announced,
        matchStatus: "unmatched",
        partners: [ENDED],
      });

      expect(state.kind).toBe(BannerKind.PAIRING_ENDED);
      expectFinished(state);
      expect(state.next).toBe(
        "Your pairing for 2027 Spring has ended. You may be matched with someone new this round if a partner is available. Otherwise, you can register again when the next round opens.",
      );
      expect(state.showRegistrationEntry).toBe(true);
    });

    it("tells a rejected viewer who was never paired they are not taking part", () => {
      const state = build({ ...announced, matchStatus: "rejected" });

      expect(state.kind).toBe(BannerKind.NOT_TAKING_PART);
      expectFinished(state);
      expect(state.next).toBe(
        "You aren't taking part in 2027 Spring. You can register again when the next round opens.",
      );
      expect(state.showRegistrationEntry).toBe(false);
    });

    it("tells a rejected viewer who was paired that their participation ended", () => {
      const state = build({
        ...announced,
        matchStatus: "rejected",
        partners: [ENDED],
      });

      expect(state.kind).toBe(BannerKind.PARTICIPATION_ENDED);
      expectFinished(state);
      expect(state.next).toBe(
        "Your participation in 2027 Spring has ended. You can register again when the next round opens.",
      );
      expect(state.showRegistrationEntry).toBe(false);
    });

    it("tells a withdrawn viewer so, with no result link even after a pairing", () => {
      const state = build({
        ...announced,
        matchStatus: "withdrawn",
        partners: [ENDED],
      });

      expect(state.kind).toBe(BannerKind.WITHDRAWN);
      expectFinished(state);
      expect(state.next).toBe(
        "You've withdrawn from 2027 Spring. You can register again when the next round opens.",
      );
      expect(state.showRegistrationEntry).toBe(false);
    });

    it.each(["pending", "unknown", null])(
      "says a %s result is not ready rather than coming soon",
      (matchStatus) => {
        const state = build({ ...announced, matchStatus });

        expect(state.kind).toBe(BannerKind.RESULT_NOT_READY);
        expectFinished(state);
        expect(state.next).toBe(
          "Your match result for 2027 Spring isn't ready yet. Contact the mentorship team if you have questions.",
        );
        expect(state.showRegistrationEntry).toBe(true);
      },
    );

    it("says unfinished training kept a still-pending viewer out of matching", () => {
      const state = build({
        ...announced,
        matchStatus: "pending",
        isTrainingDone: false,
      });

      expect(state.kind).toBe(BannerKind.TRAINING_MISSED);
      expectFinished(state);
      expect(state.next).toBe(
        "You weren't matched in 2027 Spring because your onboarding training wasn't finished before matching. You can register again when the next round opens.",
      );
      expect(state.showRegistrationEntry).toBe(true);
    });
  });

  describe("left the round before matches are announced", () => {
    it("tells a rejected viewer they are not taking part instead of asking for training", () => {
      const state = build({ isRegistered: true, matchStatus: "rejected" });

      expect(state.kind).toBe(BannerKind.NOT_TAKING_PART);
      expect(state.rows).toBeNull();
      expect(state.action).toBeNull();
      expect(state.showProfileLine).toBe(false);
      expect(state.showRegistrationEntry).toBe(false);
    });

    it("tells a withdrawn viewer so instead of naming the announcement date", () => {
      const state = build({
        isRegistered: true,
        isTrainingDone: true,
        isRegistrationOpen: false,
        matchStatus: "withdrawn",
      });

      expect(state.kind).toBe(BannerKind.WITHDRAWN);
      expect(state.next).toBe(
        "You've withdrawn from 2027 Spring. You can register again when the next round opens.",
      );
      expect(state.showRegistrationEntry).toBe(false);
    });

    it("moves on to the next round once the round is over, whatever the status", () => {
      const state = build({
        now: new Date("2027-02-14T00:00:00Z"),
        isRegistrationOpen: false,
        isRegistered: true,
        matchStatus: "withdrawn",
      });

      expect(state.kind).toBe(BannerKind.NO_ROUND);
    });
  });

  it("does not show a round whose registration has not started", () => {
    const state = build({
      now: new Date("2026-12-01T00:00:00Z"),
      isRegistrationOpen: false,
    });

    expect(state.kind).toBe(BannerKind.NO_ROUND);
    expect(state.next).toBe(
      "registration for 2027 Spring opens Dec 18. We'll email you when it does.",
    );
  });
});
