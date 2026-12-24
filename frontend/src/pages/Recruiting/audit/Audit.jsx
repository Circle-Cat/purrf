import { useCallback, useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
} from "@/components/ui/chart";
import DateRangePicker from "@/components/common/DateRangePicker";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import LoadGate from "@/pages/Recruiting/components/LoadGate";
import { getAuditOverview } from "@/api/recruitingApi";
import { useViewerTimezone } from "@/hooks/useViewerTimezone";
import { todayYmdInTz } from "@/utils/dateTime";
import { STAGE_COLORS } from "@/pages/Recruiting/audit/auditColors";
import { stageLabel } from "@/pages/Recruiting/board/stageFormat";

/** Stages in funnel order, then the terminal outcomes — the order bars
 * stack in, and the order the legend lists them. Employment and activity
 * postings render as separate sections: activity postings have no offer
 * step, and their `hired` stage is labeled "Admitted". */
const STAGE_ORDERS = {
  employment: [
    "recruiter_screening",
    "behavioral",
    "tech",
    "board_review",
    "offer",
    "hired",
    "rejected",
    "offer_declined",
    "blacklisted",
  ],
  activity: [
    "recruiter_screening",
    "behavioral",
    "tech",
    "board_review",
    "hired",
    "rejected",
    "blacklisted",
  ],
};

/**
 * Reshape `stageBreakdown` rows into one object per job with a key per
 * stage, the shape Recharts' `BarChart` expects for a stacked bar.
 *
 * @param {{jobId: number, jobTitle: string, stage: string, count: number}[]} rows
 * @returns {{jobTitle: string, [stage: string]: number|string}[]}
 */
function toStageChartData(rows) {
  const byJob = new Map();
  for (const row of rows) {
    if (!byJob.has(row.jobId)) {
      byJob.set(row.jobId, { jobTitle: row.jobTitle });
    }
    byJob.get(row.jobId)[row.stage] = row.count;
  }
  return [...byJob.values()];
}

const STAGE_CHART_CONFIGS = Object.fromEntries(
  Object.entries(STAGE_ORDERS).map(([kind, stages]) => [
    kind,
    Object.fromEntries(
      stages.map((stage) => [
        stage,
        { label: stageLabel(stage, kind), color: STAGE_COLORS[stage] },
      ]),
    ),
  ]),
);

/**
 * One posting kind's stage-breakdown chart and supporting job x stage
 * table. Employment and activity postings are rendered as separate
 * sections because their stage sets differ (activity has no offer step)
 * and their terminal-success labels differ (Hired vs Admitted).
 *
 * @param {{
 *   kind: "employment"|"activity",
 *   title: string,
 *   rows: {jobId: number, jobTitle: string, stage: string, count: number}[],
 * }} props
 */
