import { useEffect, useMemo, useState, useCallback } from "react";
import { getCodeStats } from "@/api/dataSearchApi";
import Table from "@/components/common/Table";
import { codeReportNote, codeWeeksRange } from "@/utils/codeWeeks";
import { useViewerTimezone } from "@/hooks/useViewerTimezone";

// Every count is Gerrit changes and GitHub pull requests added together.
const INCLUDES_GERRIT = "Includes Gerrit CLs";

const COLUMNS = [
  { header: "LDAP", accessor: "ldap", sortable: true },
  {
    header: "PR MERGED",
    accessor: "merged",
    sortable: true,
    title: INCLUDES_GERRIT,
  },
  {
    header: "LOC MERGED",
    accessor: "loc_merged",
    sortable: true,
    title: INCLUDES_GERRIT,
  },
  {
    header: "PR REVIEWED",
    accessor: "reviewed",
    sortable: true,
    title: INCLUDES_GERRIT,
  },
  {
    header: "PR UNDER REVIEW (TODAY)",
    accessor: "under_review",
    sortable: true,
    title: "GitHub only: open, non-draft pull requests right now",
  },
  {
    header: "PR CLOSED",
    accessor: "closed",
    sortable: true,
    title: INCLUDES_GERRIT,
  },
];

const toRows = (dict = {}) =>
  Object.entries(dict).map(([ldap, v]) => ({
    ldap,
    merged: Number(v?.merged ?? 0),
    loc_merged: Number(v?.loc_merged ?? 0),
    reviewed: Number(v?.reviewed ?? 0),
    under_review: v?.under_review == null ? "N/A" : Number(v?.under_review),
    closed: Number(v?.closed ?? 0),
  }));

/**
 * CodeReportTable
 *
 * Code activity per person in a sortable table: Gerrit changes and GitHub
 * pull requests counted together, labelled as pull requests.
 *
 * Fetches only when both dates are set and at least one ldap is chosen.
 * "Under review" is a count of right now, so it reads N/A for a range that
 * does not end today. When the range is not whole weeks, a line above the
 * table says which weeks the counts cover.
 *
 * @component
 * @param {Object} props - Component props
 * @param {Object} props.codeReportProps - Wrapper for the report parameters.
 * @param {Object} props.codeReportProps.searchParams - What to fetch:
 * - ldaps - LDAP identifiers.
 * - startDate - Start date (YYYY-MM-DD).
 * - endDate - End date (YYYY-MM-DD).
 * - repos - Optional repositories; omitted for every repository.
 *
 * @returns {JSX.Element} The table, or a loading, error or empty message.
 */
export default function CodeReportTable({ codeReportProps }) {
  const sp = codeReportProps?.searchParams ?? {};
  const { ldaps = [], startDate, endDate, repos } = sp;

  const [rows, setRows] = useState([]);
  // The whole weeks the counts cover, as the backend gave them.
  const [codeWeekInfo, setCodeWeekInfo] = useState(null);
  const viewerTimezone = useViewerTimezone();
  const codeWeeks =
    codeWeekInfo && codeWeeksRange({ ...codeWeekInfo, tz: viewerTimezone });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [sort, setSort] = useState({ key: null, direction: "asc" });

  useEffect(() => {
    let alive = true;

    const hasDates = !!(startDate && endDate);
    const hasLdaps = Array.isArray(ldaps) && ldaps.length > 0;

    if (!hasDates || !hasLdaps) {
      setRows([]);
      setCodeWeekInfo(null);
      setError(null);
      setLoading(false);
      return () => {
        alive = false;
      };
    }

    (async () => {
      setLoading(true);
      setError(null);
      try {
        const resp = await getCodeStats({ ldaps, startDate, endDate, repos });
        if (!alive) return;
        setRows(toRows(resp?.data));
        // Every row carries the same weeks.
        const first = Object.values(resp?.data ?? {})[0];
        setCodeWeekInfo({
          startDate,
          endDate,
          weekStart: first?.code_week_start,
          weekEnd: first?.code_week_end,
        });
      } catch (e) {
        if (!alive) return;
        setError(
          e?.response?.data?.message ||
            e?.message ||
            "Failed to fetch code stats",
        );
      } finally {
        if (alive) setLoading(false);
      }
    })();

    return () => {
      alive = false;
    };
  }, [startDate, endDate, repos, ldaps]);

  const handleSort = useCallback((key) => {
    setSort((prev) => ({
      key,
      direction: prev.key === key && prev.direction === "asc" ? "desc" : "asc",
    }));
  }, []);

  const sortedRows = useMemo(() => {
    if (!sort.key) return rows;
    const dir = sort.direction === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const av = a[sort.key];
      const bv = b[sort.key];

      if (typeof av === "number" && typeof bv === "number") {
        if (av === bv) return 0;
        return (av < bv ? -1 : 1) * dir;
      }
      const sa = String(av ?? "").toLowerCase();
      const sb = String(bv ?? "").toLowerCase();
      if (sa === sb) return 0;
      return (sa < sb ? -1 : 1) * dir;
    });
  }, [rows, sort]);

  const displayRows = useMemo(
    () =>
      sortedRows.map((r) => ({
        ...r,
        merged: r.merged.toLocaleString(),
        loc_merged: r.loc_merged.toLocaleString(),
        reviewed: r.reviewed.toLocaleString(),
        under_review: r.under_review.toLocaleString(),
        closed: r.closed.toLocaleString(),
      })),
    [sortedRows],
  );

  if (loading) return <div className="loading">Loading code stats…</div>;
  if (error) return <div className="error">{error}</div>;
  if (!rows.length) return <div className="no-data">No data.</div>;

  return (
    <>
      {codeWeeks && (
        <p
          className="m-0 mb-2 text-xs text-muted-foreground"
          data-testid="code-weeks-note"
        >
          {codeReportNote(codeWeeks)}
        </p>
      )}
      <Table
        columns={COLUMNS}
        data={displayRows}
        onSort={handleSort}
        sortColumn={sort.key}
        sortDirection={sort.direction}
      />
    </>
  );
}
