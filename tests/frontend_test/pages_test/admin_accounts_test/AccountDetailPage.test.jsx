import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { toast } from "sonner";
import AdminAccounts from "@/pages/AdminAccounts";
import * as api from "@/api/adminAccountsApi";

vi.mock("@/api/adminAccountsApi");
// Spy on the real toast: in the Bazel sandbox a `vi.mock("sonner", factory)`
// does not intercept the module the page already resolved.
vi.spyOn(toast, "error").mockImplementation(() => {});
vi.spyOn(toast, "success").mockImplementation(() => {});

// Who is looking. The page has no permission gate of its own -- the route
// carries user.admin -- so these tests flip the holder to prove it.
const authState = vi.hoisted(() => ({
  userId: 900,
  permissions: ["user.admin"],
}));
vi.mock("@/context/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { userId: authState.userId },
    permissions: authState.permissions,
  }),
}));

const account = (overrides = {}) => ({
  userId: 1203,
  primaryEmail: "sam@example.com",
  firstName: "Sam",
  lastName: "Rivera",
  preferredName: null,
  userType: "internal",
  isSuperAdmin: false,
  isActive: true,
  deactivatedAt: null,
  deactivatedBy: null,
  deactivatedByName: null,
  deactivatedReason: null,
  isBlocked: false,
  blockedAt: null,
  blockedBy: null,
  blockedByName: null,
  blockedReason: null,
  hasPendingBlockRequest: false,
  ...overrides,
});

const signInMethods = (overrides = {}) => ({
  emails: [
    {
      email: "sam@example.com",
      otpConfirmed: true,
      isPrimary: true,
      lastLoginAt: "2026-09-01T10:00:00Z",
    },
  ],
  identities: [
    {
      subjectIdentifier: "google-oauth2|1",
      emailClaim: "sam@example.com",
      linkedAt: "2026-01-01T00:00:00Z",
      lastLoginAt: "2026-09-01T10:00:00Z",
    },
  ],
  ...overrides,
});

const request = (overrides = {}) => ({
  id: 7,
  targetUserId: 1203,
  targetName: "Sam Rivera",
  raisedBy: 42,
  raisedByName: "Dana Raiser",
  raisedFrom: "recruiting_board",
  raisedAt: "2026-09-01T10:00:00Z",
  reason: "Submitted AI-generated answers.",
  reviewerId: 900,
  reviewerName: "Me Reviewer",
  status: "pending",
  decidedBy: null,
  decidedByName: null,
  decidedAt: null,
  decisionNote: null,
  ...overrides,
});

const renderPage = (search = "?user_id=1203") => {
  const router = createMemoryRouter(
    [{ path: "/admin/accounts", element: <AdminAccounts /> }],
    { initialEntries: [`/admin/accounts${search}`] },
  );
  return { ...render(<RouterProvider router={router} />), router };
};

/** Wait until the account has loaded. */
const waitLoaded = () => screen.findByText("Sam Rivera");

beforeEach(() => {
  vi.clearAllMocks();
  authState.userId = 900;
  authState.permissions = ["user.admin"];
  api.getAccounts.mockResolvedValue({
    data: { accounts: [account()], total: 1 },
  });
  api.getSignInMethods.mockResolvedValue({ data: signInMethods() });
  api.getPendingBlockRequests.mockResolvedValue({ data: [] });
  api.getAccountBlockRequests.mockResolvedValue({ data: [] });
  api.getBlockPreflight.mockResolvedValue({
    data: { applicationCount: 0, interviewTimes: [] },
  });
  api.getDeactivatePreflight.mockResolvedValue({
    data: { mentorshipRounds: [], openApplicationCount: 0, interviewTimes: [] },
  });
  api.deactivateAccount.mockResolvedValue({ data: null });
  api.reactivateAccount.mockResolvedValue({ data: null });
  api.unblockAccount.mockResolvedValue({ data: null });
  api.blockAccount.mockResolvedValue({ data: null });
  api.decideBlockRequest.mockResolvedValue({ data: null });
});

