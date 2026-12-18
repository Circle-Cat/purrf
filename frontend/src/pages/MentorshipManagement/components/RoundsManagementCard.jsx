import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Plus } from "lucide-react";
import AllRoundsTable from "@/pages/MentorshipManagement/components/AllRoundsTable";
import RoundModal from "@/pages/MentorshipManagement/components/RoundModal";

/**
 * Card containing the rounds management table and create button.
 *
 * @param {{
 *   rounds: Object[],
 *   totals: { totalCompletedRounds: number, totalParticipants: number, totalMeetings: number },
 *   isLoading: boolean,
 *   loadFailed?: boolean, whether the round list failed to load
 *   onRetry?: () => void, load the round list again
 *   roundModalState: { open: boolean, round: Object|null },
 *   openCreate: () => void,
 *   openEdit: (round: Object) => void,
 *   closeModal: () => void,
 *   saveRound: (payload: Object) => Promise<void>,
 *   canWriteRounds: boolean, whether the user may create/edit rounds (MENTORSHIP_ADMIN_WRITE)
 *   canReadFeedback: boolean, whether to show the Feedback column (MENTORSHIP_ADMIN_READ)
 * }} props
 */
export default function RoundsManagementCard({
  rounds,
  totals,
  isLoading,
  loadFailed = false,
  onRetry,
  roundModalState,
  openCreate,
  openEdit,
  closeModal,
  saveRound,
  canWriteRounds = true,
  canReadFeedback = false,
}) {
  return (
    <>
      <Card className="border-gray-200">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle>Mentorship Round Management</CardTitle>
          {/* A new round's name is checked against the rounds loaded here,
              so none is created while they are unknown. */}
          {canWriteRounds && !loadFailed && (
            <Button onClick={openCreate}>
              <Plus className="h-4 w-4 mr-2" />
              Create New Round
            </Button>
          )}
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="py-10 text-center text-gray-500">
              Loading rounds...
            </div>
          ) : loadFailed ? (
            <div className="flex flex-col items-start gap-3">
              <p className="m-0 text-sm text-gray-500">
                Couldn't load the rounds.
              </p>
              <Button onClick={onRetry}>Retry</Button>
            </div>
          ) : rounds.length > 0 ? (
            <AllRoundsTable
              rounds={rounds}
              totals={totals}
              onEdit={openEdit}
              canEdit={canWriteRounds}
              canReadFeedback={canReadFeedback}
            />
          ) : (
            <div className="text-center py-8 text-gray-500">
              No rounds found.
            </div>
          )}
        </CardContent>
      </Card>

      <RoundModal
        open={roundModalState.open}
        round={roundModalState.round}
        onClose={closeModal}
        onSave={saveRound}
        rounds={rounds}
        readOnly={!canWriteRounds}
      />
    </>
  );
}
