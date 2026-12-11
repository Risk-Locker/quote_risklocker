"use client";

import { useState } from "react";
import { Eye, Robot, Sparkle } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DocumentSlotColumn } from "../DocumentSlotColumn";
import { NonMotorAnalysisPanel } from "../NonMotorAnalysisPanel";
import { NonMotorChatPanel } from "../NonMotorChatPanel";
import { NonMotorPdfDrawer } from "../NonMotorPdfDrawer";
import { SLOT_ORDER, type WorkspaceLayoutProps } from "../types";

export function LayoutV2LinkedColumns(props: WorkspaceLayoutProps) {
  const {
    session,
    sampleMode,
    uploadingSlot,
    extractingSlot,
    removingSlot,
    runningCompare,
    inspectedSlot,
    inspectedPage,
    drawerOpen,
    focusedLabel,
    onFocusLabel,
    onUploadFile,
    onTriggerExtract,
    onRemoveDocument,
    onRunCompare,
    onInspectPage,
    onSelectSlot,
    onCloseDrawer,
  } = props;

  const [hoveredLabel, setHoveredLabel] = useState<string | null>(null);
  const [sideMode, setSideMode] = useState<"closed" | "chat" | "analysis" | "pdf">("closed");
  const aiComp = session.comparison_summary?.ai_comparison || null;
  const activeSide = drawerOpen && !sampleMode ? "pdf" : sideMode;

  return (
    <div className="space-y-4">
      {/* Compact AI Verdict Strip */}
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-4 py-3 shadow-card flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-2.5 min-w-0 flex-1">
          <Sparkle size={17} weight="fill" className="text-[var(--rl-red)] shrink-0 mt-0.5" />
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">
                AI Renewal Verdict
              </span>
              {aiComp && (
                <>
                  <Badge variant={aiComp.crucial_findings.some((f) => f.severity === "critical") ? "danger" : "warning"}>
                    {aiComp.crucial_findings.length} Findings
                  </Badge>
                  {aiComp.missing_or_not_found.length > 0 && (
                    <Badge variant="info">{aiComp.missing_or_not_found.length} Not Found</Badge>
                  )}
                </>
              )}
            </div>
            <p className="text-[12.5px] text-[var(--rl-text)] leading-snug">
              {aiComp?.executive_verdict ||
                (session.ready_count >= 2
                  ? "Documents ready — click AI Findings to inspect cross-column differences."
                  : "Upload & extract documents in each column below; matching rows glow together on hover.")}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          <Button
            size="sm"
            variant={activeSide === "analysis" ? "primary" : "secondary"}
            icon={<Sparkle size={13} weight="bold" />}
            onClick={() => {
              if (drawerOpen) onCloseDrawer();
              setSideMode((prev) => (prev === "analysis" ? "closed" : "analysis"));
            }}
          >
            AI Findings
          </Button>
          <Button
            size="sm"
            variant={activeSide === "chat" ? "primary" : "secondary"}
            icon={<Robot size={13} weight="bold" />}
            onClick={() => {
              if (drawerOpen) onCloseDrawer();
              setSideMode((prev) => (prev === "chat" ? "closed" : "chat"));
            }}
          >
            AI Chat
          </Button>
          {!sampleMode && session.uploaded_count > 0 && (
            <Button
              size="sm"
              variant={activeSide === "pdf" ? "primary" : "secondary"}
              icon={<Eye size={13} weight="bold" />}
              onClick={() => {
                if (drawerOpen) {
                  onCloseDrawer();
                  setSideMode("closed");
                } else {
                  onInspectPage(inspectedSlot, inspectedPage);
                }
              }}
            >
              PDF
            </Button>
          )}
        </div>
      </div>

      {/* Main Split: 3 Vertical Columns + Slide-over Drawer */}
      <div className={`grid gap-4 items-start ${activeSide !== "closed" ? "xl:grid-cols-[minmax(0,1fr)_400px]" : "grid-cols-1"}`}>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-start">
          {SLOT_ORDER.map((slot) => (
            <DocumentSlotColumn
              key={slot}
              slot={slot}
              document={session.documents[slot]}
              uploading={uploadingSlot === slot}
              extractingRequest={extractingSlot === slot}
              removing={removingSlot === slot}
              isInspected={drawerOpen && inspectedSlot === slot}
              highlightedLabel={hoveredLabel || focusedLabel}
              onHoverLabel={setHoveredLabel}
              onUploadFile={onUploadFile}
              onTriggerExtract={onTriggerExtract}
              onRemoveDocument={onRemoveDocument}
              onInspectPage={onInspectPage}
            />
          ))}
        </div>

        {activeSide === "pdf" && !sampleMode ? (
          <NonMotorPdfDrawer
            sessionId={session.id}
            documents={session.documents}
            activeSlot={inspectedSlot}
            pageNumber={inspectedPage}
            onSelectSlot={onSelectSlot}
            onClose={() => {
              onCloseDrawer();
              setSideMode("closed");
            }}
          />
        ) : activeSide !== "closed" ? (
          <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-hidden xl:sticky xl:top-4 xl:max-h-[calc(100vh-110px)] flex flex-col">
            {activeSide === "analysis" ? (
              <div className="overflow-y-auto flex-1">
                <NonMotorAnalysisPanel
                  session={session}
                  sampleMode={sampleMode}
                  runningCompare={runningCompare}
                  onRunCompare={onRunCompare}
                  onFocusLabel={onFocusLabel}
                  onInspectPage={onInspectPage}
                />
              </div>
            ) : (
              <NonMotorChatPanel
                sessionId={session.id}
                sampleMode={sampleMode}
                readyCount={session.ready_count}
                onInspectPage={onInspectPage}
              />
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}
