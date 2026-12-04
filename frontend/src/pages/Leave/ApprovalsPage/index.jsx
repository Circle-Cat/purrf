import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import ApprovalRow from "@/pages/Leave/ApprovalsPage/components/ApprovalRow";
import { useLeaveApprovals } from "@/pages/Leave/hooks/useLeaveApprovals";
import { LEAVE_CALENDAR_ZONE_LABEL } from "@/pages/Leave/utils/leaveDates";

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
 * @returns {JSX.Element}
 */
const LeaveApprovalsPanel = () => {
  const {
    pending,
    decided,
    isLoading,
    loadError,
    decidingId,
    decideError,
    load,
    decide,
  } = useLeaveApprovals();

  return (
    <div className="space-y-5">
      <p className="m-0 text-sm text-muted-foreground">
        {LEAVE_CALENDAR_ZONE_LABEL}
      </p>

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
                      onDecide={decide}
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
