"use client";

import { WarningCircle, X } from "@phosphor-icons/react";
import { CreateNonMotorDealModal } from "./ledger/CreateNonMotorDealModal";
import { LedgerBulkActionBar } from "./ledger/LedgerBulkActionBar";
import { LedgerDealsTable } from "./ledger/LedgerDealsTable";
import { LedgerKpiAndAiStrip } from "./ledger/LedgerKpiAndAiStrip";
import { LedgerUrgencyFilterBar } from "./ledger/LedgerUrgencyFilterBar";
import { useNonMotorLedgerState } from "./ledger/useNonMotorLedgerState";

export function NonMotorSessionsView() {
  const st = useNonMotorLedgerState();

  return (
    <section className="w-full max-w-full min-w-0 space-y-3.5 pb-24">
      <LedgerKpiAndAiStrip
        health={st.health}
        counts={st.counts}
        activeTab={st.activeTab}
        loading={st.loading}
        quickUploading={st.quickUploading}
        onSelectTab={st.setActiveTab}
        onRefresh={() => {
          void st.refresh();
        }}
        onOpenCreate={() => st.setCreateOpen(true)}
        onQuickUploadFiles={(files) => {
          void st.handleQuickDropFiles(files);
        }}
      />

      {st.errorBanner && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/35 bg-[var(--rl-red-light)] px-3.5 py-2 text-[12px] text-[var(--rl-red)]"
        >
          <div className="flex items-center gap-2 font-semibold">
            <WarningCircle size={15} weight="fill" />
            <span>{st.errorBanner}</span>
          </div>
          <button type="button" onClick={st.clearErrorBanner} aria-label="Dismiss error" className="rounded p-1 hover:bg-white/60 cursor-pointer">
            <X size={13} weight="bold" />
          </button>
        </div>
      )}

      <LedgerUrgencyFilterBar
        availableYears={st.availableYears}
        monthsOfYear={st.monthsOfYear}
        selectedYear={st.selectedYear}
        selectedMonth={st.selectedMonth}
        search={st.search}
        insurerFilter={st.insurerFilter}
        classFilter={st.classFilter}
        sortBy={st.sortBy}
        insurerOptions={st.insurerOptions}
        classOptions={st.classOptions}
        classCounts={st.classCounts}
        activeFilterCount={st.activeFilterCount}
        visibleCount={st.visibleSessions.length}
        totalCount={st.sessions.length}
        onSelectYear={st.setSelectedYear}
        onSelectMonth={st.setSelectedMonth}
        onJumpToThisMonth={st.jumpToThisMonth}
        onSearchChange={st.setSearch}
        onInsurerFilterChange={st.setInsurerFilter}
        onClassFilterChange={st.setClassFilter}
        onSortByChange={st.setSortBy}
        onResetFilters={st.resetFilters}
      />

      <LedgerBulkActionBar
        selectedCount={st.selectedIds.size}
        isArchiveView={st.activeTab === "archive"}
        pics={st.pics}
        busy={st.bulkBusy}
        onAssignPic={(uid, name) => void st.handleBulkAction("assign_pic", uid, name)}
        onArchive={() => void st.handleBulkAction("archive")}
        onRestoreFromArchive={() => void st.handleBulkAction("restore_from_archive")}
        onMarkNotRenewing={() => void st.handleBulkAction("mark_not_renewing")}
        onMoveToTrash={() => void st.handleBulkAction("move_to_trash")}
        onClear={st.clearSelection}
      />

      <LedgerDealsTable
        sessions={st.visibleSessions}
        pics={st.pics}
        selectedIds={st.selectedIds}
        assigningPicId={st.assigningPicId}
        loading={st.loading}
        hasAny={st.hasAny}
        activeFilterCount={st.activeFilterCount}
        onToggleSelect={st.toggleSelect}
        onToggleSelectAll={st.toggleSelectAll}
        onAssignPic={st.handleAssignPic}
        onResetFilters={st.resetFilters}
        onRename={(item) => {
          st.setRenameTarget(item);
          st.setRenameTitle(item.title);
          st.setRenameClass(item.policy_class || "");
        }}
        onDelete={st.setDeleteTarget}
      />

      <CreateNonMotorDealModal
        createOpen={st.createOpen}
        clientOptions={st.clientOptions}
        newClientName={st.newClientName}
        newClientId={st.newClientId}
        newTitle={st.newTitle}
        newClass={st.newClass}
        creating={st.creating}
        onCreateOpenChange={st.setCreateOpen}
        onNewClientChange={(name, id) => {
          st.setNewClientName(name);
          st.setNewClientId(id);
        }}
        onNewTitleChange={st.setNewTitle}
        onNewClassChange={st.setNewClass}
        onConfirmCreate={() => {
          void st.handleCreateSession();
        }}
        renameTarget={st.renameTarget}
        renameTitle={st.renameTitle}
        renameClass={st.renameClass}
        renaming={st.renaming}
        onCloseRename={() => st.setRenameTarget(null)}
        onRenameTitleChange={st.setRenameTitle}
        onRenameClassChange={st.setRenameClass}
        onConfirmRename={() => {
          void st.handleRenameSession();
        }}
        deleteTarget={st.deleteTarget}
        deleting={st.deleting}
        onCloseDelete={() => st.setDeleteTarget(null)}
        onConfirmDelete={() => {
          void st.handleDeleteSession();
        }}
      />
    </section>
  );
}
