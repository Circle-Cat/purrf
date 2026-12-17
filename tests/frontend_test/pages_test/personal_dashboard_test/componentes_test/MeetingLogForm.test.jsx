import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import MeetingLogForm from "@/pages/PersonalDashboard/components/MeetingLogForm";
import { postMyMentorshipMeetingLog } from "@/api/mentorshipApi";

vi.mock("@/api/mentorshipApi", () => ({
  postMyMentorshipMeetingLog: vi.fn(),
}));

vi.mock("@/components/ui/select", () => ({
  Select: ({ value, onValueChange, children }) => (
    <select value={value} onChange={(e) => onValueChange(e.target.value)}>
      {children}
    </select>
  ),
  SelectTrigger: () => null,
  SelectValue: () => null,
  SelectContent: ({ children }) => children,
  SelectItem: ({ value, children }) => (
    <option value={value}>{children}</option>
  ),
}));

// The calendar and its popover stand in as buttons, so a test can move the form
// between today and yesterday without driving the real day picker. The real one
// reports no date when the selected day is clicked again.
vi.mock("@/components/ui/popover", () => ({
  Popover: ({ children }) => children,
  PopoverTrigger: () => null,
  PopoverContent: ({ children }) => children,
}));

vi.mock("@/components/ui/calendar", () => ({
  Calendar: ({ onSelect }) => (
    <div>
      <button onClick={() => onSelect(new Date(2026, 2, 9))}>
        pick-yesterday
      </button>
      <button onClick={() => onSelect(new Date(2026, 2, 10))}>
        pick-today
      </button>
      <button onClick={() => onSelect(undefined)}>pick-selected-again</button>
    </div>
  ),
}));

// 15:00 on 2026-03-10 in Asia/Shanghai.
const NOW = new Date("2026-03-10T07:00:00Z");

const defaultProps = {
  roundId: "1",
  partnerId: 7,
  userTimezone: "Asia/Shanghai",
  onSuccess: vi.fn(),
};

// combobox[0] = timezone, combobox[1] = Start Time, combobox[2] = End Time
function selectTimes(startTime, endTime) {
  const comboboxes = screen.getAllByRole("combobox");
  fireEvent.change(comboboxes[1], { target: { value: startTime } });
  fireEvent.change(comboboxes[2], { target: { value: endTime } });
  return comboboxes;
}