const StageBreakdownSection = ({ kind, title, rows }) => {
  const stages = STAGE_ORDERS[kind];

  // One table row per job, a count per stage, so jobs compare down a column.
  const tableRows = useMemo(() => {
    const byJob = new Map();
    for (const row of rows) {
      if (!byJob.has(row.jobId)) {
        byJob.set(row.jobId, {
          jobId: row.jobId,
          jobTitle: row.jobTitle,
          counts: {},
          total: 0,
        });
      }
      const job = byJob.get(row.jobId);
      job.counts[row.stage] = row.count;
      job.total += row.count;
    }
    return [...byJob.values()].sort((a, b) => a.jobId - b.jobId);
  }, [rows]);

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-medium text-slate-600">
            Stage breakdown by job — {title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <ChartContainer
            config={STAGE_CHART_CONFIGS[kind]}
            role="img"
            aria-label={`Stage breakdown chart — ${title}`}
          >
            <BarChart data={toStageChartData(rows)}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="jobTitle" tickLine={false} axisLine={false} />
              <YAxis tickLine={false} axisLine={false} allowDecimals={false} />
              <ChartTooltip content={<ChartTooltipContent />} />
              <ChartLegend content={<ChartLegendContent />} />
              {stages.map((stage) => (
                <Bar
                  key={stage}
                  dataKey={stage}
                  stackId="stage"
                  fill={STAGE_COLORS[stage]}
                  radius={0}
                />
              ))}
            </BarChart>
          </ChartContainer>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-medium text-slate-600">
            Stage breakdown — {title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Job</TableHead>
                {stages.map((stage) => (
                  <TableHead key={stage} className="text-right">
                    {stageLabel(stage, kind)}
                  </TableHead>
                ))}
                <TableHead className="text-right">Total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {tableRows.map((job) => (
                <TableRow key={job.jobId}>
                  <TableCell>{job.jobTitle}</TableCell>
                  {stages.map((stage) => (
                    <TableCell
                      key={stage}
                      className={cn(
                        "text-right tabular-nums",
                        !job.counts[stage] && "text-slate-400",
                      )}
                    >
                      {job.counts[stage] ?? 0}
                    </TableCell>
                  ))}
                  <TableCell className="text-right font-medium tabular-nums">
                    {job.total}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </>
  );
};

/**
 * Cross-posting recruiting audit page: open-positions KPI, a date-range +
 * job multi-select filter bar, a per-job stage-breakdown chart, and a
 * supporting job x stage table.
 *
 * Gated by `RECRUITING_AUDIT_READ` at the route level (see App.jsx) — this
 * component assumes the caller already holds that permission.
 */
const Audit = () => {
  // Dates are taken in the viewer's profile zone: today's cap on the
  // picker, and the days the server counts submissions on.
  const viewerTimezone = useViewerTimezone();
  const today = viewerTimezone ? todayYmdInTz(viewerTimezone) : "";
  // This month so far, as on the dashboard.
  const defaultStart = today ? `${today.slice(0, 8)}01` : "";
  const defaultEnd = today;

  // An empty date leaves that end of the range open; both empty is all time.
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  // Remounts the picker so "All time" clears its inputs.
  const [pickerKey, setPickerKey] = useState(0);
  const [selectedJobIds, setSelectedJobIds] = useState(null); // null until jobs load
  const [overview, setOverview] = useState(null);
  // The latest read failed: the figures held, if any, answer an earlier
  // range or job selection, not the one on screen.
  const [loadError, setLoadError] = useState(false);

  const fetchOverview = useCallback(
    async (jobIds, start, end) => {
      setLoadError(false);
      let data;
      try {
        ({ data } = await getAuditOverview({
          startDate: start || undefined,
          endDate: end || undefined,
          jobIds: jobIds ?? [],
          timeZone: viewerTimezone,
        }));
      } catch (err) {
        console.error("Failed to load the recruiting audit", err);
        setLoadError(true);
        return;
      }
      setOverview(data);
      if (jobIds === null) {
        // First load: default the selector to only currently-published jobs.
        setSelectedJobIds(
          data.jobs.filter((j) => j.status === "published").map((j) => j.id),
        );
      }
    },
    [viewerTimezone],
  );

  useEffect(() => {
    if (!viewerTimezone) return;
    setStartDate(defaultStart);
    setEndDate(defaultEnd);
    fetchOverview(null, defaultStart, defaultEnd);
  }, [viewerTimezone, defaultStart, defaultEnd, fetchOverview]);

  const handleDateChange = ({ startDate: s, endDate: e }) => {
    setStartDate(s);
    setEndDate(e);
    if (selectedJobIds !== null) fetchOverview(selectedJobIds, s, e);
  };

  const showAllTime = () => {
    setStartDate("");
    setEndDate("");
    setPickerKey((key) => key + 1);
    if (selectedJobIds !== null) fetchOverview(selectedJobIds, "", "");
  };

  const toggleJob = (jobId, checked) => {
    const next = checked
      ? [...(selectedJobIds ?? []), jobId]
      : (selectedJobIds ?? []).filter((id) => id !== jobId);
    setSelectedJobIds(next);
    fetchOverview(next, startDate, endDate);
  };

  // Selected jobs' stage rows, split by posting kind — employment and
  // activity render as separate sections (see StageBreakdownSection).
  const stageBreakdownByKind = useMemo(() => {
    const kindByJobId = new Map(
      (overview?.jobs ?? []).map((job) => [job.id, job.kind]),
    );
    const split = { employment: [], activity: [] };
    for (const row of overview?.stageBreakdown ?? []) {
      if (!(selectedJobIds ?? []).includes(row.jobId)) continue;
      split[kindByJobId.get(row.jobId)]?.push(row);
    }
    return split;
  }, [overview, selectedJobIds]);

  const retry = () =>
    selectedJobIds === null
      ? fetchOverview(null, defaultStart, defaultEnd)
      : fetchOverview(selectedJobIds, startDate, endDate);

  if (!overview || selectedJobIds === null) {
    return (
      <LoadGate
        error={loadError}
        errorMessage="Couldn't load the recruiting audit."
        onRetry={retry}
      />
    );
  }

  const sections = [
    { kind: "employment", title: "Employment" },
    { kind: "activity", title: "Activity" },
  ].filter(({ kind }) => stageBreakdownByKind[kind].length > 0);

  return (
    <div className="flex flex-col gap-6 p-6">
      <div className="flex flex-col gap-1">
        <h1 className="m-0 text-xl font-semibold text-slate-900">
          Recruiting Audit
        </h1>
        <p className="m-0 text-sm text-slate-500">
          Applications submitted in the chosen dates, counted by the stage each
          one is in now. Dates are in {viewerTimezone}.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-medium text-slate-600">
            Open positions: {overview.openPositionsCount}
          </CardTitle>
        </CardHeader>
      </Card>

      <div className="flex flex-wrap items-start gap-6">
        <div className="flex items-center gap-2.5">
          {/* Seeded from the range held, not this month, so a remount
              after "All time" comes back empty. */}
          <DateRangePicker
            key={pickerKey}
            defaultStartDate={startDate}
            defaultEndDate={endDate}
            today={today || undefined}
            onChange={handleDateChange}
          />
          <Button
            variant="outline"
            size="sm"
            onClick={showAllTime}
            disabled={!startDate && !endDate}
          >
            All time
          </Button>
        </div>
        <div className="flex flex-wrap gap-3">
          {overview.jobs.map((job) => (
            <Label key={job.id} className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={selectedJobIds.includes(job.id)}
                onCheckedChange={(checked) => toggleJob(job.id, !!checked)}
                aria-label={job.title}
              />
              {job.title}
            </Label>
          ))}
        </div>
      </div>

      {loadError ? (
        <div className="flex flex-col items-start gap-3">
          <p className="m-0 text-sm text-slate-500">
            Couldn't load the figures for this range and these jobs.
          </p>
          <Button onClick={retry}>Retry</Button>
        </div>
      ) : sections.length === 0 ? (
        <p className="m-0 text-sm text-slate-500">
          No applications from the selected jobs in this range.
        </p>
      ) : (
        sections.map(({ kind, title }) => (
          <StageBreakdownSection
            key={kind}
            kind={kind}
            title={title}
            rows={stageBreakdownByKind[kind]}
          />
        ))
      )}
    </div>
  );
};

export default Audit;
