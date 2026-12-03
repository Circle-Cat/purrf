import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

import MentorshipInfoBanner, {
  TRAINING_PATH,
} from "@/pages/PersonalDashboard/components/MentorshipInfoBanner";
import MentorshipRegistrationDialog from "@/pages/PersonalDashboard/components/MentorshipRegistrationDialog";

vi.mock(
  "@/pages/PersonalDashboard/components/MentorshipRegistrationDialog",
  () => ({
    default: vi.fn((props) => (
      <button data-testid={`mock-registration-dialog-${props.role}`}>
        {props.isLocked ? "View" : "Open"} {props.role}
      </button>
    )),
  }),
);

vi.mock("@/pages/PersonalDashboard/components/MatchingResultDialog", () => ({
  default: vi.fn((props) => (
    <div data-testid="mock-matching-dialog">
      {props.roundName} | {props.matchData?.currentStatus}
    </div>
  )),
}));

const TZ = "America/New_York";

// Shaped like GET /mentorship/rounds entries.
const REG_ROUND = {
  id: 42,
  name: "2027 Spring",
  timeline: {
    promotionStartAt: "2026-12-18T08:00:00Z",
    onboardingDeadlineAt: "2027-01-20T03:00:00Z", // Jan 19 in New York
    matchNotificationAt: "2027-02-13T03:30:00Z", // Feb 12 in New York
  },
};
const NEXT_ROUND = {
  id: 44,
  name: "2027 Summer",
  timeline: { promotionStartAt: "2027-04-18T07:00:00Z" },
};

const OPEN_NOW = "2027-01-05T15:00:00Z";

const baseProps = {
  isLoading: false,
  regRoundId: REG_ROUND.id,
  regRoundName: REG_ROUND.name,
  registration: { isRegistered: false, roundName: REG_ROUND.name },
  isRegistrationOpen: true,
  registrationDeadlineAt: REG_ROUND.timeline.onboardingDeadlineAt,
  isTrainingDone: false,
  trainingRoles: [{ role: "mentee", isDone: false }],
  roundSelectionData: { sortedRounds: [NEXT_ROUND, REG_ROUND] },
  userTimezone: TZ,
  registrationEntries: [
    {
      role: "mentee",
      deadlineAt: REG_ROUND.timeline.onboardingDeadlineAt,
      isOpen: true,
    },
  ],
  registeredRole: null,
  onSaveRegistration: vi.fn(),
  loadRegistrationForRole: vi.fn(),
  pastPartners: [],
  isPartnersLoading: false,
  onLoadPastPartners: vi.fn(),
  refreshRegistration: vi.fn(),
  matchResult: null,
  matchResultRoundName: "2027 Spring Matches",
  canViewMatch: false,
};

const registeredMentor = {
  registration: {
    isRegistered: true,
    roundName: REG_ROUND.name,
    roundPreferences: {
      participantRole: "mentor",
      goal: "Grow as a technical lead",
    },
  },
  registeredRole: "mentor",
  trainingRoles: [{ role: "mentor", isDone: false }],
  registrationEntries: [
    {
      role: "mentor",
      deadlineAt: REG_ROUND.timeline.onboardingDeadlineAt,
      isOpen: true,
    },
  ],
};

const renderBanner = (overrides = {}) =>
  render(
    <MemoryRouter>
      <MentorshipInfoBanner {...baseProps} {...overrides} />
    </MemoryRouter>,
  );

const nextBox = () => screen.getByTestId("mentorship-banner-next");
const queryNextBox = () => screen.queryByTestId("mentorship-banner-next");
const row = (key) => screen.getByTestId(`mentorship-row-${key}`);
const profileLine = () =>
  screen.queryByText(/check that your profile is up to date/);

