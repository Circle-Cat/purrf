import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import InterviewMeetingDialog from "@/pages/Recruiting/applications/InterviewMeetingDialog";

// Mock TimezoneSelector to simplify option interaction in JSDOM, following
// the established convention (see MeetingManagementDialog.test.jsx). The
// real TimezoneSelector's onChange receives a react-select option object
// ({value, label}); this mock reproduces that shape rather than passing the
// raw string, so a test that reads `onChange`'s first argument as a string
// instead of unwrapping `.value` would fail here.
vi.mock("@/components/common/TimezoneSelector", () => ({
  default: ({ value, onChange }) => (
    <select
      data-testid="timezone-selector"
      value={value}
      onChange={(e) => onChange({ value: e.target.value })}
    >
      <option value="America/Los_Angeles">
        Pacific Time (US &amp; Canada)
      </option>
      <option value="America/New_York">Eastern Time (US &amp; Canada)</option>
      <option value="Asia/Taipei">Taipei</option>
    </select>
  ),
}));

const POOL = [
  { userId: 10, name: "Eve Evaluator", email: "eve@example.com" },
  { userId: 11, name: "Ivan Interviewer", email: "ivan@example.com" },
];

const VIEWER_TZ = "America/Los_Angeles";

const INTERVIEW = {
  interviewId: 7,
  stage: "behavioral",
  round: 1,
  startAt: "2026-08-05T21:00:00Z",
  endAt: "2026-08-05T21:45:00Z",
  meetLink: "https://meet.google.com/abc-defg-hij",
  assigneeId: 10,
  assigneeName: "Eve Evaluator",
  scheduledByName: "Jane Smith",
};

const renderDialog = (props = {}) => {
  const onSubmit = vi.fn();
  const onOpenChange = vi.fn();
  const utils = render(
    <InterviewMeetingDialog
      open
      onOpenChange={onOpenChange}
      mode="schedule"
      interview={null}
      assigneeId={null}
      interviewPool={POOL}
      viewerTimezone={VIEWER_TZ}
      onSubmit={onSubmit}
      submitting={false}
      {...props}
    />,
  );
  return { ...utils, onSubmit, onOpenChange };
};

const pickStart = (date, time) => {
  fireEvent.change(screen.getByLabelText("Date"), { target: { value: date } });
  fireEvent.change(screen.getByLabelText("Start time"), {
    target: { value: time },
  });
};

const PAST_MESSAGE = "Choose a start time in the future.";

