import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook, act, waitFor } from "@testing-library/react";
import { toast } from "sonner";
import { useAudienceSearch } from "@/pages/AdminTraining/hooks/useAudienceSearch";
import {
  searchAudience,
  listAudienceIds,
  assignCourseBulk,
} from "@/api/trainingApi";

vi.mock("@/api/trainingApi", () => ({
  searchAudience: vi.fn(),
  listAudienceIds: vi.fn(),
  assignCourseBulk: vi.fn(),
}));

const LIVE_COURSE = {
  courseId: 1,
  name: "Corporate Culture",
  liveState: "live",
  isActive: true,
};
const DEACTIVATED_COURSE = {
  courseId: 2,
  name: "Old Safety Briefing",
  liveState: "live",
  isActive: false,
};
const COURSES = [LIVE_COURSE, DEACTIVATED_COURSE];

const page = (
  rows = [{ userId: 11 }, { userId: 12 }],
  total = rows.length,
) => ({
  data: { rows, total },
});

const render = () => renderHook(() => useAudienceSearch({ courses: COURSES }));

/** Renders, submits the search, and waits for the page to land. */
const searched = async (expectedTotal = 2) => {
  const view = render();
  act(() => view.result.current.submitSearch());
  await waitFor(() => expect(view.result.current.total).toBe(expectedTotal));
  return view;
};

const searchedForCourse = async (course) => {
  const view = render();
  act(() => view.result.current.setCourseId(String(course.courseId)));
  act(() => view.result.current.submitSearch());
  await waitFor(() => expect(view.result.current.total).toBe(2));
  return view;
};