describe("MentorshipInfoBanner", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(OPEN_NOW));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders nothing while its data is loading", () => {
    const { container } = renderBanner({ isLoading: true });

    expect(container).toBeEmptyDOMElement();
  });

  describe("no round open", () => {
    it("says when the next round opens, with no checklist, action or profile line", () => {
      renderBanner({
        regRoundId: null,
        regRoundName: "",
        registration: null,
        isRegistrationOpen: false,
        registrationEntries: [],
      });

      expect(screen.getByText("Mentorship")).toBeInTheDocument();
      expect(nextBox()).toHaveTextContent(
        "Next: registration for 2027 Summer opens Apr 18. We'll email you when it does.",
      );
      expect(screen.queryByRole("list")).not.toBeInTheDocument();
      expect(within(nextBox()).queryByRole("button")).not.toBeInTheDocument();
      expect(profileLine()).not.toBeInTheDocument();
    });
  });

  describe("registration open, not registered", () => {
    it("lists Register with its dialog and training with its link, and no box", () => {
      renderBanner();

      expect(screen.getByText("2027 Spring")).toBeInTheDocument();
      expect(
        screen.getByRole("list", { name: "Mentorship checklist" }),
      ).toBeInTheDocument();
      expect(row("register")).toHaveTextContent("Register for this round");
      expect(row("register")).toHaveTextContent("Register by Jan 19");
      expect(
        within(row("register")).getByTestId("mock-registration-dialog-mentee"),
      ).toBeInTheDocument();
      expect(
        screen.getAllByTestId("mock-registration-dialog-mentee"),
      ).toHaveLength(1);
      expect(row("training-mentee")).toHaveTextContent(
        "Complete the Mentee onboarding training",
      );
      expect(
        within(row("training-mentee")).getByRole("link", {
          name: "Go to training",
        }),
      ).toHaveAttribute("href", TRAINING_PATH);
      expect(TRAINING_PATH).toBe("/profile#training");
      expect(queryNextBox()).not.toBeInTheDocument();
      expect(profileLine()).toBeInTheDocument();
      expect(
        screen.getByRole("link", { name: "Update profile →" }),
      ).toHaveAttribute("href", "/profile");
    });

    it("offers one dialog per open role only", () => {
      renderBanner({
        registrationEntries: [
          { role: "mentor", deadlineAt: null, isOpen: false },
          {
            role: "mentee",
            deadlineAt: REG_ROUND.timeline.onboardingDeadlineAt,
            isOpen: true,
          },
        ],
      });

      expect(
        screen.queryByTestId("mock-registration-dialog-mentor"),
      ).not.toBeInTheDocument();
      expect(
        screen.getByTestId("mock-registration-dialog-mentee"),
      ).toBeInTheDocument();
    });

    it("turns the Register row amber and counts the days when the deadline is near", () => {
      vi.setSystemTime(new Date("2027-01-18T12:00:00Z"));

      renderBanner();

      expect(row("register")).toHaveTextContent(
        "Register by Jan 19 (in 1 day)",
      );
      expect(within(row("register")).getByText(/Register by/)).toHaveClass(
        "text-amber-800",
      );
      const [props] = MentorshipRegistrationDialog.mock.calls.at(-1);
      expect(props.triggerClassName).toMatch(/amber/);
      expect(queryNextBox()).not.toBeInTheDocument();
    });

    it("says each row's state to assistive tech", () => {
      renderBanner({ trainingRoles: [{ role: "mentee", isDone: true }] });

      expect(row("register")).toHaveAttribute("data-state", "todo");
      expect(within(row("register")).getByText("(to do)")).toBeInTheDocument();
      expect(
        within(row("training-mentee")).getByText("(done)"),
      ).toBeInTheDocument();
      expect(
        within(row("training-mentee")).queryByRole("link"),
      ).not.toBeInTheDocument();
    });

    it("lists a training row per admitted role, each with its own state", () => {
      renderBanner({
        trainingRoles: [
          { role: "mentor", isDone: true },
          { role: "mentee", isDone: false },
        ],
      });

      expect(row("training-mentor")).toHaveAttribute("data-state", "done");
      expect(row("training-mentee")).toHaveAttribute("data-state", "todo");
      expect(
        within(row("training-mentee")).getByRole("link", {
          name: "Go to training",
        }),
      ).toBeInTheDocument();
    });
  });

  describe("registration closed, not registered", () => {
    it("strikes Register, keeps training open, and shows no profile line", () => {
      vi.setSystemTime(new Date("2027-01-25T00:00:00Z"));

      renderBanner({
        isRegistrationOpen: false,
        registrationEntries: [
          {
            role: "mentee",
            deadlineAt: REG_ROUND.timeline.onboardingDeadlineAt,
            isOpen: false,
          },
        ],
      });

      expect(nextBox()).toHaveTextContent(
        "Registration for 2027 Spring has closed. You can register when the next round opens. We'll email you when it does.",
      );
      expect(nextBox()).toHaveAttribute("data-tone", "muted");
      expect(row("register")).toHaveAttribute("data-state", "missed");
      expect(row("register")).toHaveTextContent("Registration closed");
      expect(
        screen.queryByTestId("mock-registration-dialog-mentee"),
      ).not.toBeInTheDocument();
      expect(
        within(row("training-mentee")).getByRole("link", {
          name: "Go to training",
        }),
      ).toBeInTheDocument();
      expect(profileLine()).not.toBeInTheDocument();
    });
  });

  describe("registered, training not done", () => {
    it("ticks Register with its Update entry and dates the training row, with no box", () => {
      renderBanner(registeredMentor);

      expect(row("register")).toHaveTextContent("Registered");
      expect(
        within(row("register")).getByTestId("mock-registration-dialog-mentor"),
      ).toHaveTextContent("Open mentor");
      expect(row("training-mentor")).toHaveTextContent("Due Jan 19");
      expect(
        within(row("training-mentor")).getByRole("link", {
          name: "Go to training",
        }),
      ).toBeInTheDocument();
      expect(queryNextBox()).not.toBeInTheDocument();
      expect(screen.getByText("Grow as a technical lead")).toBeInTheDocument();
      expect(profileLine()).toBeInTheDocument();
    });

    it("warns in an amber box when training is due within 3 days", () => {
      vi.setSystemTime(new Date("2027-01-18T12:00:00Z"));

      renderBanner(registeredMentor);

      expect(row("training-mentor")).toHaveTextContent("Due Jan 19 (in 1 day)");
      expect(nextBox()).toHaveAttribute("data-tone", "amber");
      expect(nextBox()).toHaveTextContent(
        "Finish your training before matching, or you can't be matched this round.",
      );
    });

    it("leads with Overdue once the deadline has passed", () => {
      vi.setSystemTime(new Date("2027-01-25T00:00:00Z"));

      renderBanner({
        ...registeredMentor,
        isRegistrationOpen: false,
        registrationEntries: [
          {
            role: "mentor",
            deadlineAt: REG_ROUND.timeline.onboardingDeadlineAt,
            isOpen: false,
          },
        ],
      });

      expect(nextBox()).toHaveTextContent(
        "Overdue: your onboarding training was due Jan 19. Finish it before matches are made on Feb 12, or you can't be matched this round.",
      );
      expect(row("training-mentor")).toHaveTextContent("Was due Jan 19");
      expect(
        within(row("training-mentor")).getByRole("link", {
          name: "Go to training",
        }),
      ).toBeInTheDocument();
      expect(
        within(row("register")).getByText("View mentor"),
      ).toBeInTheDocument();
    });
  });

  describe("registered and trained", () => {
    it("says all set with the announcement date, with no action", () => {
      renderBanner({
        ...registeredMentor,
        isTrainingDone: true,
        trainingRoles: [{ role: "mentor", isDone: true }],
      });

      expect(nextBox()).toHaveTextContent(
        "You're all set. Matches are announced Feb 12.",
      );
      expect(within(nextBox()).queryByRole("link")).not.toBeInTheDocument();
      expect(screen.getAllByText("(done)")).toHaveLength(2);
      expect(profileLine()).toBeInTheDocument();
    });
  });

  describe("matches announced", () => {
    const announced = {
      ...registeredMentor,
      isTrainingDone: true,
      trainingRoles: [{ role: "mentor", isDone: true }],
      isRegistrationOpen: false,
      canViewMatch: true,
    };

    beforeEach(() => {
      vi.setSystemTime(new Date("2027-02-14T00:00:00Z"));
    });

    it("offers the matching result to a matched viewer, with no checklist", () => {
      renderBanner({
        ...announced,
        matchResult: { currentStatus: "matched", partners: [] },
      });

      expect(nextBox()).toHaveTextContent(
        "Next: see who you're matched with. Your meetings for this round are in Mentorship Participation below.",
      );
      expect(
        within(nextBox()).getByTestId("mock-matching-dialog"),
      ).toHaveTextContent("2027 Spring Matches | matched");
      expect(screen.queryByRole("list")).not.toBeInTheDocument();
      // The registration entry goes back to the header.
      expect(
        screen.getByTestId("mock-registration-dialog-mentor"),
      ).toBeInTheDocument();
      expect(nextBox()).not.toContainElement(
        screen.getByTestId("mock-registration-dialog-mentor"),
      );
      expect(profileLine()).not.toBeInTheDocument();
    });

    it("tells an unmatched viewer, with no action", () => {
      renderBanner({
        ...announced,
        matchResult: { currentStatus: "unmatched", partners: [] },
      });

      expect(nextBox()).toHaveTextContent(
        "You weren't matched this round. You may still be matched with someone this round if a partner is available. You can register again when the next round opens.",
      );
      expect(
        screen.queryByTestId("mock-matching-dialog"),
      ).not.toBeInTheDocument();
      expect(profileLine()).not.toBeInTheDocument();
    });

    it("drops the result link and the registration entry for a withdrawn viewer", () => {
      renderBanner({
        ...announced,
        matchResult: {
          currentStatus: "withdrawn",
          partners: [{ id: 7, isActive: false }],
        },
      });

      expect(nextBox()).toHaveTextContent(
        "You've withdrawn from 2027 Spring. You can register again when the next round opens.",
      );
      expect(
        screen.queryByTestId("mock-matching-dialog"),
      ).not.toBeInTheDocument();
      expect(
        screen.queryByTestId("mock-registration-dialog-mentor"),
      ).not.toBeInTheDocument();
    });

    it("keeps the registration entry but not the result link once a pairing ended", () => {
      renderBanner({
        ...announced,
        matchResult: {
          currentStatus: "matched",
          partners: [{ id: 7, isActive: false }],
        },
      });

      expect(nextBox()).toHaveTextContent(
        "Your pairing for 2027 Spring has ended.",
      );
      expect(
        screen.queryByTestId("mock-matching-dialog"),
      ).not.toBeInTheDocument();
      expect(
        screen.getByTestId("mock-registration-dialog-mentor"),
      ).toBeInTheDocument();
    });
  });

  describe("rejected before matches are announced", () => {
    it("says they are not taking part, with no training link, profile line or registration entry", () => {
      renderBanner({
        ...registeredMentor,
        matchResult: { currentStatus: "rejected", partners: [] },
      });

      expect(nextBox()).toHaveTextContent(
        "You aren't taking part in 2027 Spring. You can register again when the next round opens.",
      );
      expect(within(nextBox()).queryByRole("link")).not.toBeInTheDocument();
      expect(profileLine()).not.toBeInTheDocument();
      expect(
        screen.queryByTestId("mock-registration-dialog-mentor"),
      ).not.toBeInTheDocument();
    });
  });
});