describe("InterviewMeetingDialog", () => {
  // 20:30 on Aug 1 in Los Angeles, already Aug 2 in Taipei.
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-08-02T03:30:00Z"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("offers no day before today in the chosen timezone", () => {
    renderDialog({ assigneeId: 10 });
    expect(screen.getByLabelText("Date")).toHaveAttribute("min", "2026-08-01");
    fireEvent.change(screen.getByTestId("timezone-selector"), {
      target: { value: "Asia/Taipei" },
    });
    expect(screen.getByLabelText("Date")).toHaveAttribute("min", "2026-08-02");
  });

  it("blocks a start time that has passed in the chosen timezone", () => {
    renderDialog({ assigneeId: 10 });
    const schedule = screen.getByRole("button", { name: "Schedule" });

    pickStart("2025-08-05", "14:00");
    expect(schedule).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(PAST_MESSAGE);

    pickStart("2026-08-01", "20:30");
    expect(schedule).toBeDisabled();

    pickStart("2026-08-01", "20:31");
    expect(schedule).toBeEnabled();
    expect(screen.queryByRole("alert")).toBeNull();

    fireEvent.change(screen.getByTestId("timezone-selector"), {
      target: { value: "Asia/Taipei" },
    });
    expect(schedule).toBeDisabled();
  });

  it("says a day has passed before a time is chosen", () => {
    renderDialog({ assigneeId: 10 });
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.change(screen.getByLabelText("Date"), {
      target: { value: "2026-07-31" },
    });
    expect(screen.getByRole("alert")).toHaveTextContent(PAST_MESSAGE);
  });

  it("lets a past meeting keep its start but not move to another past time", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderDialog({
      mode: "edit",
      assigneeId: 10,
      interview: {
        ...INTERVIEW,
        startAt: "2026-07-20T21:00:00Z",
        endAt: "2026-07-20T21:45:00Z",
      },
    });
    const save = screen.getByRole("button", { name: "Save changes" });
    expect(screen.queryByRole("alert")).toBeNull();
    await user.click(save);
    expect(onSubmit).toHaveBeenCalledTimes(1);

    pickStart("2026-07-21", "14:00");
    expect(save).toBeDisabled();

    pickStart("2026-08-05", "14:00");
    expect(save).toBeEnabled();
  });

  it("defaults to 45 minutes and the viewer's own zone", () => {
    renderDialog();
    expect(
      screen.getByRole("combobox", { name: "Duration" }),
    ).toHaveTextContent("45 minutes");
    expect(screen.getByTestId("timezone-selector")).toHaveValue(
      "America/Los_Angeles",
    );
  });

  it("emits the IANA key the shared selector hands back, not its label", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderDialog({ assigneeId: 10 });
    fireEvent.change(screen.getByTestId("timezone-selector"), {
      target: { value: "America/New_York" },
    });
    fireEvent.change(screen.getByLabelText("Date"), {
      target: { value: "2026-08-05" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "14:00" },
    });
    await user.click(screen.getByRole("button", { name: "Schedule" }));
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ timezone: "America/New_York" }),
    );
  });

  it("names the round's assignee from the pool, with no picker", () => {
    renderDialog({ assigneeId: 11 });
    expect(
      screen.getByText("Interviewer: Ivan Interviewer"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Interviewer" })).toBeNull();
  });

  it("names an assignee outside the pool as User <id>", () => {
    renderDialog({ assigneeId: 99 });
    expect(screen.getByText("Interviewer: User 99")).toBeInTheDocument();
  });

  it("names the interviewer once in edit mode, in the attendee notice", () => {
    renderDialog({
      mode: "edit",
      interview: { ...INTERVIEW, assigneeId: 10, assigneeName: "Olga Booked" },
      assigneeId: 10,
    });
    expect(screen.getAllByText(/^Interviewer: /)).toHaveLength(1);
    expect(screen.getByText("Interviewer: Olga Booked")).toBeInTheDocument();
  });

  it("says nobody is assigned and never enables submit without an assignee", () => {
    renderDialog({ assigneeId: null });
    expect(
      screen.getByText("Interviewer: Nobody assigned"),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Date"), {
      target: { value: "2026-08-05" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "14:00" },
    });
    expect(screen.getByRole("button", { name: "Schedule" })).toBeDisabled();
  });

  it("keeps submit disabled until date and time are filled", () => {
    renderDialog({ assigneeId: 10 });
    expect(screen.getByRole("button", { name: "Schedule" })).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Date"), {
      target: { value: "2026-08-05" },
    });
    expect(screen.getByRole("button", { name: "Schedule" })).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "14:00" },
    });
    expect(screen.getByRole("button", { name: "Schedule" })).toBeEnabled();
  });

  it("submits wall-clock fields and the round's assignee, not a UTC instant", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderDialog({ assigneeId: 11 });
    fireEvent.change(screen.getByLabelText("Date"), {
      target: { value: "2026-08-05" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "14:00" },
    });
    await user.click(screen.getByRole("button", { name: "Schedule" }));
    expect(onSubmit).toHaveBeenCalledWith({
      assigneeId: 11,
      date: "2026-08-05",
      startTime: "14:00",
      durationMinutes: 45,
      timezone: VIEWER_TZ,
    });
  });

  it("prefills the slot in the viewer's zone when they are elsewhere", () => {
    // 21:00Z is 05:00 the next day in Taipei. Nothing stores the zone the
    // meeting was booked in, so an editor sees it in their own terms -- the
    // same ones the card just showed them.
    renderDialog({
      mode: "edit",
      interview: INTERVIEW,
      assigneeId: null,
      viewerTimezone: "Asia/Taipei",
    });
    expect(screen.getByLabelText("Date")).toHaveValue("2026-08-06");
    expect(screen.getByLabelText("Start time")).toHaveValue("05:00");
    expect(screen.getByTestId("timezone-selector")).toHaveValue("Asia/Taipei");
  });

  it("prefills every time field from the existing booking in edit mode", () => {
    renderDialog({
      mode: "edit",
      interview: INTERVIEW,
      assigneeId: 10,
    });
    expect(screen.getByLabelText("Date")).toHaveValue("2026-08-05");
    expect(screen.getByLabelText("Start time")).toHaveValue("14:00");
    expect(
      screen.getByRole("combobox", { name: "Duration" }),
    ).toHaveTextContent("45 minutes");
    expect(screen.getByTestId("timezone-selector")).toHaveValue(
      "America/Los_Angeles",
    );
    expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled();
  });

  it("falls back to a selectable duration when the booked length is not offered", () => {
    // A 25-minute interview is not one of the offered durations. Before
    // durationFromRange was wired in, 25 went straight into the Select, which
    // renders an empty trigger because no item matches.
    renderDialog({
      mode: "edit",
      interview: {
        ...INTERVIEW,
        startAt: "2026-08-05T21:00:00Z",
        endAt: "2026-08-05T21:25:00Z",
      },
    });
    expect(
      screen.getByRole("combobox", { name: "Duration" }),
    ).toHaveTextContent("45 minutes");
  });

  it("warns that attendees will be notified in edit mode", () => {
    renderDialog({ mode: "edit", interview: INTERVIEW });
    expect(screen.getByText(/attendees will be notified/i)).toBeInTheDocument();
  });

  it("lists the invitees and names the organizer", () => {
    renderDialog({
      mode: "edit",
      interview: INTERVIEW,
      candidateName: "Alice Smith",
    });
    expect(screen.getByText("Candidate: Alice Smith")).toBeInTheDocument();
    expect(screen.getByText("Interviewer: Eve Evaluator")).toBeInTheDocument();
    expect(screen.getByText("Organizer: Jane Smith")).toBeInTheDocument();
  });

  it("titles itself Schedule interview meeting / Edit interview meeting per mode", () => {
    const { rerender } = render(
      <InterviewMeetingDialog
        open
        onOpenChange={vi.fn()}
        mode="schedule"
        interview={null}
        assigneeId={null}
        interviewPool={POOL}
        onSubmit={vi.fn()}
      />,
    );
    expect(screen.getByText("Schedule interview meeting")).toBeInTheDocument();
    rerender(
      <InterviewMeetingDialog
        open
        onOpenChange={vi.fn()}
        mode="edit"
        interview={INTERVIEW}
        assigneeId={null}
        interviewPool={POOL}
        onSubmit={vi.fn()}
      />,
    );
    expect(screen.getByText("Edit interview meeting")).toBeInTheDocument();
  });
});
