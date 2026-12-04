import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ROUTE_PATHS } from "@/constants/RoutePaths";
import CompanyHolidaysDialog from "@/pages/Leave/components/CompanyHolidaysDialog";
import FileLeaveDialog from "@/pages/Leave/components/FileLeaveDialog";
import { useMyLeaveRequests } from "@/pages/Leave/hooks/useMyLeaveRequests";
import { useLeaveEnabled } from "@/pages/Leave/hooks/useLeaveEnabled";

/**
 * One figure in the card.
 *
 * Rendered exactly as the server sent it. The days underneath are the one
 * derived number here, and it is presentation: eight hours is a day by policy,
 * and nothing downstream reads it.
 *
 * @param {{label: string, hours: string, hint: string, isRed?: boolean}} props
 */
const Stat = ({ label, hours, hint, isRed = false }) => (
  <div className="min-w-0">
    <p className="m-0 text-xs uppercase tracking-wide text-muted-foreground">
      {label}
    </p>
    <p
      className={`m-0 mt-1 text-2xl font-semibold tabular-nums ${
        isRed ? "text-rose-600" : ""
      }`}
    >
      {`${hours}h`}
    </p>
    <p className="m-0 mt-0.5 text-xs text-muted-foreground">{hint}</p>
  </div>
);

/**
 * TimeOffCard
 *
 * The leave feature's presence on the personal dashboard, for the people the
 * leave system covers: three figures answering "what can I spend" and the
 * things they come here to do. Everybody else gets no card -- 0.00h under
 * Available would read as "my leave is zero". Approving is in Leave
 * management, not here.
 *
 * The card never grows. Requesting and the holiday list open in dialogs, and
 * the history is a page of its own, because a dashboard card that expands into
 * a long list stops being a dashboard card.
 *
 * Available is the balance less the hours undecided requests already hold, so
 * it cannot say somebody can afford leave that filing would then flag. All
 * three figures come from the server; the only arithmetic here is hours into
 * days for the hint.
 *
 * The figures belong to the dashboard, so a filed request reports back through
 * `onFiled` for them to be fetched again.
 *
 * A failed coverage check hides the card like "not covered" does: most people
 * on the dashboard are outside the leave population, and a failure must not
 * show them a card.
 *
 * @param {{
 *   isCovered: boolean,
 *   availableHours: string|null,
 *   pendingHours: string|null,
 *   usedHours: string|null,
 *   approverName?: string|null,
 *   approverLdap?: string|null,
 *   approverProblem?: string|null,
 *   onFiled?: () => void,
 * }} props
 */
const TimeOffCard = ({
  isCovered,
  availableHours,
  pendingHours,
  usedHours,
  approverName = null,
  approverLdap = null,
  approverProblem = null,
  onFiled,
}) => {
  const navigate = useNavigate();
  const { isEnabled } = useLeaveEnabled();
  const { isSaving, saveError, file } = useMyLeaveRequests({
    enabled: isCovered,
  });

  const fileAndRefresh = async (payload) => {
    const saved = await file(payload);
    if (saved) onFiled?.();
    return saved;
  };
  const [isFiling, setIsFiling] = useState(false);
  const [isViewingHolidays, setIsViewingHolidays] = useState(false);

  if (!isCovered) return null;

  const asDays = (hours) => `${(Number(hours) / 8).toFixed(1)} days`;

  return (
    <Card className="border-gray-200 shadow-sm">
      <CardHeader>
        <CardTitle className="text-lg font-semibold">Time off</CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="grid grid-cols-3 gap-6">
          <Stat
            label="Available"
            hours={availableHours ?? "0.00"}
            hint={asDays(availableHours ?? 0)}
            isRed={Number(availableHours) < 0}
          />
          <Stat
            label="Pending"
            hours={pendingHours ?? "0.00"}
            hint="Requested, not yet decided"
          />
          <Stat
            label="Used"
            hours={usedHours ?? "0.00"}
            hint="Approved and taken this year"
          />
        </div>

        <div className="flex flex-wrap gap-2">
          <Button onClick={() => setIsFiling(true)}>Request time off</Button>
          <Button variant="outline" onClick={() => setIsViewingHolidays(true)}>
            Company holidays
          </Button>
          <Button
            variant="outline"
            onClick={() => navigate(ROUTE_PATHS.LEAVE_REQUESTS)}
          >
            My requests
          </Button>

          {isEnabled && (
            <Button
              variant="outline"
              onClick={() => navigate(ROUTE_PATHS.LEAVE_BALANCE_HISTORY)}
            >
              Balance history
            </Button>
          )}
        </div>
      </CardContent>

      <FileLeaveDialog
        isOpen={isFiling}
        isSaving={isSaving}
        saveError={saveError}
        onClose={() => setIsFiling(false)}
        onSubmit={fileAndRefresh}
        approverName={approverName}
        approverLdap={approverLdap}
        approverProblem={approverProblem}
      />
      <CompanyHolidaysDialog
        isOpen={isViewingHolidays}
        onClose={() => setIsViewingHolidays(false)}
      />
    </Card>
  );
};

export default TimeOffCard;
