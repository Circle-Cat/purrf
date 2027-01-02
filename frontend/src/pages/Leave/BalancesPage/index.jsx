import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import AdjustBalanceDialog from "@/pages/Leave/BalancesPage/components/AdjustBalanceDialog";
import RegionSelect from "@/pages/Leave/components/RegionSelect";
import { Badge } from "@/components/ui/badge";
import {
  PROFILE_PROBLEMS,
  byProblem,
  negativeByLevel,
} from "@/pages/Leave/BalancesPage/problems";
import { LEAVE_REGION, LEAVE_REGION_LABELS } from "@/constants/LeaveRequest";
import { formatAmount } from "@/pages/Leave/utils/leaveDates";
import { useLeaveBalances } from "@/pages/Leave/hooks/useLeaveBalances";

/** What somebody is entitled to in a year, and by which rule. */
const entitlement = (person) =>
  person.region === LEAVE_REGION.US
    ? `${formatAmount(person.annualHours, person.region)} a year`
    : `${person.level ?? "No level"} · ${person.annualHours} h a year`;

/** Each way of being left out, and what it takes to fix it. */
const EXCLUSION_GROUPS = [
  {
    key: "unresolved",
    label: "No purrf account",
    fix: "The address in Azure matches no account here.",
  },
  {
    key: "noHireDate",
    label: "No hire date in Azure",
    fix: "Nothing to accrue from until it is filled in.",
  },
  {
    key: "notInternal",
    label: "Not marked internal",
    fix: "The account exists but is not an internal employee.",
  },
  {
    key: "unreadable",
    label: "Unreadable profile",
    fix: "The cached profile could not be parsed. This is a bug.",
  },
  { key: "left", label: "Left", fix: "Accrual has stopped, which is correct." },
];

/**
 * LeaveBalancesPage
 *
 * Every balance the accrual engine maintains, and everybody it is missing.
 *
 * The list is the engine's own population rather than a query of its own, so a
 * name that is on this page is a name the weekly run pays. That matters more
 * than it sounds: the failure this page exists to catch is somebody quietly
 * accruing nothing, and an overview built separately could show them as fine.
 *
 * The exclusion groups are kept apart because each needs a different fix, and
 * the total is shown against the number of directory profiles considered so
 * that a reader does not have to add the lists up and hope they match.
 *
 * Correcting a balance is done from a row, so the person is already chosen.
 *
 * People are listed one region at a time. Somebody left out has no region here,
 * so the exclusion groups and the directory total cover both.
 *
 * @param {{
 *   region?: string,
 *   onRegionChange?: (region: string) => void,
 *   onViewHistory?: (userId: number) => void,
 * }} props
 * @returns {JSX.Element}
 */
