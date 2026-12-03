import { Link } from "react-router-dom";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import ChecklistRow from "@/pages/PersonalDashboard/components/ChecklistRow";
import { RowState } from "@/pages/PersonalDashboard/utils/mentorshipBannerState";
import {
  RESIDENCY_COPY as COPY,
  buildResidencyRows,
} from "@/pages/PersonalDashboard/utils/residencyChecklist";

/**
 * The Residency checklist on the personal dashboard: the two employment
 * courses and a mentee application, each with its own button, done in any
 * order. Shown only to interns, and only until all three are done.
 *
 * @param {Object} props
 * @param {boolean} props.isIntern - Whether the viewer is in the interns
 *   group.
 * @param {boolean} props.isLoading - Whether the data it reads is still
 *   loading; nothing renders until it is not.
 * @param {Array<Object>} props.training - The viewer's training rows.
 * @param {Array<Object>} props.applications - Their submitted applications.
 * @param {Array<Object>} props.drafts - Their unsubmitted drafts.
 * @param {Array<Object>} props.openJobs - The postings open to applications.
 * @returns {JSX.Element|null}
 */
export default function ResidencyCard({
  isIntern = false,
  isLoading = false,
  training = [],
  applications = [],
  drafts = [],
  openJobs = [],
}) {
  if (!isIntern || isLoading) return null;

  const rows = buildResidencyRows({ training, applications, drafts, openJobs });
  if (rows.every((r) => r.state === RowState.DONE)) return null;

  return (
    <Card
      className="border-gray-200 bg-white shadow-sm"
      data-testid="residency-card"
    >
      <CardHeader className="pb-0">
        <CardTitle className="text-xl font-bold leading-none text-purple-900">
          {COPY.title}
        </CardTitle>
        <p className="m-0 text-sm text-slate-600">{COPY.lead}</p>
      </CardHeader>
      <CardContent className="pt-0">
        <ul aria-label={COPY.checklistLabel} className="m-0 list-none p-0">
          {rows.map((row) => (
            <ChecklistRow
              key={row.key}
              testId={`residency-row-${row.key}`}
              row={row}
              action={
                row.action && (
                  <Button
                    asChild
                    size="sm"
                    className="bg-[#6035F3] text-white hover:bg-[#4B23D1]"
                  >
                    <Link to={row.action.to}>{row.action.label}</Link>
                  </Button>
                )
              }
            />
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
