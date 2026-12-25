import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { toast } from "sonner";
import InboxPage from "@/pages/Inbox";
import * as api from "@/api/inboxApi";

vi.mock("@/api/inboxApi", () => ({
  listInboxThreads: vi.fn(),
  getInboxCount: vi.fn(),
  getInboxThread: vi.fn(),
  replyToInboxThread: vi.fn(),
  archiveInboxThread: vi.fn(),
  unarchiveInboxThread: vi.fn(),
  assignInboxThread: vi.fn(),
  moveInboxThread: vi.fn(),
  deleteInboxThreads: vi.fn(),
  getInboxAssignOptions: vi.fn(),
  searchInboxPeople: vi.fn(),
  inboxAttachmentUrl: (id, messageId, index) =>
    `http://api.test/inbox/threads/${id}/messages/${messageId}/attachments/${index}`,
}));

const row = (over = {}) => ({
  threadId: 1,
  service: "mentorship",
  subject: "Question about meeting cadence",
  snippet: "How often should we meet?",
  lastActivityAt: "2026-09-29T21:14:00Z",
  sender: "wang@example.com",
  person: { userId: 7, name: "Wang Xiao" },
  matchedBy: "primary",
  needsReply: true,
  archived: false,
  noMatchingUser: false,
  machineTag: null,
  movedFrom: null,
  ...over,
});

const message = (over = {}) => ({
  messageId: 11,
  direction: "inbound",
  from: "wang@example.com",
  to: "mentorship@circlecat.org",
  at: "2026-09-29T21:14:00Z",
  bodyHtml: null,
  bodyText: "How often should we meet?",
  inboundKind: null,
  attachments: [],
  sentByName: null,
  ...over,
});

const detail = (over = {}) => ({
  ...row(),
  messages: [message()],
  latestMessageId: 11,
  replyAlias: "mentorship@circlecat.org",
  canAssign: true,
  openBounce: null,
  movedAt: null,
  ...over,
});

const listData = (threads, over = {}) => ({
  success: true,
  message: "",
  data: {
    threads,
    counts: { needsReply: 2 },
    services: [
      { key: "mentorship", needsReply: 1 },
      { key: "recruiting", needsReply: 1 },
      { key: "inquiries", needsReply: 0 },
    ],
    ...over,
  },
});

const renderAt = (url = "/inbox") => {
  const router = createMemoryRouter(
    [{ path: "/inbox", element: <InboxPage /> }],
    { initialEntries: [url] },
  );
  render(<RouterProvider router={router} />);
  return router;
};

const lastListParams = () => api.listInboxThreads.mock.calls.at(-1)[0];
const thread = () => screen.findByRole("region", { name: "Thread" });
const open = (subject) =>
  fireEvent.click(
    screen.getByRole("button", { name: `Open thread ${subject}` }),
  );

let errorSpy;

beforeEach(() => {
  vi.resetAllMocks();
  errorSpy = vi.spyOn(toast, "error").mockImplementation(() => {});
  api.listInboxThreads.mockResolvedValue(listData([row()]));
  api.getInboxThread.mockResolvedValue({ data: detail() });
});

afterEach(() => vi.restoreAllMocks());

