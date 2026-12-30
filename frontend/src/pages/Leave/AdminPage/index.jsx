import { Navigate, useSearchParams } from "react-router-dom";
import React, { useState } from "react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PERMISSIONS } from "@/constants/Permissions";
import { ROUTE_PATHS } from "@/constants/RoutePaths";
import { useAuth } from "@/context/auth";
import LeaveApprovalsPanel from "@/pages/Leave/ApprovalsPage";
import LeaveBalancesPanel from "@/pages/Leave/BalancesPage";
import LeaveCalendarPanel from "@/pages/Leave/CalendarAdminPage";
import { LEAVE_REGION } from "@/constants/LeaveRequest";
import DiscardChangesDialog from "@/pages/Leave/components/DiscardChangesDialog";
import { useLeaveEnabled } from "@/pages/Leave/hooks/useLeaveEnabled";
import LedgerPage from "@/pages/Leave/LedgerPage";

/** The tabs in display order, each with the permission that shows it. */
const TABS = [
  {
    value: "approvals",
    label: "Approvals",
    permission: PERMISSIONS.LEAVE_APPROVE,
  },
  { value: "balances", label: "Balances", permission: PERMISSIONS.LEAVE_ADMIN },
  {
    value: "calendar",
    label: "Yearly setup",
    permission: PERMISSIONS.LEAVE_ADMIN,
  },
  { value: "ledger", label: "Ledger", permission: PERMISSIONS.LEAVE_ADMIN },
];

/**
 * LeaveAdminPage
 *
 * Leave management: deciding the requests filed against you, and the
 * administrative side -- entering the year's company holidays and everybody's
 * balances. Each tab shows only to the holder of its permission, and the page
 * opens on the first one the viewer can see.
 *
 * The open tab lives in the address (`?tab=`) so a notification can link
 * straight to the approvals. A tab the viewer cannot see falls back to the
 * first one they can.
 *
 * @returns {JSX.Element}
 */
const LeaveAdminPage = () => {
  const { isEnabled, isReady } = useLeaveEnabled();
  const { permissions } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  // Shared by the balances and the ledger, so somebody's history opens in the
  // region their balance was read in.
  const [region, setRegion] = useState(LEAVE_REGION.CN);
  const [ledgerUserId, setLedgerUserId] = useState(null);
  const [ledgerPage, setLedgerPage] = useState(1);
  // Leaving the calendar tab unmounts it, and its unsaved edits with it.
  const [isCalendarDirty, setIsCalendarDirty] = useState(false);
  // A tab asked for while the calendar has unsaved edits.
  const [pendingTab, setPendingTab] = useState(null);

  if (!isReady) {
    return null;
  }

  if (!isEnabled) {
    return <Navigate to={ROUTE_PATHS.PERSONAL_DASHBOARD} replace />;
  }

  const visibleTabs = TABS.filter((t) => permissions.includes(t.permission));
  const requested = searchParams.get("tab");
  const tab = visibleTabs.some((t) => t.value === requested)
    ? requested
    : visibleTabs[0]?.value;
  const isShown = (value) => visibleTabs.some((t) => t.value === value);

  const setTab = (next) => setSearchParams({ tab: next }, { replace: true });

  const handleViewHistory = (userId) => {
    setLedgerUserId(userId);
    setLedgerPage(1);
    setTab("ledger");
  };

  const handleLedgerUserChange = (userId) => {
    setLedgerUserId(userId);
    setLedgerPage(1);
  };

  const handleRegionChange = (next) => {
    setRegion(next);
    // The person picked may have no history in the other region.
    handleLedgerUserChange(null);
  };

  return (
    <div className="space-y-5">
      <h2 className="m-0 text-lg font-medium">Leave management</h2>
      <Tabs
        onValueChange={(next) => {
          if (tab === "calendar" && isCalendarDirty) {
            setPendingTab(next);
            return;
          }
          setTab(next);
        }}
        value={tab}
      >
        <TabsList>
          {visibleTabs.map((t) => (
            <TabsTrigger key={t.value} value={t.value}>
              {t.label}
            </TabsTrigger>
          ))}
        </TabsList>

        {isShown("approvals") && (
          <TabsContent value="approvals" className="pt-4">
            <LeaveApprovalsPanel />
          </TabsContent>
        )}
        {isShown("balances") && (
          <TabsContent value="balances" className="pt-4">
            <LeaveBalancesPanel
              region={region}
              onRegionChange={handleRegionChange}
              onViewHistory={handleViewHistory}
            />
          </TabsContent>
        )}
        {isShown("calendar") && (
          <TabsContent value="calendar" className="pt-4">
            <LeaveCalendarPanel onDirtyChange={setIsCalendarDirty} />
          </TabsContent>
        )}
        {isShown("ledger") && (
          <TabsContent value="ledger" className="pt-4">
            <LedgerPage
              userId={ledgerUserId}
              region={region}
              page={ledgerPage}
              onUserChange={handleLedgerUserChange}
              onRegionChange={handleRegionChange}
              onPageChange={setLedgerPage}
            />
          </TabsContent>
        )}
      </Tabs>

      <DiscardChangesDialog
        isOpen={pendingTab !== null}
        onStay={() => setPendingTab(null)}
        onDiscard={() => {
          setTab(pendingTab);
          setPendingTab(null);
        }}
      />
    </div>
  );
};

export default LeaveAdminPage;