describe("AccountDetailPage — closed block requests", () => {
  const closed = (overrides) => ({
    id: 2,
    targetUserId: 1203,
    raisedBy: 31,
    raisedByName: "Dana Wu",
    raisedFrom: "recruiting_application",
    raisedAt: "2026-10-18T17:00:00Z",
    reason: "Missed three interviews",
    reviewerId: 32,
    reviewerName: "Rita Reviewer",
    status: "rejected",
    decidedBy: 32,
    decidedByName: "Rita Reviewer",
    decidedAt: "2026-10-20T17:00:00Z",
    decisionNote: "Not enough evidence",
    ...overrides,
  });

  const section = () =>
    screen.getByRole("heading", { name: "Block requests" }).closest("section");

  it("lists every closed request in the order sent, with who asked and who decided", async () => {
    api.getAccountBlockRequests.mockResolvedValue({
      data: [
        closed(),
        closed({
          id: 1,
          raisedByName: "Sam Steward",
          raisedFrom: "mentorship_participant",
          reason: null,
          status: "withdrawn",
          decidedByName: "Sam Steward",
          decisionNote: null,
        }),
      ],
    });
    renderPage();
    await waitLoaded();

    expect(api.getAccountBlockRequests).toHaveBeenCalledWith(1203);
    const items = within(section()).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Rejected");
    expect(items[0]).toHaveTextContent(
      "Raised by Dana Wu from recruiting application",
    );
    expect(items[0]).toHaveTextContent("Missed three interviews");
    expect(items[0]).toHaveTextContent("Rita Reviewer");
    expect(items[0]).toHaveTextContent("Not enough evidence");
    expect(items[1]).toHaveTextContent("Withdrawn");
    expect(items[1]).toHaveTextContent(
      "Raised by Sam Steward from mentorship participant",
    );
  });

  it("says when no request about the account has been closed", async () => {
    renderPage();
    await waitLoaded();

    expect(within(section()).getByText("None closed yet.")).toBeInTheDocument();
  });

  it("says so when they could not be read, rather than that there are none", async () => {
    api.getAccountBlockRequests.mockRejectedValue(new Error("boom"));
    renderPage();
    await waitLoaded();

    expect(
      within(section()).getByText(
        "Couldn't read this account's block requests.",
      ),
    ).toBeInTheDocument();
    expect(
      within(section()).queryByText("None closed yet."),
    ).not.toBeInTheDocument();
  });
});

describe("AccountDetailPage — getting back out", () => {
  it("names where back goes instead of saying Back", async () => {
    renderPage();
    await waitLoaded();
    expect(screen.getByRole("link", { name: /Accounts/ })).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /^Back$/ }),
    ).not.toBeInTheDocument();
  });

  it("keeps filters and highlights the row it came from", async () => {
    renderPage("?status=blocked");
    fireEvent.click(
      await screen.findByRole("button", { name: "Open account 1203" }),
    );
    await waitLoaded();

    fireEvent.click(screen.getByRole("link", { name: /Accounts/ }));

    await waitFor(() =>
      expect(api.getAccounts).toHaveBeenLastCalledWith(
        expect.objectContaining({ status: "blocked" }),
      ),
    );
    expect(await screen.findByTestId("account-row-1203")).toHaveAttribute(
      "data-focused",
      "true",
    );
  });
});

