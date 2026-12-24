import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  render,
  screen,
  waitFor,
  fireEvent,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ExperienceEditModal from "@/pages/Profile/modals/ExperienceEditModal";
import { toast } from "sonner";

vi.spyOn(toast, "error").mockImplementation(() => {});

vi.mock("@/pages/Profile/utils", () => ({
  months: ["January", "February", "March"],
  years: ["2023", "2024", "2025"],
  formatDateFromParts: (m, y) => `${y}-${m}`,
  getDateScore: (y, m) => {
    const months = ["January", "February", "March"];
    return parseInt(y) * 12 + months.indexOf(m);
  },
}));

vi.mock("@/pages/Profile/modals/Modal.css", () => ({}));

describe("ExperienceEditModal", () => {
  const mockInitialData = [
    {
      id: 1,
      title: "Frontend Developer",
      company: "Google",
      startMonth: "January",
      startYear: "2023",
      endMonth: "February",
      endYear: "2024",
      isCurrentlyWorking: false,
    },
  ];

  const mockOnClose = vi.fn();
  const mockOnSave = vi.fn().mockResolvedValue({});

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("should render initial data correctly", () => {
    render(
      <ExperienceEditModal
        isOpen={true}
        onClose={mockOnClose}
        initialData={mockInitialData}
        onSave={mockOnSave}
      />,
    );

    expect(screen.getByDisplayValue("Frontend Developer")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Google")).toBeInTheDocument();
    expect(screen.getByDisplayValue("January")).toBeInTheDocument();
  });

  it("should add a new empty experience item when '+' button is clicked", async () => {
    const user = userEvent.setup();
    render(
      <ExperienceEditModal
        isOpen={true}
        onClose={mockOnClose}
        initialData={[]}
        onSave={mockOnSave}
      />,
    );

    const addButton = screen.getByRole("button", { name: "+" });
    await user.click(addButton);

    // After adding, there should be empty inputs (Title and Company)
    const inputs = screen.getAllByRole("textbox");
    expect(inputs[0].value).toBe(""); // New item is added to the top
  });

  it("should disable and clear end date when 'I am currently working' is checked", async () => {
    const user = userEvent.setup();
    render(
      <ExperienceEditModal
        isOpen={true}
        onClose={mockOnClose}
        initialData={mockInitialData}
        onSave={mockOnSave}
      />,
    );

    const checkbox = screen.getByLabelText(/I am currently working/i);
    const endMonthSelect = screen.getAllByRole("combobox")[2]; // The third select is End Month

    await user.click(checkbox);

    expect(endMonthSelect).toBeDisabled();
    expect(endMonthSelect.value).toBe("");
  });

  describe("when the stored list holds several current jobs", () => {
    const message = "Only one job can be marked as current";
    const saveWithCurrentJobs = async (user, count) => {
      const jobs = Array.from({ length: count }, (_, index) => ({
        ...mockInitialData[0],
        id: index + 1,
        company: `Company ${index + 1}`,
        isCurrentlyWorking: true,
        endMonth: "",
        endYear: "",
      }));
      render(
        <ExperienceEditModal
          isOpen={true}
          onClose={mockOnClose}
          initialData={jobs}
          onSave={mockOnSave}
        />,
      );
      await user.click(screen.getByRole("button", { name: "Save" }));
    };
    const currentBoxes = () =>
      screen.getAllByLabelText(/I am currently working/i);

    it("refuses to save and says so on each of them", async () => {
      await saveWithCurrentJobs(userEvent.setup(), 2);

      expect(screen.getAllByText(message)).toHaveLength(2);
      expect(toast.error).toHaveBeenCalledWith(
        "Fix 2 highlighted fields before saving.",
      );
      expect(mockOnSave).not.toHaveBeenCalled();
    });

    it("stops saying it once one is unticked", async () => {
      const user = userEvent.setup();
      await saveWithCurrentJobs(user, 2);

      await user.click(currentBoxes()[1]);

      expect(screen.queryByText(message)).not.toBeInTheDocument();
    });

    it("stops saying it once one is deleted", async () => {
      const user = userEvent.setup();
      await saveWithCurrentJobs(user, 2);

      await user.click(screen.getAllByRole("button", { name: "-" })[0]);

      expect(screen.queryByText(message)).not.toBeInTheDocument();
    });

    it("keeps saying it while two of three are left", async () => {
      const user = userEvent.setup();
      await saveWithCurrentJobs(user, 3);

      await user.click(currentBoxes()[0]);

      expect(screen.getAllByText(message)).toHaveLength(2);
    });
  });

  it("should show a validation error when end date is earlier than start date", async () => {
    const user = userEvent.setup();
    const data = [
      {
        ...mockInitialData[0],
        startMonth: "March",
        startYear: "2024",
        endMonth: "January",
        endYear: "2023",
      },
    ];

    render(
      <ExperienceEditModal
        isOpen={true}
        onClose={mockOnClose}
        initialData={data}
        onSave={mockOnSave}
      />,
    );

    const saveButton = screen.getByRole("button", { name: "Save" });
    await user.click(saveButton);

    expect(
      screen.getByText("End date cannot be earlier than start date"),
    ).toBeInTheDocument();
    expect(mockOnSave).not.toHaveBeenCalled();
  });

  it("should show an error when the start date is in the future", async () => {
    vi.useFakeTimers();
    const mockNow = new Date(2023, 0, 1);
    vi.setSystemTime(mockNow);

    const data = [
      {
        ...mockInitialData[0],
        startMonth: "March",
        startYear: "2024",
        endMonth: "January",
        endYear: "2024",
      },
    ];

    render(
      <ExperienceEditModal
        isOpen={true}
        onClose={mockOnClose}
        initialData={data}
        onSave={mockOnSave}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(
      screen.getByText("Start date cannot be in the future"),
    ).toBeInTheDocument();
    expect(mockOnSave).not.toHaveBeenCalled();

    vi.useRealTimers();
  });

  it("should show required field errors when saving with empty required fields", async () => {
    const user = userEvent.setup();
    render(
      <ExperienceEditModal
        isOpen={true}
        onClose={mockOnClose}
        initialData={[{ id: 1, title: "", company: "" }]}
        onSave={mockOnSave}
      />,
    );

    const saveButton = screen.getByRole("button", { name: "Save" });
    await user.click(saveButton);

    expect(screen.getByText("Title is required")).toBeInTheDocument();
    expect(screen.getByText("Company is required")).toBeInTheDocument();
    expect(screen.getByText("Start date is required")).toBeInTheDocument();
  });

  it("should remove the item when delete button is clicked", async () => {
    const user = userEvent.setup();
    render(
      <ExperienceEditModal
        isOpen={true}
        onClose={mockOnClose}
        initialData={mockInitialData}
        onSave={mockOnSave}
      />,
    );

    const deleteButton = screen.getByRole("button", { name: "-" });
    await user.click(deleteButton);

    expect(
      screen.queryByDisplayValue("Frontend Developer"),
    ).not.toBeInTheDocument();
  });

  it("should submit the correct payload when validation passes", async () => {
    const user = userEvent.setup();
    render(
      <ExperienceEditModal
        isOpen={true}
        onClose={mockOnClose}
        initialData={mockInitialData}
        onSave={mockOnSave}
      />,
    );

    // Update title
    const titleInput = screen.getByDisplayValue("Frontend Developer");
    await user.clear(titleInput);
    await user.type(titleInput, "Senior Engineer");

    const saveButton = screen.getByRole("button", { name: "Save" });
    await user.click(saveButton);

    await waitFor(() => {
      expect(mockOnSave).toHaveBeenCalledWith({
        workHistory: [
          {
            id: 1,
            title: "Senior Engineer",
            companyOrOrganization: "Google",
            isCurrentJob: false,
            startDate: "2023-January",
            endDate: "2024-February",
          },
        ],
      });
    });

    expect(mockOnClose).toHaveBeenCalled();
  });

  it("asks for confirmation before saving a section the user emptied", async () => {
    const user = userEvent.setup();

    render(
      <ExperienceEditModal
        isOpen
        onClose={mockOnClose}
        initialData={mockInitialData}
        onSave={mockOnSave}
      />,
    );

    await user.click(screen.getByRole("button", { name: "-" }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(
      screen.getByRole("heading", { name: "Remove all work experience?" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "This will remove all work experience entries from your profile. You can add them back anytime.",
      ),
    ).toBeInTheDocument();
    expect(mockOnSave).not.toHaveBeenCalled();
  });

  it("saves an empty work history once the removal is confirmed", async () => {
    const user = userEvent.setup();

    render(
      <ExperienceEditModal
        isOpen
        onClose={mockOnClose}
        initialData={mockInitialData}
        onSave={mockOnSave}
      />,
    );

    await user.click(screen.getByRole("button", { name: "-" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await user.click(screen.getByRole("button", { name: "Remove all" }));

    await waitFor(() =>
      expect(mockOnSave).toHaveBeenCalledWith({ workHistory: [] }),
    );
    expect(mockOnClose).toHaveBeenCalled();
  });

  it("sends nothing and stays open when the removal is cancelled", async () => {
    const user = userEvent.setup();

    render(
      <ExperienceEditModal
        isOpen
        onClose={mockOnClose}
        initialData={mockInitialData}
        onSave={mockOnSave}
      />,
    );

    await user.click(screen.getByRole("button", { name: "-" }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(mockOnSave).not.toHaveBeenCalled();
    expect(mockOnClose).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Save" })).toBeInTheDocument();
  });

  it("does not confirm when the section was already empty", async () => {
    const user = userEvent.setup();

    render(
      <ExperienceEditModal
        isOpen
        onClose={mockOnClose}
        initialData={[]}
        onSave={mockOnSave}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() =>
      expect(mockOnSave).toHaveBeenCalledWith({ workHistory: [] }),
    );
  });

  it("shows an error toast and stays open when the save fails", async () => {
    const user = userEvent.setup();
    mockOnSave.mockRejectedValueOnce(new Error("boom"));
    render(
      <ExperienceEditModal
        isOpen={true}
        onClose={mockOnClose}
        initialData={mockInitialData}
        onSave={mockOnSave}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(mockOnClose).not.toHaveBeenCalled();
  });
});