describe("InboxPage list", () => {
  it("renders rows from the API with service chips and counts", async () => {
    renderAt();
    expect(
      await screen.findByRole("button", {
        name: "Open thread Question about meeting cadence",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Wang Xiao/)).toBeInTheDocument();
    const services = screen.getByRole("group", { name: "Services" });
    expect(within(services).getByRole("button", { name: /^All/ })).toBeTruthy();
    expect(
      within(services).getByRole("button", { name: /^Recruiting/ }),
    ).toHaveTextContent("1");
    expect(lastListParams()).toEqual({});
  });

  it("says the threads could not be loaded, not that none match, and retries", async () => {
    api.listInboxThreads.mockRejectedValueOnce(new Error("boom"));
    renderAt();

    expect(
      await screen.findByText("Couldn't load the threads."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/No threads match/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(
      await screen.findByRole("button", {
        name: "Open thread Question about meeting cadence",
      }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Couldn't load the threads.")).toBeNull();
  });

  it("does not show the last filter's threads when the next filter fails to load", async () => {
    renderAt();
    await screen.findByRole("button", {
      name: "Open thread Question about meeting cadence",
    });

    api.listInboxThreads.mockRejectedValueOnce(new Error("boom"));
    const filters = screen.getByRole("group", { name: "Filters" });
    fireEvent.click(
      within(filters).getByRole("button", { name: /^Needs reply/ }),
    );

    expect(
      await screen.findByText("Couldn't load the threads."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: "Open thread Question about meeting cadence",
      }),
    ).toBeNull();
  });

  it("names the inquiries service Contact", async () => {
    renderAt();
    const services = await screen.findByRole("group", { name: "Services" });
    // The group renders with only All before the list arrives.
    expect(
      await within(services).findByRole("button", { name: /^Contact/ }),
    ).toBeInTheDocument();
    expect(
      within(services).queryByRole("button", { name: /^Inquiries/ }),
    ).not.toBeInTheDocument();
  });

  it("says which address the selected service's mail was sent to", async () => {
    api.listInboxThreads.mockResolvedValue(
      listData([row({ service: "inquiries" })], {
        services: [
          {
            key: "mentorship",
            needsReply: 1,
            address: "mentorship@circlecat.org",
          },
          { key: "inquiries", needsReply: 0, address: "contact@circlecat.org" },
        ],
      }),
    );
    renderAt("/inbox?service=inquiries");

    const note = await screen.findByText("contact@circlecat.org");
    expect(note.closest("p")).toHaveTextContent(
      "Mail sent to contact@circlecat.org.",
    );
    expect(
      screen.queryByText("mentorship@circlecat.org"),
    ).not.toBeInTheDocument();
  });

  it("says Unsorted holds mail sent straight to the mailbox", async () => {
    api.listInboxThreads.mockResolvedValue(
      listData([row({ service: "unsorted" })], {
        services: [
          { key: "unsorted", needsReply: 0, address: "purrf@circlecat.org" },
        ],
      }),
    );
    renderAt("/inbox?service=unsorted");

    const note = await screen.findByText("purrf@circlecat.org");
    expect(note.closest("p")).toHaveTextContent(
      "Mail sent straight to purrf@circlecat.org, not to any service address.",
    );
  });

  it("shows no address under All or for a service without one", async () => {
    api.listInboxThreads.mockResolvedValue(
      listData([row()], {
        services: [
          {
            key: "mentorship",
            needsReply: 1,
            address: "mentorship@circlecat.org",
          },
          { key: "recruiting", needsReply: 0, address: null },
        ],
      }),
    );
    const router = renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    expect(screen.queryByText(/^Mail sent/)).not.toBeInTheDocument();
    expect(
      screen.queryByText("mentorship@circlecat.org"),
    ).not.toBeInTheDocument();

    await router.navigate("/inbox?service=recruiting");
    await waitFor(() =>
      expect(lastListParams()).toEqual({ service: "recruiting" }),
    );
    expect(screen.queryByText(/^Mail sent/)).not.toBeInTheDocument();
  });

  it("writes the service filter to the URL and refetches", async () => {
    const router = renderAt();
    fireEvent.click(
      await within(
        await screen.findByRole("group", { name: "Services" }),
      ).findByRole("button", { name: /^Recruiting/ }),
    );
    await waitFor(() =>
      expect(lastListParams()).toEqual({ service: "recruiting" }),
    );
    expect(router.state.location.search).toBe("?service=recruiting");
  });

  it("closes the open thread when the service tab changes", async () => {
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    await thread();
    fireEvent.click(
      within(screen.getByRole("group", { name: "Services" })).getByRole(
        "button",
        { name: /^Recruiting/ },
      ),
    );
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Thread" })).toBeNull(),
    );
    expect(screen.getByText("Select a thread to read it.")).toBeInTheDocument();
  });

  it("reads the service filter from the URL", async () => {
    renderAt("/inbox?service=inquiries");
    await waitFor(() =>
      expect(api.listInboxThreads).toHaveBeenCalledWith({
        service: "inquiries",
      }),
    );
  });

  it("passes the chip filters, archived toggle and search to the API", async () => {
    renderAt();
    await screen.findByRole("group", { name: "Filters" });
    const filters = screen.getByRole("group", { name: "Filters" });
    fireEvent.click(
      within(filters).getByRole("button", { name: /^Needs reply/ }),
    );
    await waitFor(() => expect(lastListParams()).toEqual({ needsReply: true }));
    expect(
      within(filters).queryByRole("button", { name: /Unassigned/ }),
    ).toBeNull();
    fireEvent.click(screen.getByLabelText("Show archived"));
    await waitFor(() => expect(lastListParams().archived).toBe(true));
    fireEvent.change(screen.getByLabelText("Search threads"), {
      target: { value: " wang " },
    });
    await waitFor(() => expect(lastListParams().q).toBe("wang"));
  });

  it("sends the User ID box as an exact userId, separate from the search", async () => {
    renderAt();
    const box = await screen.findByLabelText("User ID");
    fireEvent.change(box, { target: { value: "#58a92" } });
    expect(box).toHaveValue("5892");
    await waitFor(() => expect(lastListParams()).toEqual({ userId: 5892 }));
    fireEvent.change(screen.getByLabelText("Search threads"), {
      target: { value: "2026" },
    });
    await waitFor(() =>
      expect(lastListParams()).toEqual({ userId: 5892, q: "2026" }),
    );
    fireEvent.change(box, { target: { value: "" } });
    await waitFor(() => expect(lastListParams()).toEqual({ q: "2026" }));
  });

  it("shows machine, archived and moved tags from row fields", async () => {
    api.listInboxThreads.mockResolvedValue(
      listData([
        row({
          machineTag: "bounce",
          archived: true,
          needsReply: false,
          movedFrom: "inquiries",
        }),
        row({
          threadId: 2,
          subject: "Interview",
          person: null,
          noMatchingUser: true,
          sender: "who@example.com",
        }),
      ]),
    );
    renderAt();
    await screen.findByRole("button", { name: /Open thread Interview/ });
    const first = screen
      .getByRole("button", { name: /Open thread Question/ })
      .closest("li");
    for (const text of [
      "Delivery failed",
      "Archived",
      "Transferred from Contact",
    ]) {
      expect(first).toHaveTextContent(text);
    }
    const second = screen
      .getByRole("button", { name: /Open thread Interview/ })
      .closest("li");
    expect(second).toHaveTextContent("No matching user");
    expect(second).not.toHaveTextContent("Unassigned");
  });
});

describe("InboxPage thread detail", () => {
  it("says the thread could not be loaded instead of loading forever, and retries", async () => {
    api.getInboxThread.mockRejectedValueOnce(new Error("boom"));
    renderAt();
    await screen.findByRole("button", {
      name: "Open thread Question about meeting cadence",
    });
    open("Question about meeting cadence");

    expect(
      await screen.findByText("Couldn't load this thread."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Loading…")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await thread()).toBeInTheDocument();
    expect(screen.queryByText("Couldn't load this thread.")).toBeNull();
  });

  it("shows a pasted image from the message's own attachment", async () => {
    api.getInboxThread.mockResolvedValue({
      data: detail({
        messages: [
          message({
            bodyHtml: '<p>Hello</p><img alt="shot" src="cid:ii_3">',
            attachments: [
              {
                name: "image.png",
                size: 10,
                attachmentId: 0,
                contentId: "ii_3",
              },
            ],
          }),
        ],
      }),
    });
    renderAt();
    await screen.findByText("Question about meeting cadence", {
      selector: "span",
    });
    open("Question about meeting cadence");
    const pane = await thread();
    await within(pane).findByText("Hello");
    expect(pane.querySelector('img[alt="shot"]')).toHaveAttribute(
      "src",
      "http://api.test/inbox/threads/1/messages/11/attachments/0",
    );
    expect(
      within(pane).queryByText(/Images are hidden/),
    ).not.toBeInTheDocument();
  });

  it("sanitizes the HTML body and links attachments", async () => {
    api.getInboxThread.mockResolvedValue({
      data: detail({
        messages: [
          message({
            bodyHtml:
              '<style>body{display:none}</style><p>Hello</p><img src=x onerror="alert(1)">',
            attachments: [
              { name: "cv.pdf", size: 2048, attachmentId: "a1" },
              { name: "b.png", size: 10, attachmentId: "a2" },
            ],
          }),
        ],
      }),
    });
    renderAt();
    await screen.findByText("Question about meeting cadence", {
      selector: "span",
    });
    open("Question about meeting cadence");
    const pane = await thread();
    await within(pane).findByText("Hello");
    expect(pane.innerHTML).not.toContain("onerror");
    expect(pane.innerHTML).not.toContain("display:none");
    expect(within(pane).getByText("Hello").parentElement.className).toContain(
      "[contain:paint]",
    );
    const cv = within(pane).getByRole("link", { name: /cv\.pdf/ });
    expect(cv).toHaveAttribute(
      "href",
      "http://api.test/inbox/threads/1/messages/11/attachments/0",
    );
    expect(cv).toHaveAttribute("target", "_blank");
    expect(cv).toHaveAttribute("rel", "noopener noreferrer");
    expect(cv).toHaveAttribute("download");
    expect(within(pane).getByRole("link", { name: /b\.png/ })).toHaveAttribute(
      "href",
      "http://api.test/inbox/threads/1/messages/11/attachments/1",
    );
  });

  it("hides filing when canAssign is false but always offers Transfer", async () => {
    api.getInboxThread.mockResolvedValue({
      data: detail({ service: "inquiries", canAssign: false }),
    });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    await within(pane).findByRole("button", { name: "Archive" });
    expect(within(pane).queryByRole("button", { name: /^File to/ })).toBeNull();
    expect(within(pane).getByLabelText("Transfer to")).toBeInTheDocument();
  });

  it("lists only the other two services in Transfer and transfers the thread", async () => {
    api.moveInboxThread.mockResolvedValue({
      data: detail({ service: "recruiting", movedFrom: "mentorship" }),
    });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    const select = await within(pane).findByLabelText("Transfer to");
    const options = within(select)
      .getAllByRole("option")
      .map((o) => o.value);
    expect(options).toEqual(["", "recruiting", "inquiries"]);
    fireEvent.change(select, { target: { value: "recruiting" } });
    fireEvent.click(within(pane).getByRole("button", { name: "Transfer" }));
    await waitFor(() =>
      expect(api.moveInboxThread).toHaveBeenCalledWith(1, "recruiting"),
    );
  });

  it("clears the selection when the thread is no longer visible after Transfer", async () => {
    api.moveInboxThread.mockResolvedValue({ data: detail() });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    const select = await within(pane).findByLabelText("Transfer to");
    api.getInboxThread.mockRejectedValue({
      response: { status: 400 },
      message: "not found",
    });
    const before = api.listInboxThreads.mock.calls.length;
    fireEvent.change(select, { target: { value: "inquiries" } });
    fireEvent.click(within(pane).getByRole("button", { name: "Transfer" }));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Thread" })).toBeNull(),
    );
    expect(api.listInboxThreads.mock.calls.length).toBeGreaterThan(before);
  });

  it("closes the thread when Transfer returns no data", async () => {
    api.moveInboxThread.mockResolvedValue({ data: null });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    const select = await within(pane).findByLabelText("Transfer to");
    api.getInboxThread.mockRejectedValue({
      response: { status: 400 },
      message: "not found",
    });
    const before = api.listInboxThreads.mock.calls.length;
    fireEvent.change(select, { target: { value: "inquiries" } });
    fireEvent.click(within(pane).getByRole("button", { name: "Transfer" }));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Thread" })).toBeNull(),
    );
    expect(api.listInboxThreads.mock.calls.length).toBeGreaterThan(before);
  });

  it("archives, says when it comes back and notifies the sidebar", async () => {
    const successSpy = vi.spyOn(toast, "success").mockImplementation(() => {});
    const listener = vi.fn();
    window.addEventListener("inbox:changed", listener);
    api.archiveInboxThread.mockResolvedValue({
      data: detail({ archived: true }),
    });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    fireEvent.click(
      await within(pane).findByRole("button", { name: "Archive" }),
    );
    expect(
      await within(pane).findByRole("button", { name: "Unarchive" }),
    ).toBeInTheDocument();
    expect(successSpy).toHaveBeenCalledWith(
      "Archived. It comes back when they write again.",
    );
    expect(listener).toHaveBeenCalled();
    window.removeEventListener("inbox:changed", listener);
  });

  it("closes the thread, drops the row and toasts after filing", async () => {
    const listener = vi.fn();
    window.addEventListener("inbox:changed", listener);
    const successSpy = vi.spyOn(toast, "success").mockImplementation(() => {});
    api.listInboxThreads
      .mockResolvedValueOnce(
        listData([row(), row({ threadId: 2, subject: "Other thread" })]),
      )
      .mockResolvedValue(
        listData([row({ threadId: 2, subject: "Other thread" })]),
      );
    api.getInboxAssignOptions.mockResolvedValue({
      success: true,
      message: "",
      data: {
        rounds: [
          { roundId: 5, name: "Fall 2026", current: true, registered: true },
        ],
      },
    });
    api.assignInboxThread.mockResolvedValue({
      success: true,
      message: "Thread filed.",
      data: null,
    });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    fireEvent.click(
      await within(pane).findByRole("button", { name: "File to participant" }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "File to a participant" }),
    ).toBeInTheDocument();
    await within(dialog).findByLabelText("Round");
    const loads = api.getInboxThread.mock.calls.length;
    fireEvent.click(within(dialog).getByRole("button", { name: "File" }));
    await waitFor(() =>
      expect(api.assignInboxThread).toHaveBeenCalledWith(1, {
        userId: 7,
        roundId: 5,
      }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Thread" })).toBeNull(),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: /Open thread Question/ }),
      ).toBeNull(),
    );
    expect(
      screen.getByRole("button", { name: "Open thread Other thread" }),
    ).toBeInTheDocument();
    expect(successSpy).toHaveBeenCalledWith(
      "Filed to the participant. Find it on their page from now on.",
    );
    expect(listener).toHaveBeenCalled();
    expect(api.getInboxThread.mock.calls.length).toBe(loads);
    expect(errorSpy).not.toHaveBeenCalled();
    window.removeEventListener("inbox:changed", listener);
  });

  it("files a Recruiting thread to one of the person's applications", async () => {
    const successSpy = vi.spyOn(toast, "success").mockImplementation(() => {});
    api.getInboxThread.mockResolvedValue({
      data: detail({ service: "recruiting" }),
    });
    api.getInboxAssignOptions.mockResolvedValue({
      success: true,
      message: "",
      data: {
        jobs: [
          {
            jobId: 3,
            title: "Backend Engineer",
            kind: "job",
            applications: [
              { applicationId: 41, stage: "applied", appliedAt: null },
            ],
          },
        ],
      },
    });
    api.assignInboxThread.mockResolvedValue({
      success: true,
      message: "Thread filed.",
      data: null,
    });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    expect(
      within(pane).queryByRole("button", { name: "File to participant" }),
    ).toBeNull();
    fireEvent.click(
      await within(pane).findByRole("button", { name: "File to application" }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "File to an application" }),
    ).toBeInTheDocument();
    fireEvent.change(await within(dialog).findByLabelText("Application"), {
      target: { value: "41" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "File" }));
    await waitFor(() =>
      expect(api.assignInboxThread).toHaveBeenCalledWith(1, {
        userId: 7,
        applicationId: 41,
      }),
    );
    expect(successSpy).toHaveBeenCalledWith(
      "Filed to the application. Find it on the application from now on.",
    );
  });

  it("ignores a write response for a thread that is no longer open", async () => {
    api.listInboxThreads.mockResolvedValue(
      listData([row(), row({ threadId: 2, subject: "Other thread" })]),
    );
    api.getInboxThread.mockImplementation((id) =>
      Promise.resolve({
        data:
          id === 1
            ? detail()
            : detail({ threadId: 2, subject: "Other thread" }),
      }),
    );
    let finish;
    api.archiveInboxThread.mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    fireEvent.click(
      await within(pane).findByRole("button", { name: "Archive" }),
    );
    open("Other thread");
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "Other thread" }),
      ).toBeInTheDocument(),
    );
    finish({ data: detail({ archived: true }) });
    await waitFor(() =>
      expect(api.archiveInboxThread).toHaveBeenCalledTimes(1),
    );
    await new Promise((r) => setTimeout(r, 20));
    expect(
      screen.getByRole("heading", { name: "Other thread" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Question about meeting cadence" }),
    ).toBeNull();
    expect(screen.getByRole("button", { name: "Archive" })).toBeEnabled();
  });

  it("disables Send while a reply is pending so it posts once", async () => {
    let finish;
    api.replyToInboxThread.mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    fireEvent.change(await within(pane).findByLabelText("Reply"), {
      target: { value: "hi" },
    });
    const send = within(pane).getByRole("button", { name: "Send reply" });
    fireEvent.click(send);
    fireEvent.click(send);
    expect(send).toBeDisabled();
    expect(api.replyToInboxThread).toHaveBeenCalledTimes(1);
    finish({ data: detail({ latestMessageId: 12 }) });
    await waitFor(() =>
      expect(within(pane).getByLabelText("Reply")).toHaveValue(""),
    );
  });

  it("disables the reply box when the environment has no alias", async () => {
    api.getInboxThread.mockResolvedValue({
      data: detail({ replyAlias: null }),
    });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    expect(
      await within(pane).findByText(
        "This environment has no alias for this inbox",
      ),
    ).toBeInTheDocument();
    expect(within(pane).getByLabelText("Reply")).toBeDisabled();
  });

  it("sends the reply as escaped HTML with lastSeenMessageId", async () => {
    api.replyToInboxThread.mockResolvedValue({
      data: detail({
        latestMessageId: 12,
        messages: [
          message(),
          message({ messageId: 12, direction: "outbound" }),
        ],
      }),
    });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    fireEvent.change(await within(pane).findByLabelText("Reply"), {
      target: { value: "a < b\nline two" },
    });
    fireEvent.click(within(pane).getByRole("button", { name: "Send reply" }));
    await waitFor(() =>
      expect(api.replyToInboxThread).toHaveBeenCalledWith(1, {
        body: "<p>a &lt; b<br>line two</p>",
        lastSeenMessageId: 11,
      }),
    );
    await waitFor(() =>
      expect(within(pane).getByLabelText("Reply")).toHaveValue(""),
    );
  });

  it("on 409 warns, keeps the draft, reloads, and resends with the new id", async () => {
    api.replyToInboxThread
      .mockRejectedValueOnce({ response: { status: 409 }, message: "conflict" })
      .mockResolvedValueOnce({ data: detail({ latestMessageId: 13 }) });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    fireEvent.change(await within(pane).findByLabelText("Reply"), {
      target: { value: "my draft" },
    });
    api.getInboxThread.mockResolvedValue({
      data: detail({
        latestMessageId: 12,
        messages: [message(), message({ messageId: 12, bodyText: "new one" })],
      }),
    });
    fireEvent.click(within(pane).getByRole("button", { name: "Send reply" }));
    expect(
      await within(pane).findByText(/Not sent: this thread has new messages/),
    ).toBeInTheDocument();
    expect(within(pane).getByLabelText("Reply")).toHaveValue("my draft");
    expect(errorSpy).not.toHaveBeenCalled();
    await within(pane).findByText("new one");
    fireEvent.click(within(pane).getByRole("button", { name: "Send reply" }));
    await waitFor(() =>
      expect(api.replyToInboxThread).toHaveBeenLastCalledWith(1, {
        body: "<p>my draft</p>",
        lastSeenMessageId: 12,
      }),
    );
    await waitFor(() =>
      expect(
        screen.queryByText(/Not sent: this thread has new messages/),
      ).toBeNull(),
    );
  });

  it("toasts other send failures", async () => {
    api.replyToInboxThread.mockRejectedValue({
      response: { status: 500 },
      message: "boom",
    });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const pane = await thread();
    fireEvent.change(await within(pane).findByLabelText("Reply"), {
      target: { value: "hi" },
    });
    fireEvent.click(within(pane).getByRole("button", { name: "Send reply" }));
    await waitFor(() => expect(errorSpy).toHaveBeenCalledWith("boom"));
  });
});

