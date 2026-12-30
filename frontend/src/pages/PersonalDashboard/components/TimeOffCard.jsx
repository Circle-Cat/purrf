import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ROUTE_PATHS } from "@/constants/RoutePaths";
import { LEAVE_REGION } from "@/constants/LeaveRequest";
import CompanyHolidaysDialog from "@/pages/Leave/components/CompanyHolidaysDialog";
import { useLeaveEnabled } from "@/pages/Leave/hooks/useLeaveEnabled";
import { formatAmount } from "@/pages/Leave/utils/leaveDates";

/**
 * One figure in the card.
 *
 * @param {{label: string, value: string, hint: string, isRed?: boolean}} props
 */
const Stat = ({ label, value, hint, isRed = false }) => (
  <div className="min-w-0">
    <p className="m-0 text-xs uppercase tracking-wide text-muted-foreground">
      {label}
    </p>
    <p
      className={`m-0 mt-1 text-2xl font-semibold tabular-nums ${
        isRed ? "text-rose-600" : ""
      }`}
    >
      {value}
    </p>
    <p className="m-0 mt-0.5 text-xs text-muted-foreground">{hint}</p>
  </div>
);

/**
 * TimeOffCard
 *
 * The leave feature's presence on the personal dashboard, for the people the
 * leave system covers: three figures answering "what can I spend" and the way
 * into the rest. Everybody else gets no card -- 0.00h under Available would
 * read as "my leave is zero". Approving is in Leave management, not here.
 *
 * Filing a request starts from My requests, next to the requests it adds to;
 * the holiday list opens in a dialog, and the history is a page of its own,
 * because a dashboard card that expands into a long list stops being a
 * dashboard card.
 *
 * Available is the balance less the hours undecided requests already hold, so
 * it cannot say somebody can afford leave that filing would then flag. All
 * three figures come from the server; the only arithmetic here is hours into
 * days, for the hint in China and for the figures in the United States, where
 * leave is counted in whole days.
 *
 * A failed coverage check hides the card like "not covered" does: most people
 * on the dashboard are outside the leave population, and a failure must not
 * show them a card.
 *
 * @param {{
 *   isCovered: boolean,
 *   region?: string,
 *   availableHours: string|null,
 *   pendingHours: string|null,
 *   usedHours: string|null,
 * }} props
 */
const TimeOffCard = ({
  isCovered,
  region = LEAVE_REGION.CN,
  availableHours,
  pendingHours,
  usedHours,
}) => {
  const navigate = useNavigate();
  const { isEnabled } = useLeaveEnabled();
  const [isViewingHolidays, setIsViewingHolidays] = useState(false);

  if (!isCovered) return null;

  const isUs = region === LEAVE_REGION.US;
  const figure = (hours) =>
    isUs ? formatAmount(hours ?? 0, region) : `${hours ?? "0.00"}h`;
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
            value={figure(availableHours)}
            hint={
              isUs ? "Paid days left this year" : asDays(availableHours ?? 0)
            }
            isRed={Number(availableHours) < 0}
          />
          <Stat
            label="Pending"
            value={figure(pendingHours)}
            hint="Requested, not yet decided"
          />
          <Stat
            label="Used"
            value={figure(usedHours)}
            hint="Approved and taken this year"
          />
        </div>

        <div className="flex flex-wrap gap-2">
          <Button onClick={() => navigate(ROUTE_PATHS.LEAVE_REQUESTS)}>
            My requests
          </Button>
          <Button variant="outline" onClick={() => setIsViewingHolidays(true)}>
            Company holidays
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

      <CompanyHolidaysDialog
        isOpen={isViewingHolidays}
        region={region}
        onClose={() => setIsViewingHolidays(false)}
      />
    </Card>
  );
};

export default TimeOffCard;