describe("AccountDetailPage — loading the account", () => {
  it("says an account nobody holds does not exist", async () => {
    api.getAccounts.mockResolvedValue({ data: { accounts: [], total: 0 } });
    renderPage();
    expect(
      await screen.findByText("No account with user ID 1203."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Retry" }),
    ).not.toBeInTheDocument();
  });

  it("says the account could not be loaded, not that it does not exist, and retries", async () => {
    api.getAccounts.mockRejectedValueOnce(new Error("boom"));
    renderPage();

    expect(
      await screen.findByText("Couldn't load this account."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/No account with user ID/),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitLoaded();
    expect(api.getAccounts).toHaveBeenCalledTimes(2);
  });
});

describe("AccountDetailPage — sign-in methods", () => {
  it("says so explicitly when there is no sign-in identity", async () => {
    api.getSignInMethods.mockResolvedValue({
      data: signInMethods({ identities: [] }),
    });
    renderPage();
    await waitLoaded();
    expect(
      screen.getByText(/has only ever signed in with an email code/i),
    ).toBeInTheDocument();
  });

  it("lists a linked identity when there is one", async () => {
    renderPage();
    await waitLoaded();
    expect(screen.getByText(/Linked identities/)).toBeInTheDocument();
    expect(
      screen.queryByText(/has only ever signed in with an email code/i),
    ).not.toBeInTheDocument();
  });
});

describe("AccountDetailPage — the permission page next door", () => {
  it("links to permissions when the viewer may manage them", async () => {
    authState.permissions = ["user.admin", "permission.manage"];
    renderPage();
    await waitLoaded();
    expect(
      screen.getByRole("link", { name: /Manage permissions/ }),
    ).toHaveAttribute("href", expect.stringContaining("user_id=1203"));
  });

  it("drops the section entirely for a viewer who may not", async () => {
    // The permission page keeps its own gate, so the link was safe -- but it
    // led a user.admin holder to a full-page 403 that never says which
    // permission is missing. The heading goes with the link, or the section
    // is left standing empty.
    authState.permissions = ["user.admin"];
    renderPage();
    await waitLoaded();
    expect(
      screen.queryByRole("link", { name: /Manage permissions/ }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Permissions")).not.toBeInTheDocument();
  });
});

describe("AccountDetailPage — the block request card", () => {
  it("renders the request card only for the named reviewer", async () => {
    api.getPendingBlockRequests.mockResolvedValue({ data: [request()] });
    renderPage();
    await waitLoaded();
    expect(
      await screen.findByRole("button", { name: /Approve and block/ }),
    ).toBeEnabled();
    expect(
      screen.getByText("Submitted AI-generated answers."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Dana Raiser/)).toBeInTheDocument();
  });

  it("renders no request card when none is assigned to me", async () => {
    api.getPendingBlockRequests.mockResolvedValue({
      data: [request({ id: 9, targetUserId: 1300 })],
    });
    renderPage();
    await waitLoaded();
    expect(
      screen.queryByRole("button", { name: /Approve and block/ }),
    ).toBeNull();
  });

  it("says so when the raiser gave no reason", async () => {
    // A request's reason is optional, so an empty one is a normal state and
    // must not render as a blank line under the header.
    api.getPendingBlockRequests.mockResolvedValue({
      data: [request({ reason: null })],
    });
    renderPage();
    expect(await screen.findByText("No reason given.")).toBeInTheDocument();
  });

  it("treats an empty reason string the same as none", async () => {
    api.getPendingBlockRequests.mockResolvedValue({
      data: [request({ reason: "" })],
    });
    renderPage();
    expect(await screen.findByText("No reason given.")).toBeInTheDocument();
  });

  it("asks for confirmation before approving, then approves with no note", async () => {
    api.getPendingBlockRequests.mockResolvedValue({ data: [request()] });
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: /Approve and block/ }),
    );

    // Approving blocks at once, so the first click only opens the confirm.
    expect(api.decideBlockRequest).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Block Sam Rivera?")).toBeInTheDocument();
    expect(within(dialog).queryByLabelText("Reason")).not.toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: "Approve" }));
    await waitFor(() =>
      expect(api.decideBlockRequest).toHaveBeenCalledWith(7, true, null),
    );
  });

  it("keeps the confirm open until the approval is recorded", async () => {
    let finish;
    api.decideBlockRequest.mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    api.getPendingBlockRequests.mockResolvedValue({ data: [request()] });
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: /Approve and block/ }),
    );
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve" }));

    await waitFor(() => expect(api.decideBlockRequest).toHaveBeenCalled());
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "Approve" }),
    ).toBeDisabled();

    api.getPendingBlockRequests.mockResolvedValue({ data: [] });
    finish({ data: null });
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("keeps the confirm open when the approval fails", async () => {
    api.decideBlockRequest.mockRejectedValue({
      response: { data: { message: "Calendar refused" } },
    });
    api.getPendingBlockRequests.mockResolvedValue({ data: [request()] });
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: /Approve and block/ }),
    );
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve" }));

    await waitFor(() => expect(api.decideBlockRequest).toHaveBeenCalled());
    await waitFor(() =>
      expect(
        within(dialog).getByRole("button", { name: "Approve" }),
      ).toBeEnabled(),
    );
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("sends nothing when the approval is cancelled", async () => {
    api.getPendingBlockRequests.mockResolvedValue({ data: [request()] });
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: /Approve and block/ }),
    );
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(api.decideBlockRequest).not.toHaveBeenCalled();
  });

  it("shows the approver the same pre-flight the raiser read, mentorship pairs included", async () => {
    api.getPendingBlockRequests.mockResolvedValue({ data: [request()] });
    api.getBlockPreflight.mockResolvedValue({
      data: {
        applicationCount: 3,
        interviewTimes: ["2026-11-02T17:00:00Z", "2026-11-03T17:00:00Z"],
        mentorshipPairCount: 4,
        mentorshipMeetingCount: 5,
      },
    });
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: /Approve and block/ }),
    );

    const dialog = await screen.findByRole("dialog");
    await waitFor(() =>
      expect(api.getBlockPreflight).toHaveBeenCalledWith(1203),
    );
    expect(
      within(dialog).getByText(
        "Sam Rivera is blocked from Purrf as soon as you approve.",
      ),
    ).toBeInTheDocument();
    const preflight = await within(dialog).findByTestId("block-preflight");
    await waitFor(() =>
      expect(preflight).toHaveTextContent("Tag 3 affected applications"),
    );
    expect(preflight).toHaveTextContent("Cancel 2 interviews");
    expect(preflight).toHaveTextContent(
      "End 4 mentorship pairs in rounds in progress and cancel 5 upcoming meetings",
    );
    expect(
      within(dialog).queryByText(/Couldn't read what this will affect/),
    ).not.toBeInTheDocument();
  });

  it("says the pre-flight could not be read and still lets the approver decide", async () => {
    api.getPendingBlockRequests.mockResolvedValue({ data: [request()] });
    api.getBlockPreflight.mockRejectedValue({
      response: { data: { message: "boom" } },
    });
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: /Approve and block/ }),
    );

    const dialog = await screen.findByRole("dialog");
    expect(
      await within(dialog).findByText(/Couldn't read what this will affect/),
    ).toBeInTheDocument();
    expect(within(dialog).getByTestId("block-preflight")).toHaveTextContent(
      "Still counting the applications, interviews and mentorship pairs",
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve" }));
    await waitFor(() =>
      expect(api.decideBlockRequest).toHaveBeenCalledWith(7, true, null),
    );
  });

  it("reads no pre-flight for a rejection", async () => {
    api.getPendingBlockRequests.mockResolvedValue({ data: [request()] });
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Reject" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByTestId("block-preflight")).toBeNull();
    expect(api.getBlockPreflight).not.toHaveBeenCalled();
  });

  it("needs a reason to reject, and sends it trimmed so the raiser is told why", async () => {
    api.getPendingBlockRequests.mockResolvedValue({ data: [request()] });
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Reject" }));

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText("Reject this block request"),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(
        "Sam Rivera is not blocked. Dana Raiser is told your reason.",
      ),
    ).toBeInTheDocument();
    const confirm = within(dialog).getByRole("button", { name: "Reject" });
    expect(confirm).toBeDisabled();

    fireEvent.change(within(dialog).getByLabelText("Reason"), {
      target: { value: "   " },
    });
    expect(confirm).toBeDisabled();

    fireEvent.change(within(dialog).getByLabelText("Reason"), {
      target: { value: "  not enough evidence  " },
    });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);

    await waitFor(() =>
      expect(api.decideBlockRequest).toHaveBeenCalledWith(
        7,
        false,
        "not enough evidence",
      ),
    );
  });
});