describe("useAudienceSearch", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    searchAudience.mockResolvedValue(page());
    listAudienceIds.mockResolvedValue({
      data: { userIds: [11, 12], total: 2 },
    });
    assignCourseBulk.mockResolvedValue({
      data: { courseId: 1, createdCount: 2, alreadyAssignedCount: 0 },
    });
    vi.spyOn(toast, "error").mockImplementation(() => {});
    vi.spyOn(toast, "success").mockImplementation(() => {});
  });

  it("asks nothing of the server until the search is submitted", async () => {
    const { result } = render();

    await act(async () => {});

    expect(searchAudience).not.toHaveBeenCalled();
    expect(result.current.hasSearched).toBe(false);
    expect(result.current.rows).toEqual([]);
  });

  it("searches with no course in scope when nothing was narrowed", async () => {
    const { result } = await searched();

    expect(result.current.hasSearched).toBe(true);
    expect(searchAudience).toHaveBeenCalledWith(
      expect.objectContaining({ limit: 20, offset: 0 }),
    );
    const [params] = searchAudience.mock.calls[0];
    expect(params.courseId).toBeUndefined();
    expect(params.courseStatus).toBeUndefined();
  });

  it("defaults the course-status facet to the people missing an assignable course", async () => {
    const { result } = await searched();

    act(() => result.current.setCourseId(String(LIVE_COURSE.courseId)));

    expect(result.current.courseStatus).toBe("not_assigned");
    expect(result.current.courseStatusDisabled).toBe(false);
  });

  it("defaults it to the people already on a course that cannot be assigned", async () => {
    const { result } = await searched();

    act(() => result.current.setCourseId(String(DEACTIVATED_COURSE.courseId)));

    expect(result.current.courseStatus).toBe("assigned");
  });

  it("disables and resets the course-status facet under all courses", async () => {
    const { result } = await searchedForCourse(LIVE_COURSE);

    act(() => result.current.setCourseId(""));

    expect(result.current.courseStatus).toBe("");
    expect(result.current.courseStatusDisabled).toBe(true);
  });

  it("only offers the group facet to internal accounts", async () => {
    const { result } = await searched();

    expect(result.current.groupDisabled).toBe(true);
    act(() => result.current.setUserType("internal"));
    expect(result.current.groupDisabled).toBe(false);
  });

  it("resets the group when the type moves off internal", async () => {
    const { result } = await searched();
    act(() => result.current.setUserType("internal"));
    act(() => result.current.setGroup("interns"));

    act(() => result.current.setUserType("external"));

    expect(result.current.group).toBe("");
  });

  it("sends the committed facets, camelCased, when the search is submitted", async () => {
    const { result } = render();
    act(() => result.current.setSearch("ada"));
    act(() => result.current.setUserType("internal"));
    act(() => result.current.setGroup("interns"));
    act(() => result.current.setMentorshipRole("mentee"));

    act(() => result.current.submitSearch());

    await waitFor(() =>
      expect(searchAudience).toHaveBeenCalledWith(
        expect.objectContaining({
          search: "ada",
          userType: "internal",
          group: "interns",
          mentorshipRole: "mentee",
          limit: 20,
          offset: 0,
        }),
      ),
    );
  });

  it("holds an edited facet back until the search is submitted again", async () => {
    const { result } = await searched();
    searchAudience.mockClear();

    act(() => result.current.setSearch("ada"));

    expect(searchAudience).not.toHaveBeenCalled();
  });

  it("clears the selection when a facet changes", async () => {
    const { result } = await searched();
    act(() => result.current.toggleSelected(11, true));
    expect(result.current.selectedIds).toEqual([11]);

    act(() => result.current.setSearch("ada"));

    expect(result.current.selectedIds).toEqual([]);
  });

  it("keeps the selection across pages", async () => {
    searchAudience.mockResolvedValue(page([{ userId: 11 }], 40));
    const { result } = await searched(40);
    act(() => result.current.toggleSelected(11, true));

    act(() => result.current.nextPage());
    await waitFor(() => expect(result.current.offset).toBe(20));

    expect(result.current.selectedIds).toEqual([11]);
  });

  it("selects everyone matching through the ids request, not the page", async () => {
    searchAudience.mockResolvedValue(page([{ userId: 11 }], 2));
    const { result } = await searched();

    await act(async () => {
      await result.current.selectAllMatching();
    });

    const [idsParams] = listAudienceIds.mock.calls[0];
    expect(idsParams).not.toHaveProperty("limit");
    expect(idsParams).not.toHaveProperty("offset");
    expect(result.current.selectedIds).toEqual([11, 12]);
  });

  it("reports a refused select-all and leaves the selection alone", async () => {
    const { result } = await searched();
    act(() => result.current.toggleSelected(11, true));
    listAudienceIds.mockRejectedValue(new Error("too many people"));

    await act(async () => {
      await result.current.selectAllMatching();
    });

    expect(toast.error).toHaveBeenCalledWith("too many people");
    expect(result.current.selectedIds).toEqual([11]);
  });

  it("assigns the ticked ids to the course in scope", async () => {
    const { result } = await searchedForCourse(LIVE_COURSE);
    act(() => result.current.toggleSelected(11, true));
    act(() => result.current.toggleSelected(12, true));

    await act(async () => {
      await result.current.assign();
    });

    expect(assignCourseBulk).toHaveBeenCalledWith({
      courseId: LIVE_COURSE.courseId,
      userIds: [11, 12],
    });
  });

  it("ends a typed deadline at 23:59:59 Pacific by default", async () => {
    const { result } = await searchedForCourse(LIVE_COURSE);
    expect(result.current.deadlineTimezone).toBe("America/Los_Angeles");
    act(() => result.current.toggleSelected(11, true));
    act(() => result.current.setDeadline("2026-10-20"));

    await act(async () => {
      await result.current.assign();
    });

    const payload = assignCourseBulk.mock.calls[0][0];
    expect(payload).toEqual({
      courseId: LIVE_COURSE.courseId,
      userIds: [11],
      deadline: expect.any(String),
    });
    // 2026-10-20T23:59:59-07:00
    expect(new Date(payload.deadline).toISOString()).toBe(
      "2026-10-21T06:59:59.000Z",
    );
  });

  it("ends the deadline in the timezone picked for it", async () => {
    const { result } = await searchedForCourse(LIVE_COURSE);
    act(() => result.current.toggleSelected(11, true));
    act(() => result.current.setDeadline("2026-10-20"));
    act(() => result.current.setDeadlineTimezone("America/New_York"));

    await act(async () => {
      await result.current.assign();
    });

    const { deadline } = assignCourseBulk.mock.calls[0][0];
    // 2026-10-20T23:59:59-04:00
    expect(new Date(deadline).toISOString()).toBe("2026-10-21T03:59:59.000Z");
  });

  it("will not assign a course named after the rows were found", async () => {
    const { result } = await searched();
    act(() => result.current.setCourseId(String(LIVE_COURSE.courseId)));
    act(() => result.current.toggleSelected(11, true));

    await act(async () => {
      await result.current.assign();
    });

    expect(result.current.facetsEdited).toBe(true);
    expect(assignCourseBulk).not.toHaveBeenCalled();
  });

  it("clears the selection and reloads the page after assigning", async () => {
    const { result } = await searchedForCourse(LIVE_COURSE);
    act(() => result.current.toggleSelected(11, true));
    searchAudience.mockClear();

    await act(async () => {
      await result.current.assign();
    });

    expect(result.current.selectedIds).toEqual([]);
    expect(searchAudience).toHaveBeenCalled();
  });

  // Pages of a list that assigning everybody ticked makes shorter.
  const serveShrinkingList = (count) => {
    let people = Array.from({ length: count }, (_, i) => ({ userId: i + 1 }));
    searchAudience.mockImplementation(async ({ limit, offset }) =>
      page(people.slice(offset, offset + limit), people.length),
    );
    assignCourseBulk.mockImplementation(async ({ userIds }) => {
      people = people.filter((person) => !userIds.includes(person.userId));
      return {};
    });
  };

  const searchedForLiveCourse = async (total) => {
    const view = render();
    act(() => view.result.current.setCourseId(String(LIVE_COURSE.courseId)));
    act(() => view.result.current.submitSearch());
    await waitFor(() => expect(view.result.current.total).toBe(total));
    return view;
  };

  const openLastPageAndAssignIt = async (total, lastOffset) => {
    const view = await searchedForLiveCourse(total);
    const { result } = view;
    for (let offset = 20; offset <= lastOffset; offset += 20) {
      act(() => result.current.nextPage());
      await waitFor(() =>
        expect(result.current.rows[0].userId).toBe(offset + 1),
      );
    }
    act(() => result.current.togglePage(true));
    await act(async () => {
      await result.current.assign();
    });
    return view;
  };

  it("goes back to the last page with people when assigning empties this one", async () => {
    serveShrinkingList(45);

    const { result } = await openLastPageAndAssignIt(45, 40);

    await waitFor(() => expect(result.current.offset).toBe(20));
    await waitFor(() => expect(result.current.rows).toHaveLength(20));
    expect(result.current.rows[0].userId).toBe(21);
    expect(result.current.total).toBe(40);
    expect(result.current.loading).toBe(false);
  });

  it("ends on an empty first page when everybody has been assigned", async () => {
    serveShrinkingList(25);
    const { result } = await openLastPageAndAssignIt(25, 20);
    await waitFor(() => expect(result.current.total).toBe(20));

    act(() => result.current.togglePage(true));
    await act(async () => {
      await result.current.assign();
    });

    await waitFor(() => expect(result.current.total).toBe(0));
    expect(result.current.offset).toBe(0);
    expect(result.current.rows).toEqual([]);
  });

  it("skips every emptied page, not only the last one", async () => {
    serveShrinkingList(65);
    listAudienceIds.mockResolvedValue({
      data: { userIds: Array.from({ length: 40 }, (_, i) => i + 26) },
    });
    const { result } = await searchedForLiveCourse(65);
    for (const first of [21, 41, 61]) {
      act(() => result.current.nextPage());
      await waitFor(() => expect(result.current.rows[0].userId).toBe(first));
    }
    await act(async () => {
      await result.current.selectAllMatching();
    });
    await act(async () => {
      await result.current.assign();
    });

    await waitFor(() => expect(result.current.total).toBe(25));
    expect(result.current.offset).toBe(20);
    expect(result.current.rows.map((row) => row.userId)).toEqual([
      21, 22, 23, 24, 25,
    ]);
    const offsets = searchAudience.mock.calls.map(([params]) => params.offset);
    expect(offsets.slice(-2)).toEqual([60, 20]);
  });

  it("shows the new search when an assignment lands while it is loading", async () => {
    serveShrinkingList(25);
    const { result } = await searchedForLiveCourse(25);
    act(() => result.current.nextPage());
    await waitFor(() => expect(result.current.rows).toHaveLength(5));

    let finishAssigning;
    assignCourseBulk.mockReturnValue(
      new Promise((resolve) => {
        finishAssigning = resolve;
      }),
    );
    act(() => result.current.togglePage(true));
    let assigning;
    act(() => {
      assigning = result.current.assign();
    });

    // The first course has 20 people left; the second one has its own 30.
    // Its first read has not answered when the assignment does.
    let reads = 0;
    searchAudience.mockImplementation(({ courseId, offset }) => {
      if (courseId !== "2") {
        return Promise.resolve(page(offset === 0 ? [{ userId: 1 }] : [], 20));
      }
      reads += 1;
      return reads === 1
        ? new Promise(() => {})
        : Promise.resolve(page([{ userId: 901 }], 30));
    });
    act(() => result.current.setCourseId("2"));
    act(() => result.current.submitSearch());
    await act(async () => {
      finishAssigning({});
      await assigning;
    });

    await waitFor(() => expect(result.current.rows).toEqual([{ userId: 901 }]));
    expect(result.current.total).toBe(30);
    expect(result.current.offset).toBe(0);
    expect(result.current.resultsCourseId).toBe("2");
  });

  it("goes back to the first page when select-all assigned everybody", async () => {
    serveShrinkingList(25);
    listAudienceIds.mockResolvedValue({
      data: { userIds: Array.from({ length: 25 }, (_, i) => i + 1) },
    });
    const { result } = await searchedForLiveCourse(25);
    act(() => result.current.nextPage());
    await waitFor(() => expect(result.current.rows).toHaveLength(5));
    await act(async () => {
      await result.current.selectAllMatching();
    });
    await act(async () => {
      await result.current.assign();
    });

    await waitFor(() => expect(result.current.total).toBe(0));
    expect(result.current.offset).toBe(0);
    expect(result.current.rows).toEqual([]);
  });

  it("keeps the selection when assigning fails", async () => {
    assignCourseBulk.mockRejectedValue(new Error("nothing published yet"));
    const { result } = await searchedForCourse(LIVE_COURSE);
    act(() => result.current.toggleSelected(11, true));

    await act(async () => {
      await result.current.assign();
    });

    expect(toast.error).toHaveBeenCalledWith("nothing published yet");
    expect(result.current.selectedIds).toEqual([11]);
  });

  it("reports a failed search and empties the page", async () => {
    searchAudience.mockRejectedValue(new Error("the search broke"));
    const { result } = render();

    act(() => result.current.submitSearch());

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("the search broke"),
    );
    expect(result.current.rows).toEqual([]);
    expect(result.current.total).toBe(0);
  });
  it("keeps the results scoped to the course the rows were fetched for", async () => {
    const { result } = await searched();
    expect(result.current.resultsCourseId).toBe("");

    act(() => result.current.setCourseId(String(LIVE_COURSE.courseId)));

    // The draft moved; the rows on screen are still the unscoped ones.
    expect(result.current.courseId).toBe(String(LIVE_COURSE.courseId));
    expect(result.current.resultsCourseId).toBe("");
  });

  it("scopes the results once the search is submitted again", async () => {
    const { result } = await searchedForCourse(LIVE_COURSE);

    act(() => result.current.submitSearch());

    await waitFor(() =>
      expect(result.current.resultsCourseId).toBe(String(LIVE_COURSE.courseId)),
    );
  });

  it("reports facets edited since the last search", async () => {
    const { result } = await searched();
    expect(result.current.facetsEdited).toBe(false);

    act(() => result.current.setSearch("ada"));

    expect(result.current.facetsEdited).toBe(true);
  });

  it("stops reporting them once the search is submitted", async () => {
    const { result } = await searched();
    act(() => result.current.setSearch("ada"));

    act(() => result.current.submitSearch());

    await waitFor(() => expect(result.current.facetsEdited).toBe(false));
  });
});