const LeaveBalancesPage = ({
  region = LEAVE_REGION.CN,
  onRegionChange,
  onViewHistory,
}) => {
  const {
    people: everyone,
    excluded,
    profileCount,
    isLoading,
    loadError,
    savingUserId,
    saveError,
    lastResult,
    clearResult,
    load,
    adjust,
  } = useLeaveBalances();

  const [adjusting, setAdjusting] = useState(null);

  const people = everyone.filter((person) => person.region === region);

  // Grouped for reading, not recomputed: every figure and flag below is one
  // the server sent on the row it belongs to.
  const problemGroups = byProblem(people);
  const negativeGroups = negativeByLevel(people);

  const closeDialog = () => {
    setAdjusting(null);
    clearResult();
  };

  return (
    <div className="space-y-5">
      <RegionSelect
        id="balances-region"
        value={region}
        onChange={onRegionChange}
      />

      {isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}

      {!isLoading && loadError && (
        <div className="flex flex-col items-start gap-3">
          <p className="text-sm text-muted-foreground">
            Couldn't load the balances.
          </p>
          <Button onClick={load}>Retry</Button>
        </div>
      )}

      {!isLoading && !loadError && (
        <>
          <Card className="border-gray-200 shadow-sm">
            <CardHeader>
              <CardTitle className="text-lg font-semibold">
                {`${LEAVE_REGION_LABELS[region]} — ${people.length}`}
              </CardTitle>
              <p className="m-0 text-sm text-muted-foreground">
                {`Covered: ${everyone.length} of ${profileCount} directory profiles, both regions together`}
              </p>
            </CardHeader>
            <CardContent>
              {people.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  {everyone.length === 0
                    ? "Nobody is covered. If that is unexpected, the nightly sync may not have run."
                    : `Nobody in ${LEAVE_REGION_LABELS[region]} is covered.`}
                </p>
              ) : (
                <ul className="divide-y divide-gray-100">
                  {people.map((person) => (
                    <li
                      key={person.userId}
                      className="flex flex-wrap items-center justify-between gap-3 py-2"
                    >
                      <div className="min-w-0">
                        <p className="m-0 text-sm font-medium">
                          {person.name || "Unknown name"}
                          <span className="font-normal text-muted-foreground">
                            {` (${person.ldap})`}
                          </span>
                        </p>
                        <p className="m-0 text-sm text-muted-foreground">
                          {entitlement(person)}
                        </p>
                        {(person.problems ?? []).length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {person.problems.map((problem) => (
                              <Badge key={problem} variant="outline">
                                {PROFILE_PROBLEMS.find(
                                  (known) => known.key === problem,
                                )?.label ?? problem}
                              </Badge>
                            ))}
                          </div>
                        )}
                      </div>
                      <div className="flex items-center gap-3">
                        <div className="flex flex-col items-end">
                          <span
                            className={`text-base font-semibold tabular-nums ${
                              Number(person.balanceHours) < 0
                                ? "text-rose-600"
                                : ""
                            }`}
                          >
                            {formatAmount(person.balanceHours, person.region)}
                          </span>

                          {person.pendingHours !== "0.00" && (
                            <p className="m-0 text-xs tabular-nums">
                              <span className="text-muted-foreground">
                                {`${formatAmount(person.pendingHours, person.region)} pending · `}
                              </span>
                              <span
                                className={
                                  Number(person.availableHours) < 0
                                    ? "text-rose-600"
                                    : "text-muted-foreground"
                                }
                              >
                                {`${formatAmount(person.availableHours, person.region)} available`}
                              </span>
                            </p>
                          )}
                        </div>

                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => onViewHistory?.(person.userId)}
                        >
                          View history
                        </Button>

                        <Button
                          variant="outline"
                          onClick={() => setAdjusting(person)}
                        >
                          Correct
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>

          {/* Paid every week and broken anyway. Nothing about the run itself
              mentions these people, which is why they get their own section
              rather than a line in the exclusion lists. */}
          {PROFILE_PROBLEMS.map(({ key, label, consequence }) =>
            (problemGroups[key] ?? []).length === 0 ? null : (
              <Card key={key} className="border-gray-200 shadow-sm">
                <CardHeader>
                  <CardTitle className="text-lg font-semibold">
                    {`${label} — ${problemGroups[key].length}`}
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-2">
                  <p className="m-0 text-sm text-muted-foreground">
                    {consequence}
                  </p>
                  <p className="m-0 text-sm">
                    {problemGroups[key]
                      .map(
                        (person) =>
                          person.name || person.ldap || `User ${person.userId}`,
                      )
                      .join(", ")}
                  </p>
                </CardContent>
              </Card>
            ),
          )}

          {/* Split by level, never one list. An L1 has no entitlement and may
              still take paid leave, so sitting in the red is their expected
              state -- together they would bury everybody whose negative
              balance is a surprise. */}
          {negativeGroups.length > 0 && (
            <Card className="border-gray-200 shadow-sm">
              <CardHeader>
                <CardTitle className="text-lg font-semibold">
                  Below zero
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {negativeGroups.map(({ level, people: group }) => (
                  <div key={level}>
                    <p className="m-0 text-sm font-medium">
                      {`${level} — ${group.length}`}
                      {level === "L1" && (
                        <span className="font-normal text-muted-foreground">
                          {" · expected: no annual entitlement"}
                        </span>
                      )}
                    </p>
                    <p className="m-0 text-sm text-muted-foreground tabular-nums">
                      {group
                        .map(
                          (person) =>
                            `${person.name || person.ldap || `User ${person.userId}`} ${formatAmount(person.balanceHours, person.region)}`,
                        )
                        .join(" · ")}
                    </p>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          {EXCLUSION_GROUPS.some(({ key }) => excluded[key]?.length > 0) && (
            <p className="m-0 text-sm text-muted-foreground">
              Left out, both regions together:
            </p>
          )}
          {EXCLUSION_GROUPS.map(({ key, label, fix }) =>
            (excluded[key] ?? []).length === 0 ? null : (
              <Card key={key} className="border-gray-200 shadow-sm">
                <CardHeader>
                  <CardTitle className="text-lg font-semibold">
                    {`${label} — ${excluded[key].length}`}
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-2">
                  <p className="m-0 text-sm text-muted-foreground">{fix}</p>
                  <p className="m-0 text-sm">
                    {(excluded[key] ?? []).join(", ")}
                  </p>
                </CardContent>
              </Card>
            ),
          )}
        </>
      )}

      <AdjustBalanceDialog
        person={adjusting}
        isSaving={
          adjusting?.userId != null && savingUserId === adjusting.userId
        }
        saveError={saveError}
        result={lastResult}
        onClose={closeDialog}
        onSubmit={adjust}
      />
    </div>
  );
};

export default LeaveBalancesPage;