describe("InboxPage Unsorted", () => {
  const unsortedRow = (threadId, subject) =>
    row({
      threadId,
      service: "unsorted",
      subject,
      sender: `noreply${threadId}@example.com`,
      person: null,
      noMatchingUser: true,
      needsReply: false,
    });

  const withUnsorted = (threads) =>
    listData(threads, {
      counts: { needsReply: 0 },
      services: [
        { key: "mentorship", needsReply: 1 },
        { key: "recruiting", needsReply: 1 },
        { key: "inquiries", needsReply: 0 },
        { key: "unsorted", needsReply: 0 },
      ],
    });

  let server;
  let successSpy;

  beforeEach(() => {
    server = [
      unsortedRow(31, "Your invoice is ready"),
      unsortedRow(32, "Weekly digest"),
      unsortedRow(33, "Limited time offer"),
    ];
    successSpy = vi.spyOn(toast, "success").mockImplementation(() => {});
    api.listInboxThreads.mockImplementation(async () =>
      withUnsorted([...server]),
    );
    api.getInboxThread.mockImplementation(async (id) => ({
      data: detail({
        ...server.find((t) => t.threadId === id),
        canAssign: false,
        replyAlias: null,
      }),
    }));
    api.deleteInboxThreads.mockImplementation(async (ids) => {
      server = server.filter((t) => !ids.includes(t.threadId));
      return { success: true, message: "", data: { deleted: ids.length } };
    });
  });

  const rowButton = (subject) =>
    screen.queryByRole("button", { name: `Open thread ${subject}` });
  const box = (subject) =>
    screen.getByRole("checkbox", { name: `Select ${subject}` });

  it("shows the Unsorted tab only when the API lists it", async () => {
    api.listInboxThreads.mockResolvedValue(listData([row()]));
    renderAt();
    const services = await screen.findByRole("group", { name: "Services" });
    await within(services).findByRole("button", { name: /^Recruiting/ });
    expect(
      within(services).queryByRole("button", { name: /^Unsorted/ }),
    ).toBeNull();
  });

  it("opens the Unsorted tab and asks for the unsorted service", async () => {
    const router = renderAt();
    fireEvent.click(
      await within(
        await screen.findByRole("group", { name: "Services" }),
      ).findByRole("button", { name: /^Unsorted/ }),
    );
    await waitFor(() =>
      expect(lastListParams()).toEqual({ service: "unsorted" }),
    );
    expect(router.state.location.search).toBe("?service=unsorted");
  });

  it("has no checkboxes or Delete outside Unsorted", async () => {
    api.listInboxThreads.mockResolvedValue(withUnsorted([row()]));
    api.getInboxThread.mockResolvedValue({ data: detail() });
    renderAt("/inbox?service=mentorship");
    await screen.findByRole("button", { name: /Open thread Question/ });
    expect(screen.queryAllByRole("checkbox", { name: /^Select/ })).toEqual([]);
    expect(screen.queryByRole("button", { name: /^Delete/ })).toBeNull();
    open("Question about meeting cadence");
    const pane = await thread();
    await within(pane).findByRole("button", { name: "Archive" });
    expect(within(pane).queryByRole("button", { name: "Delete" })).toBeNull();
  });

  it("deletes the checked conversations after confirming", async () => {
    renderAt("/inbox?service=unsorted");
    await screen.findByRole("button", { name: "Open thread Weekly digest" });
    const del = screen.getByRole("button", { name: "Delete (0)" });
    expect(del).toBeDisabled();
    fireEvent.click(box("Your invoice is ready"));
    fireEvent.click(box("Limited time offer"));
    fireEvent.click(screen.getByRole("button", { name: "Delete (2)" }));

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText("Delete 2 conversations?"),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(
        "They are removed from Purrf. The original emails stay in the Gmail mailbox.",
      ),
    ).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));

    await waitFor(() =>
      expect(successSpy).toHaveBeenCalledWith("Deleted 2 conversations."),
    );
    expect(api.deleteInboxThreads).toHaveBeenCalledWith([31, 33]);
    expect(rowButton("Your invoice is ready")).toBeNull();
    expect(rowButton("Limited time offer")).toBeNull();
    expect(rowButton("Weekly digest")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete (0)" })).toBeDisabled();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("does nothing when the confirmation is cancelled", async () => {
    renderAt("/inbox?service=unsorted");
    await screen.findByRole("button", { name: "Open thread Weekly digest" });
    fireEvent.click(box("Weekly digest"));
    fireEvent.click(screen.getByRole("button", { name: "Delete (1)" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Delete 1 conversation?")).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.deleteInboxThreads).not.toHaveBeenCalled();
    expect(box("Weekly digest")).toBeChecked();
  });

  it("selects every row on the page and clears them again", async () => {
    renderAt("/inbox?service=unsorted");
    await screen.findByRole("button", { name: "Open thread Weekly digest" });
    const all = screen.getByRole("checkbox", {
      name: "Select all on this page",
    });
    fireEvent.click(all);
    expect(screen.getByRole("button", { name: "Delete (3)" })).toBeEnabled();
    expect(box("Weekly digest")).toBeChecked();
    fireEvent.click(all);
    expect(screen.getByRole("button", { name: "Delete (0)" })).toBeDisabled();
  });

  it("clears the open thread when it is deleted", async () => {
    renderAt("/inbox?service=unsorted");
    await screen.findByRole("button", { name: "Open thread Weekly digest" });
    open("Weekly digest");
    await within(await thread()).findByText("Weekly digest");
    fireEvent.click(box("Weekly digest"));
    fireEvent.click(box("Your invoice is ready"));
    fireEvent.click(screen.getByRole("button", { name: "Delete (2)" }));
    fireEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "Delete",
      }),
    );
    // Waited for by text: while the dialog is open the rest of the page is
    // aria-hidden, so a role query misses the thread before it is gone.
    expect(
      await screen.findByText("Select a thread to read it."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Thread" })).toBeNull();
  });

  it("deletes one conversation from its detail", async () => {
    renderAt("/inbox?service=unsorted");
    await screen.findByRole("button", { name: "Open thread Weekly digest" });
    open("Limited time offer");
    const pane = await thread();
    fireEvent.click(
      await within(pane).findByRole("button", { name: "Delete" }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Delete 1 conversation?")).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() =>
      expect(successSpy).toHaveBeenCalledWith("Deleted 1 conversation."),
    );
    expect(api.deleteInboxThreads).toHaveBeenCalledWith([33]);
    expect(rowButton("Limited time offer")).toBeNull();
    expect(screen.queryByRole("region", { name: "Thread" })).toBeNull();
  });

  it("keeps the selection and toasts when the delete fails", async () => {
    api.deleteInboxThreads.mockRejectedValue({
      response: { status: 400 },
      message: "Not an Unsorted thread",
    });
    renderAt("/inbox?service=unsorted");
    await screen.findByRole("button", { name: "Open thread Weekly digest" });
    fireEvent.click(box("Weekly digest"));
    fireEvent.click(box("Your invoice is ready"));
    fireEvent.click(screen.getByRole("button", { name: "Delete (2)" }));
    fireEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "Delete",
      }),
    );
    await waitFor(() =>
      expect(errorSpy).toHaveBeenCalledWith("Not an Unsorted thread"),
    );
    expect(successSpy).not.toHaveBeenCalled();
    expect(rowButton("Weekly digest")).toBeInTheDocument();
    expect(box("Weekly digest")).toBeChecked();
    expect(box("Your invoice is ready")).toBeChecked();
    expect(screen.getByRole("button", { name: "Delete (2)" })).toBeEnabled();
  });

  it("resets the selection when a filter changes", async () => {
    renderAt("/inbox?service=unsorted");
    await screen.findByRole("button", { name: "Open thread Weekly digest" });
    fireEvent.click(box("Weekly digest"));
    expect(screen.getByRole("button", { name: "Delete (1)" })).toBeEnabled();
    fireEvent.click(screen.getByLabelText("Show archived"));
    await waitFor(() => expect(lastListParams().archived).toBe(true));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Delete (0)" })).toBeDisabled(),
    );
    expect(box("Weekly digest")).not.toBeChecked();
  });

  it("transfers out of Unsorted but never offers Unsorted as a target", async () => {
    renderAt("/inbox?service=unsorted");
    await screen.findByRole("button", { name: "Open thread Weekly digest" });
    open("Weekly digest");
    const options = (pane) =>
      within(within(pane).getByLabelText("Transfer to"))
        .getAllByRole("option")
        .map((o) => o.value);
    const pane = await thread();
    await within(pane).findByLabelText("Transfer to");
    expect(options(pane)).toEqual([
      "",
      "mentorship",
      "recruiting",
      "inquiries",
    ]);
  });

  it("offers no Unsorted target when transferring other threads", async () => {
    api.listInboxThreads.mockResolvedValue(withUnsorted([row()]));
    api.getInboxThread.mockResolvedValue({ data: detail() });
    renderAt();
    await screen.findByRole("button", { name: /Open thread Question/ });
    open("Question about meeting cadence");
    const select = await within(await thread()).findByLabelText("Transfer to");
    expect(
      within(select)
        .getAllByRole("option")
        .map((o) => o.value),
    ).toEqual(["", "recruiting", "inquiries"]);
  });
});