describe("AccountDetailPage — actions", () => {
  it("deactivates through the dialog, note and all", async () => {
    renderPage();
    await waitLoaded();
    fireEvent.click(screen.getByRole("button", { name: "Deactivate" }));

    fireEvent.change(screen.getByLabelText(/Note/), {
      target: { value: "Asked to leave Purrf" },
    });
    const confirm = screen
      .getAllByRole("button", { name: "Deactivate" })
      .at(-1);
    // Held until the pre-flight says nothing stands in the way.
    await waitFor(() => expect(confirm).toBeEnabled());
    fireEvent.click(confirm);

    await waitFor(() =>
      expect(api.deactivateAccount).toHaveBeenCalledWith(
        1203,
        "Asked to leave Purrf",
      ),
    );
  });

  it("reads the deactivate pre-flight when the dialog opens and holds the button while mentorship holds them", async () => {
    api.getDeactivatePreflight.mockResolvedValue({
      data: {
        mentorshipRounds: [
          {
            roundId: 3,
            roundName: "Spring 2026",
            role: "mentor",
            pairCount: 2,
            withdrawPending: false,
            endsAt: "2026-12-15T12:00:00Z",
          },
        ],
        openApplicationCount: 0,
        interviewTimes: [],
      },
    });
    renderPage();
    await waitLoaded();
    fireEvent.click(screen.getByRole("button", { name: "Deactivate" }));

    await waitFor(() =>
      expect(api.getDeactivatePreflight).toHaveBeenCalledWith(1203),
    );
    expect(
      await screen.findByText(
        "Still in mentorship — cannot be deactivated yet",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: "Deactivate" }).at(-1),
    ).toBeDisabled();
    expect(api.getBlockPreflight).not.toHaveBeenCalled();
  });

  it("offers Reactivate instead once the account is off", async () => {
    api.getAccounts.mockResolvedValue({
      data: { accounts: [account({ isActive: false })], total: 1 },
    });
    renderPage();
    await waitLoaded();
    fireEvent.click(screen.getByRole("button", { name: "Reactivate" }));
    await waitFor(() =>
      expect(api.reactivateAccount).toHaveBeenCalledWith(1203),
    );
  });

  it("unblocks a blocked account", async () => {
    api.getAccounts.mockResolvedValue({
      data: { accounts: [account({ isBlocked: true })], total: 1 },
    });
    renderPage();
    await waitLoaded();
    fireEvent.click(screen.getByRole("button", { name: "Unblock" }));
    await waitFor(() => expect(api.unblockAccount).toHaveBeenCalledWith(1203));
  });

  it("reads the pre-flight when the block dialog opens, then blocks with a reason", async () => {
    renderPage();
    await waitLoaded();
    fireEvent.click(screen.getByRole("button", { name: "Block" }));

    await waitFor(() =>
      expect(api.getBlockPreflight).toHaveBeenCalledWith(1203),
    );
    fireEvent.change(screen.getByLabelText(/Reason/), {
      target: { value: "Sanctioned" },
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Block" }).at(-1));

    await waitFor(() =>
      expect(api.blockAccount).toHaveBeenCalledWith(1203, "Sanctioned"),
    );
  });

  it("gates its own actions no second time: the route already carries user.admin", async () => {
    // Every action on this page is reachable on user.admin alone. The one
    // thing that reads the viewer's other permissions is the cross-link to
    // the permission page, which is not an action of this page.
    authState.permissions = [];
    renderPage();
    await waitLoaded();
    expect(screen.getByRole("button", { name: "Deactivate" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Block" })).toBeEnabled();
  });

  it("does not offer the two actions the backend refuses on yourself", async () => {
    // Deactivating or blocking your own account locks you out of the only
    // console that can undo it. The backend answers 403; the click should not
    // be on offer in the first place.
    authState.userId = 1203;
    renderPage();

    const deactivate = await screen.findByRole("button", {
      name: "Deactivate",
    });
    expect(deactivate).toBeDisabled();
    expect(deactivate).toHaveAttribute(
      "title",
      "You cannot deactivate your own account",
    );
    expect(screen.getByRole("button", { name: "Block" })).toBeDisabled();
  });

  it("says the sign-in methods could not be read instead of inventing a fact", async () => {
    // "No linked identity" is a claim about the person. It may only appear
    // when the read that establishes it succeeded.
    api.getSignInMethods.mockRejectedValue(new Error("boom"));
    renderPage();

    // Both halves of the section say it: neither the addresses nor the
    // identities were established by a read that failed.
    expect(
      await screen.findAllByText(
        /Couldn't read this account's sign-in methods/,
      ),
    ).toHaveLength(2);
    expect(
      screen.queryByText(/has only ever signed in with an email code/),
    ).toBeNull();
  });

  it("warns when the chip says a request exists but the request could not be read", async () => {
    // Without this the operator sees the chip, no card, no reason -- and the
    // Block button beside it would close that undecided request as superseded.
    api.getAccounts.mockResolvedValue({
      data: { accounts: [account({ hasPendingBlockRequest: true })], total: 1 },
    });
    api.getPendingBlockRequests.mockRejectedValue(new Error("boom"));
    renderPage();

    expect(
      await screen.findByText(/couldn't be loaded. Reload before acting/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Approve and block/ }),
    ).toBeNull();
  });

  it("says which account is missing rather than rendering an empty shell", async () => {
    api.getAccounts.mockResolvedValue({ data: { accounts: [], total: 0 } });
    renderPage();
    expect(
      await screen.findByText("No account with user ID 1203."),
    ).toBeInTheDocument();
  });
});