describe("MeetingLogForm", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("should render all form fields", () => {
    render(<MeetingLogForm {...defaultProps} />);
    expect(screen.getByText("Timezone")).toBeInTheDocument();
    expect(screen.getByText("Date")).toBeInTheDocument();
    expect(screen.getByText("Start Time")).toBeInTheDocument();
    expect(screen.getByText("End Time")).toBeInTheDocument();
  });

  it("should call postMyMentorshipMeetingLog with the correct payload on submit", async () => {
    postMyMentorshipMeetingLog.mockResolvedValue({});
    const onSuccess = vi.fn();

    render(
      <MeetingLogForm {...defaultProps} roundId="42" onSuccess={onSuccess} />,
    );

    selectTimes("10:00", "11:00");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(postMyMentorshipMeetingLog).toHaveBeenCalledWith(
        expect.objectContaining({
          roundId: 42,
          partnerId: 7,
          startDatetime: expect.stringContaining("T"),
          endDatetime: expect.stringContaining("T"),
          isCompleted: true,
        }),
      );
    });

    expect(onSuccess).toHaveBeenCalled();
  });

  it("should carry an overnight meeting's end into the next day", async () => {
    // 23:00 to 01:00 is a two-hour meeting that crosses midnight, not a
    // twenty-two-hour one running backwards.
    postMyMentorshipMeetingLog.mockResolvedValue({});

    render(<MeetingLogForm {...defaultProps} />);

    fireEvent.click(screen.getByText("pick-yesterday"));
    selectTimes("23:00", "01:00");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(postMyMentorshipMeetingLog).toHaveBeenCalled();
    });

    const { startDatetime, endDatetime } =
      postMyMentorshipMeetingLog.mock.calls[0][0];
    expect(new Date(endDatetime) - new Date(startDatetime)).toBe(
      2 * 60 * 60 * 1000,
    );
  });

  it("should keep a same-day meeting's end on the same day", async () => {
    postMyMentorshipMeetingLog.mockResolvedValue({});

    render(<MeetingLogForm {...defaultProps} />);

    selectTimes("10:00", "11:00");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(postMyMentorshipMeetingLog).toHaveBeenCalled();
    });

    const { startDatetime, endDatetime } =
      postMyMentorshipMeetingLog.mock.calls[0][0];
    expect(new Date(endDatetime) - new Date(startDatetime)).toBe(
      60 * 60 * 1000,
    );
  });

  it("should show an error when no time is selected", async () => {
    render(<MeetingLogForm {...defaultProps} />);

    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(
        screen.getByText("Please select both start time and end time."),
      ).toBeInTheDocument();
    });
    expect(postMyMentorshipMeetingLog).not.toHaveBeenCalled();
  });

  it("should show an error when start and end time are the same", async () => {
    render(<MeetingLogForm {...defaultProps} />);

    selectTimes("10:00", "10:00");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(
        screen.getByText("Start time and end time cannot be the same."),
      ).toBeInTheDocument();
    });
    expect(postMyMentorshipMeetingLog).not.toHaveBeenCalled();
  });

  it("should show a slot error when the backend returns a time conflict", async () => {
    postMyMentorshipMeetingLog.mockRejectedValue({
      response: { data: { message: "This time slot already exists." } },
    });

    render(<MeetingLogForm {...defaultProps} />);

    selectTimes("10:00", "11:00");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(
        screen.getByText("This time slot already exists."),
      ).toBeInTheDocument();
    });
  });

  it("should refuse an overnight meeting from today that has not ended", async () => {
    render(<MeetingLogForm {...defaultProps} />);

    selectTimes("23:00", "00:30");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(
        screen.getByText("Cannot log a meeting that has not ended yet."),
      ).toBeInTheDocument();
    });
    expect(postMyMentorshipMeetingLog).not.toHaveBeenCalled();
  });

  it("should keep the date when the selected day is clicked again", async () => {
    postMyMentorshipMeetingLog.mockResolvedValue({});
    render(<MeetingLogForm {...defaultProps} />);

    fireEvent.click(screen.getByText("pick-yesterday"));
    fireEvent.click(screen.getByText("pick-selected-again"));
    selectTimes("10:00", "11:00");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(postMyMentorshipMeetingLog).toHaveBeenCalled();
    });
    const { startDatetime } = postMyMentorshipMeetingLog.mock.calls[0][0];
    expect(new Date(startDatetime)).toEqual(new Date("2026-03-09T02:00:00Z"));
  });

  it("should refuse times kept from an earlier date that are later than now today", async () => {
    render(<MeetingLogForm {...defaultProps} />);

    fireEvent.click(screen.getByText("pick-yesterday"));
    selectTimes("16:00", "17:00");
    fireEvent.click(screen.getByText("pick-today"));
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(
        screen.getByText("Cannot log a meeting that has not ended yet."),
      ).toBeInTheDocument();
    });
    expect(postMyMentorshipMeetingLog).not.toHaveBeenCalled();
  });

  it("should refuse a slot overlapping a manual meeting already logged", async () => {
    // 10:30-11:30 Shanghai overlaps the 10:00-11:00 slot chosen below.
    render(
      <MeetingLogForm
        {...defaultProps}
        existingMeetings={[
          {
            startDatetime: "2026-03-10T02:30:00Z",
            endDatetime: "2026-03-10T03:30:00Z",
            meetLink: null,
          },
        ]}
      />,
    );

    selectTimes("10:00", "11:00");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(
        screen.getByText("This time slot already exists."),
      ).toBeInTheDocument();
    });
    expect(postMyMentorshipMeetingLog).not.toHaveBeenCalled();
  });

  it("should leave an overlap with a Google meeting to the server", async () => {
    postMyMentorshipMeetingLog.mockResolvedValue({});

    render(
      <MeetingLogForm
        {...defaultProps}
        existingMeetings={[
          {
            startDatetime: "2026-03-10T02:00:00Z",
            endDatetime: "2026-03-10T03:00:00Z",
            meetLink: "https://meet.google.com/abc-defg-hij",
          },
        ]}
      />,
    );

    selectTimes("10:00", "11:00");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(postMyMentorshipMeetingLog).toHaveBeenCalled();
    });
  });

  it("should accept a slot that starts when a logged meeting ends", async () => {
    postMyMentorshipMeetingLog.mockResolvedValue({});

    render(
      <MeetingLogForm
        {...defaultProps}
        existingMeetings={[
          {
            startDatetime: "2026-03-10T01:00:00Z",
            endDatetime: "2026-03-10T02:00:00Z",
            meetLink: null,
          },
        ]}
      />,
    );

    selectTimes("10:00", "11:00");
    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(postMyMentorshipMeetingLog).toHaveBeenCalled();
    });
  });

  it("should disable the submit button while submitting", async () => {
    // Keep the promise pending to hold the submitting state
    postMyMentorshipMeetingLog.mockImplementation(() => new Promise(() => {}));

    render(<MeetingLogForm {...defaultProps} />);

    selectTimes("10:00", "11:00");
    const submitBtn = screen.getByRole("button", { name: "Log Meeting" });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(submitBtn).toBeDisabled();
    });
  });

  it("should clear start and end time when timezone changes", async () => {
    render(<MeetingLogForm {...defaultProps} />);

    const comboboxes = selectTimes("14:00", "15:00");

    // Open the real react-select dropdown and pick a different timezone
    fireEvent.keyDown(comboboxes[0], { key: "ArrowDown" });
    const option = await screen.findByText(/Eastern Time/);
    fireEvent.click(option);

    fireEvent.click(screen.getByRole("button", { name: "Log Meeting" }));

    await waitFor(() => {
      expect(postMyMentorshipMeetingLog).not.toHaveBeenCalled();
    });
  });
});
