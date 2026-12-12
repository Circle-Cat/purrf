import {
  render,
  screen,
  waitFor,
  fireEvent,
  within,
} from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("@/api/dataSearchApi", () => ({
  getCodeStats: vi.fn(),
}));

vi.mock("@/components/common/Table", () => ({
  __esModule: true,
  default: ({ columns, data, onSort }) => (
    <table aria-label="code-table">
      <thead>
        <tr>
          {columns.map((c) => (
            <th key={c.accessor} title={c.title}>
              <button type="button" onClick={() => onSort(c.accessor)}>
                {c.header}
              </button>
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {data.map((row, idx) => (
          <tr key={idx}>
            {columns.map((c) => (
              <td key={c.accessor} data-col={c.accessor}>
                {row[c.accessor]}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  ),
}));

import { getCodeStats } from "@/api/dataSearchApi";
import CodeReportTable from "@/pages/DataSearch/components/CodeReportTable";

describe("CodeReportTable", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows 'No data.' and does not call API when inputs are not ready", async () => {
    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: [],
            startDate: "",
            endDate: "",
          },
        }}
      />,
    );

    expect(await screen.findByText(/No data\./i)).toBeInTheDocument();
    expect(getCodeStats).not.toHaveBeenCalled();
  });

  it("says which days the counts cover when they are not the range picked", async () => {
    getCodeStats.mockResolvedValueOnce({
      data: {
        alice: {
          merged: 1,
          code_covered_start: "2026-11-30T00:00:00+00:00",
          code_covered_end: "2026-12-06T23:59:59.999999+00:00",
        },
      },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice"],
            startDate: "2026-12-01",
            endDate: "2026-12-03",
            timeZone: "Asia/Shanghai",
          },
        }}
      />,
    );

    expect(await screen.findByTestId("code-weeks-note")).toHaveTextContent(
      "Code counts cover Nov 30, 2026 08:00 – Dec 7, 2026 08:00 (Asia/Shanghai), where some weeks can only be counted whole.",
    );
  });

  it("ends the note at the zone's midnight when only older weeks are whole", async () => {
    getCodeStats.mockResolvedValueOnce({
      data: {
        alice: {
          merged: 1,
          code_covered_start: "2026-08-31T00:00:00+00:00",
          code_covered_end: "2026-12-06T23:59:59.999999+08:00",
        },
      },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice"],
            startDate: "2026-09-02",
            endDate: "2026-12-06",
            timeZone: "Asia/Shanghai",
          },
        }}
      />,
    );

    expect(await screen.findByTestId("code-weeks-note")).toHaveTextContent(
      "Code counts cover Aug 31, 2026 08:00 – Dec 7, 2026 00:00 (Asia/Shanghai), where some weeks can only be counted whole.",
    );
  });

  it("says nothing about weeks when the counts cover the days picked", async () => {
    getCodeStats.mockResolvedValueOnce({
      data: {
        alice: {
          merged: 1,
          code_covered_start: "2026-11-30T00:00:00+08:00",
          code_covered_end: "2026-12-06T23:59:59.999999+08:00",
        },
      },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice"],
            startDate: "2026-11-30",
            endDate: "2026-12-06",
            timeZone: "Asia/Shanghai",
          },
        }}
      />,
    );

    expect(await screen.findByRole("table")).toBeInTheDocument();
    expect(screen.queryByTestId("code-weeks-note")).not.toBeInTheDocument();
  });

  it("calls API when ready and renders rows (dict payload in resp.data)", async () => {
    getCodeStats.mockResolvedValueOnce({
      data: {
        alice: {
          merged: 12,
          under_review: 3,
          loc_merged: 1234,
          closed: 1,
          reviewed: 8,
        },
        bob: {
          merged: 4,
          under_review: 7,
          loc_merged: 56789,
          closed: 0,
          reviewed: 2,
        },
      },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice", "bob"],
            startDate: "2025-09-01",
            endDate: "2025-09-21",
            timeZone: "America/Los_Angeles",
          },
        }}
      />,
    );

    expect(screen.getByText(/Loading code stats/i)).toBeInTheDocument();

    const table = await screen.findByRole("table", { name: /code-table/i });
    expect(table).toBeInTheDocument();

    expect(getCodeStats).toHaveBeenCalledTimes(1);
    expect(getCodeStats).toHaveBeenCalledWith({
      ldaps: ["alice", "bob"],
      startDate: "2025-09-01",
      endDate: "2025-09-21",
      repos: undefined,
      timeZone: "America/Los_Angeles",
    });

    // Spot-check formatted number appears (locale-safe matcher)
    expect(
      screen.getAllByText(/1,?234/).length > 0 ||
        screen.getAllByText("1234").length > 0,
    ).toBe(true);
  });

  it("accepts { data: { alice: {...}, bob: {...} } } and renders rows", async () => {
    getCodeStats.mockResolvedValueOnce({
      data: {
        alice: {
          merged: 1,
          under_review: 0,
          loc_merged: 10,
          closed: 0,
          reviewed: 2,
        },
        bob: {
          merged: 5,
          under_review: 1,
          loc_merged: 2000,
          closed: 0,
          reviewed: 3,
        },
      },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice", "bob"],
            startDate: "2025-09-01",
            endDate: "2025-09-21",
            repos: ["purrf/backend"],
          },
        }}
      />,
    );

    const table = await screen.findByRole("table", { name: /code-table/i });
    const rows = within(table).getAllByRole("row").slice(1);

    const row1 = within(rows[0]).getAllByRole("cell");
    const row2 = within(rows[1]).getAllByRole("cell");

    expect(row1[0]).toHaveTextContent(/(alice|bob)/i);
    expect(row2[0]).toHaveTextContent(/(alice|bob)/i);

    // Spot-check formatted numbers exist
    expect(
      screen.getAllByText(/2,?000/).length > 0 ||
        screen.getAllByText("2000").length > 0,
    ).toBe(true);
  });

  it("sends the chosen repos and puts each field in its own column", async () => {
    getCodeStats.mockResolvedValueOnce({
      data: {
        alice: {
          merged: 11,
          loc_merged: 22,
          reviewed: 33,
          under_review: 44,
          closed: 55,
        },
      },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice"],
            startDate: "2025-09-01",
            endDate: "2025-09-21",
            repos: ["circlecat/purrf", "purrf/backend"],
            timeZone: "America/Los_Angeles",
          },
        }}
      />,
    );

    const table = await screen.findByRole("table", { name: /code-table/i });

    expect(getCodeStats).toHaveBeenCalledWith({
      ldaps: ["alice"],
      startDate: "2025-09-01",
      endDate: "2025-09-21",
      repos: ["circlecat/purrf", "purrf/backend"],
      timeZone: "America/Los_Angeles",
    });

    const headers = within(table)
      .getAllByRole("columnheader")
      .map((th) => th.textContent);
    expect(headers).toEqual([
      "LDAP",
      "PR MERGED",
      "LOC MERGED",
      "PR REVIEWED",
      "PR UNDER REVIEW (TODAY)",
      "PR CLOSED",
    ]);

    const cell = (col) => table.querySelector(`td[data-col="${col}"]`);
    expect(cell("ldap")).toHaveTextContent("alice");
    expect(cell("merged")).toHaveTextContent("11");
    expect(cell("loc_merged")).toHaveTextContent("22");
    expect(cell("reviewed")).toHaveTextContent("33");
    expect(cell("under_review")).toHaveTextContent("44");
    expect(cell("closed")).toHaveTextContent("55");
  });

  it("shows N/A when under_review is null", async () => {
    getCodeStats.mockResolvedValueOnce({
      data: {
        alice: {
          merged: 2,
          loc_merged: 30,
          reviewed: 4,
          under_review: null,
          closed: 1,
        },
      },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice"],
            startDate: "2025-09-01",
            endDate: "2025-09-21",
          },
        }}
      />,
    );

    const table = await screen.findByRole("table", { name: /code-table/i });
    expect(
      table.querySelector('td[data-col="under_review"]'),
    ).toHaveTextContent("N/A");
  });

  it("explains in header hover text what each count includes", async () => {
    getCodeStats.mockResolvedValueOnce({
      data: {
        alice: {
          merged: 2,
          loc_merged: 30,
          reviewed: 4,
          under_review: 0,
          closed: 1,
        },
      },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice"],
            startDate: "2025-09-01",
            endDate: "2025-09-21",
          },
        }}
      />,
    );

    await screen.findByRole("table", { name: /code-table/i });

    const headerOf = (name) =>
      screen.getByRole("button", { name }).closest("th");
    expect(headerOf(/PR MERGED/i)).toHaveAttribute(
      "title",
      "Includes Gerrit CLs",
    );
    expect(headerOf(/PR UNDER REVIEW/i)).toHaveAttribute(
      "title",
      "GitHub only: open, non-draft pull requests right now",
    );
    expect(headerOf(/^LDAP$/)).not.toHaveAttribute("title");
  });

  it("falls back to a generic message when the error has none", async () => {
    getCodeStats.mockRejectedValueOnce({});

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice"],
            startDate: "2025-09-01",
            endDate: "2025-09-21",
          },
        }}
      />,
    );

    expect(
      await screen.findByText("Failed to fetch code stats"),
    ).toBeInTheDocument();
  });

  it("surfaces backend error message", async () => {
    getCodeStats.mockRejectedValueOnce({
      response: { data: { message: "Backend exploded" } },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice"],
            startDate: "2025-09-01",
            endDate: "2025-09-21",
          },
        }}
      />,
    );

    const err = await screen.findByText(/Backend exploded/i);
    expect(err).toBeInTheDocument();
  });

  it("sorts when header buttons are clicked (ascending then descending)", async () => {
    getCodeStats.mockResolvedValueOnce({
      data: {
        charlie: {
          merged: 7,
          under_review: 0,
          loc_merged: 99,
          closed: 0,
          reviewed: 1,
        },
        alice: {
          merged: 12,
          under_review: 0,
          loc_merged: 100,
          closed: 0,
          reviewed: 1,
        },
        bob: {
          merged: 4,
          under_review: 0,
          loc_merged: 101,
          closed: 0,
          reviewed: 1,
        },
      },
    });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["alice", "bob", "charlie"],
            startDate: "2025-09-01",
            endDate: "2025-09-21",
          },
        }}
      />,
    );

    const table = await screen.findByRole("table", { name: /code-table/i });

    // ASC by PR MERGED
    const mergedHeaderBtn = screen.getByRole("button", {
      name: /PR MERGED/i,
    });
    fireEvent.click(mergedHeaderBtn);

    await waitFor(() => {
      const bodyRows = within(table).getAllByRole("row").slice(1);
      const firstRow = within(bodyRows[0]).getAllByRole("cell");
      expect(firstRow[0]).toHaveTextContent("bob"); // 4 is smallest
    });

    // DESC by PR MERGED
    fireEvent.click(mergedHeaderBtn);

    await waitFor(() => {
      const bodyRows = within(table).getAllByRole("row").slice(1);
      const firstRow = within(bodyRows[0]).getAllByRole("cell");
      expect(firstRow[0]).toHaveTextContent("alice"); // 12 is largest
    });
  });

  it("handles 'No data.' state when fetch returns empty", async () => {
    getCodeStats.mockResolvedValueOnce({ data: {} });

    render(
      <CodeReportTable
        codeReportProps={{
          searchParams: {
            ldaps: ["nobody"],
            startDate: "2025-09-01",
            endDate: "2025-09-21",
          },
        }}
      />,
    );

    const noData = await screen.findByText(/No data\./i);
    expect(noData).toBeInTheDocument();
  });
});
