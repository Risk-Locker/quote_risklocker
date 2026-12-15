"use client";

import { CreateNonMotorDealModal } from "./ledger/CreateNonMotorDealModal";
import { LedgerDealsTable } from "./ledger/LedgerDealsTable";
import { LedgerKpiAndAiStrip } from "./ledger/LedgerKpiAndAiStrip";
import { LedgerQuickDropCard } from "./ledger/LedgerQuickDropCard";
import { LedgerUrgencyFilterBar } from "./ledger/LedgerUrgencyFilterBar";
import { useNonMotorLedgerState } from "./ledger/useNonMotorLedgerState";

export function NonMotorSessionsView() {
  const st = useNonMotorLedgerState();

  return (
    <section className="mx-auto max-w-[1440px] space-y-5">
      <LedgerKpiAndAiStrip
        health={st.health}
        counts={st.counts}
        activeTab={st.activeTab}
        quickUploading={st.quickUploading}
        quickDropInputRef={st.quickDropInputRef}
        onSelectTab={st.setActiveTab}
        onQuickDropFiles={(files) => {
          void st.handleQuickDropFiles(files);
        }}
        onOpenCreate={() => st.setCreateOpen(true)}
      />

      <LedgerQuickDropCard
        quickUploading={st.quickUploading}
        dragActive={st.dragActive}
        errorBanner={st.errorBanner}
        quickDropInputRef={st.quickDropInputRef}
        onDragActiveChange={st.setDragActive}
        onDropFiles={(files) => {
          void st.handleQuickDropFiles(files);
        }}
        onDismissError={st.clearErrorBanner}
      />

      <LedgerUrgencyFilterBar
        activeTab={st.activeTab}
        counts={st.counts}
        search={st.search}
        onSelectTab={st.setActiveTab}
        onSearchChange={st.setSearch}
      />

      <LedgerDealsTable
        sessions={st.sessions}
        loading={st.loading}
        hasAny={st.hasAny}
        search={st.search}
        onRename={(item) => {
          st.setRenameTarget(item);
          st.setRenameTitle(item.title);
          st.setRenameClass(item.policy_class || "");
        }}
        onDelete={st.setDeleteTarget}
      />

      <CreateNonMotorDealModal
        createOpen={st.createOpen}
        newTitle={st.newTitle}
        newClass={st.newClass}
        creating={st.creating}
        onCreateOpenChange={st.setCreateOpen}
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
