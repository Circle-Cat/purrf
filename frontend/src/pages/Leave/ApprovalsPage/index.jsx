import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import ApprovalRow from "@/pages/Leave/ApprovalsPage/components/ApprovalRow";
import RegionSelect from "@/pages/Leave/components/RegionSelect";
import { LEAVE_REGION, LEAVE_REGION_LABELS } from "@/constants/LeaveRequest";
import { useLeaveApprovals } from "@/pages/Leave/hooks/useLeaveApprovals";
import { calendarZoneLabel } from "@/pages/Leave/utils/leaveDates";

/**
 * LeaveApprovalsPanel
 *
 * The Approvals tab of Leave management: the requests other people have filed
 * against the signed-in user, what still needs deciding and what has already
 * been settled.
 *
 * The settled half is not a nicety. Approval is the end of the line, so once a
 * manager has worked through their queue the only question they are left with
 * is "did I approve that", and this is the one place that answers it.
 *
 * One region at a time. It opens on the one with something waiting, and says
 * how many are waiting in the other so that nobody there is overlooked.
 *
 * @returns {JSX.Element}
 */
const LeaveApprovalsPanel = () => {
  const {
    pending: allPending,
    decided: allDecided,
    isLoading,
    loadError,
    decidingId,
    decideError,
    load,
    decide,
  } = useLeaveApprovals();
  // Null until picked, so the page can open on whichever region needs it.
  const [pickedRegion, setPickedRegion] = useState(null);

  const region =
    pickedRegion ??
    allPending[0]?.region ??
    allDecided[0]?.region ??
    LEAVE_REGION.CN;
  const otherRegion =
    region === LEAVE_REGION.US ? LEAVE_REGION.CN : LEAVE_REGION.US;
  const pending = allPending.filter((row) => row.region === region);
  const decided = allDecided.filter((row) => row.region === region);
  const waitingElsewhere = allPending.length - pending.length;

  const decideHere = (...decision) => {
    // Settling the last one here must not flip the page to the other region.
    setPickedRegion(region);
    return decide(...decision);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <RegionSelect
            id="approvals-region"
            value={region}
            onChange={setPickedRegion}
          />
          {waitingElsewhere > 0 && (
            <Button
              variant="link"
              size="sm"
              className="px-0"
              onClick={() => setPickedRegion(otherRegion)}
            >
              {`${waitingElsewhere} waiting in ${LEAVE_REGION_LABELS[otherRegion]}`}
            </Button>
          )}
        </div>
        <p className="m-0 text-sm text-muted-foreground">
          {calendarZoneLabel(region)}
        </p>
      </div>

      {isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}

      {!isLoading && loadError && (
        <div className="flex flex-col items-start gap-3">
          <p className="text-sm text-muted-foreground">
            Couldn't load your approvals.
          </p>
          <Button onClick={load}>Retry</Button>
        </div>
      )}

      {!isLoading && !loadError && (
        <>
          {decideError && <p className="text-sm text-red-700">{decideError}</p>}

          <Card className="border-gray-200 shadow-sm">
            <CardHeader>
              <CardTitle className="text-lg font-semibold">
                Waiting on you
              </CardTitle>
            </CardHeader>
            <CardContent>
              {pending.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  Nothing is waiting on you.
                </p>
              ) : (
                <ul className="divide-y divide-gray-100">
                  {pending.map((row) => (
                    <ApprovalRow
                      key={row.requestId}
                      row={row}
                      isDecidable
                      isDeciding={decidingId !== null}
                      onDecide={decideHere}
                    />
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>

          <Card className="border-gray-200 shadow-sm">
            <CardHeader>
              <CardTitle className="text-lg font-semibold">Decided</CardTitle>
            </CardHeader>
            <CardContent>
              {decided.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  Nothing decided yet.
                </p>
              ) : (
                <ul className="divide-y divide-gray-100">
                  {decided.map((row) => (
                    <ApprovalRow
                      key={row.requestId}
                      row={row}
                      isDecidable={false}
                      isDeciding={false}
                    />
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
};

export default LeaveApprovalsPanel;
