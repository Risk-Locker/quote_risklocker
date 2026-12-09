"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { CheckCircle, Lock, ShieldCheck, ShieldWarning, UserSwitch } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { getAllowedActions, type VerificationFindingItem } from "@/components/verification/workspace-verification-bar";
import type { WorkspaceSnapshot } from "../types";

export interface ReviewBannersProps {
  ownershipConflict: any;
  setConflictModalOpen: (open: boolean) => void;
  formValues: Record<string, string>;
  workspace: WorkspaceSnapshot;
  onRefresh?: () => Promise<void> | void;
  onDismissOwnerChangeAlert?: () => Promise<void> | void;
}

export function ReviewBanners({
  ownershipConflict,
  setConflictModalOpen,
  formValues,
  workspace,
  onRefresh,
  onDismissOwnerChangeAlert,
}: ReviewBannersProps) {
  const [resolvingField, setResolvingField] = useState<string | null>(null);
  const [dismissingOwnerAlert, setDismissingOwnerAlert] = useState(false);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [aiFindings, setAiFindings] = useState<VerificationFindingItem[]>([]);
  const [resolvingFindingAction, setResolvingFindingAction] = useState<string | null>(null);
  const [reVerifying, setReVerifying] = useState(false);

  const dispOpts = (workspace?.display_options || {}) as Record<string, unknown>;
  const aiStatus = String(dispOpts.ai_verification_status || "");
  const aiSummary = String(dispOpts.ai_verification_summary || "");

  const loadAiFindings = useCallback(async () => {
    if (!workspace?.session_id) return;
    try {
      const resp = await api<{ items: VerificationFindingItem[] }>(
        `/verification/findings?session_id=${encodeURIComponent(workspace.session_id)}&status=open`
      );
      setAiFindings(Array.isArray(resp.items) ? resp.items : []);
    } catch {
      // Keep banner functional from workspace.display_options if findings poll fails transiently
    }
  }, [workspace?.session_id]);

  useEffect(() => {
    if (workspace?.session_id) {
      void loadAiFindings();
    } else {
      setAiFindings([]);
    }
  }, [workspace?.session_id, aiStatus, loadAiFindings]);

  useEffect(() => {
    if (!workspace?.session_id) return;
    const onUpdated = () => {
      void loadAiFindings();
    };
    window.addEventListener("rl:verification-updated", onUpdated);
    return () => window.removeEventListener("rl:verification-updated", onUpdated);
  }, [workspace?.session_id, loadAiFindings]);

  const handleResolveFinding = async (findingId: string, action: string) => {
    setResolvingFindingAction(`${findingId}:${action}`);
    setBannerError(null);
    try {
      await api(`/verification/findings/${encodeURIComponent(findingId)}/resolve`, {
        method: "POST",
        body: JSON.stringify({ action }),
      });
      await loadAiFindings();
      if (onRefresh) await onRefresh();
    } catch (err) {
      setBannerError(apiErrorMessage(err));
    } finally {
      setResolvingFindingAction(null);
    }
  };

  const handleReverifySession = async () => {
    if (!workspace?.session_id) return;
    setReVerifying(true);
    setBannerError(null);
    try {
      await api(`/verification/sessions/${encodeURIComponent(workspace.session_id)}/verify`, {
        method: "POST",
      });
      await loadAiFindings();
      if (onRefresh) await onRefresh();
    } catch (err) {
      setBannerError(apiErrorMessage(err));
    } finally {
      setReVerifying(false);
    }
  };

  const discrepanciesList = (
    workspace?.display_options &&
    Array.isArray((workspace.display_options as Record<string, unknown>).customer_discrepancies)
      ? ((workspace.display_options as Record<string, unknown>).customer_discrepancies as Array<{
          field: string;
          current: string;
          detected: string;
          message: string;
        }>)
      : []
  );

  return (
    <>
      {bannerError ? (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 px-3.5 py-2 bg-red-50 border border-red-300 rounded-[var(--rl-radius-sm)] text-xs text-red-900"
        >
          <span>{bannerError}</span>
          <button
            type="button"
            onClick={() => setBannerError(null)}
            className="font-semibold underline shrink-0"
          >
            Dismiss
          </button>
        </div>
      ) : null}
      {/* AI Pre-Ledger Verification Hold / Verified Gate Banner */}
      {aiStatus === "hold" || aiFindings.some((f) => f.severity === "blocking") ? (
        <div
          role="alert"
          className="flex flex-col gap-3 p-4 bg-red-50 border-2 border-red-400 rounded-[var(--rl-radius-md)] text-red-950 shadow-sm"
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div className="flex items-start gap-3">
              <div className="w-9 h-9 rounded-full bg-red-200 text-red-900 flex items-center justify-center shrink-0">
                <ShieldWarning size={18} weight="bold" />
              </div>
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-bold text-sm text-red-950">
                    AI Verification Hold: Conflict Detected Before Ledger Write
                  </span>
                  <span className="text-[10px] font-bold uppercase tracking-wider bg-red-200 text-red-900 px-2 py-0.5 rounded">
                    Overwrite Blocked
                  </span>
                </div>
                {aiSummary ? (
                  <p className="text-xs text-red-900/90 mt-1">{aiSummary}</p>
                ) : null}
              </div>
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={reVerifying}
              onClick={handleReverifySession}
              className="text-xs h-7 px-2.5 border-red-300 text-red-900 hover:bg-red-100 shrink-0"
            >
              {reVerifying ? "Verifying..." : "Re-verify vs PDF"}
            </Button>
          </div>
          {aiFindings.map((finding) => (
            <div
              key={finding.id}
              className="flex flex-col gap-2 p-3 bg-white/90 border border-red-200 rounded-[var(--rl-radius-sm)] text-xs"
            >
              <div className="font-semibold text-red-950">{finding.summary}</div>
              {finding.evidence?.pdf_value || finding.evidence?.db_value ? (
                <div className="flex flex-wrap gap-3 text-[11px] text-red-900/80">
                  {finding.evidence?.pdf_value ? (
                    <span>
                      <strong>PDF:</strong> {finding.evidence.pdf_value}
                    </span>
                  ) : null}
                  {finding.evidence?.db_value ? (
                    <span>
                      <strong>Database:</strong> {finding.evidence.db_value}
                    </span>
                  ) : null}
                </div>
              ) : null}
              <div className="flex flex-wrap items-center gap-2 pt-1">
                {(() => {
                  const allowed = getAllowedActions(finding);
                  return (
                    <>
                      {allowed.includes("link_same_company_proceed") ? (
                        <Button
                          type="button"
                          variant="primary"
                          size="sm"
                          disabled={resolvingFindingAction !== null}
                          onClick={() => handleResolveFinding(finding.id, "link_same_company_proceed")}
                          className="bg-emerald-700 hover:bg-emerald-800 text-white text-xs h-7 px-2.5"
                          title="Same legal company: link both Old and New SSM BRNs onto one account and create/attach ledger"
                        >
                          {resolvingFindingAction === `${finding.id}:link_same_company_proceed`
                            ? "Linking..."
                            : "Same Company — Link Both BRNs & Proceed"}
                        </Button>
                      ) : null}
                      {allowed.includes("use_pdf_identity") ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={resolvingFindingAction !== null}
                          onClick={() => handleResolveFinding(finding.id, "use_pdf_identity")}
                          className="text-xs h-7 px-2.5 border-red-300 text-red-900 hover:bg-red-100"
                        >
                          {resolvingFindingAction === `${finding.id}:use_pdf_identity`
                            ? "Updating..."
                            : "Use PDF Identity"}
                        </Button>
                      ) : null}
                      {allowed.includes("keep_existing_ledger") ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={resolvingFindingAction !== null}
                          onClick={() => handleResolveFinding(finding.id, "keep_existing_ledger")}
                          className="text-xs h-7 px-2.5 border-red-300 text-red-900 hover:bg-red-100"
                        >
                          {resolvingFindingAction === `${finding.id}:keep_existing_ledger`
                            ? "Applying..."
                            : "Keep Existing Ledger"}
                        </Button>
                      ) : null}
                      {allowed.includes("keep_separate") ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={resolvingFindingAction !== null}
                          onClick={() => handleResolveFinding(finding.id, "keep_separate")}
                          className="text-xs h-7 px-2.5 border-red-300 text-red-900 hover:bg-red-100"
                          title="Creates a separate company account — only use if this is a genuinely different legal entity"
                        >
                          {resolvingFindingAction === `${finding.id}:keep_separate`
                            ? "Saving..."
                            : "Keep Separate Customer"}
                        </Button>
                      ) : null}
                      {allowed.includes("apply_brn_split") ? (
                        <Button
                          type="button"
                          variant="primary"
                          size="sm"
                          disabled={resolvingFindingAction !== null}
                          onClick={() => handleResolveFinding(finding.id, "apply_brn_split")}
                          className="text-xs h-7 px-2.5"
                        >
                          {resolvingFindingAction === `${finding.id}:apply_brn_split`
                            ? "Splitting..."
                            : "Apply BRN Split"}
                        </Button>
                      ) : null}
                      {allowed.includes("merge_into_primary") ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={resolvingFindingAction !== null}
                          onClick={() => handleResolveFinding(finding.id, "merge_into_primary")}
                          className="text-xs h-7 px-2.5 border-red-300 text-red-900 hover:bg-red-100"
                        >
                          {resolvingFindingAction === `${finding.id}:merge_into_primary`
                            ? "Merging..."
                            : "Merge Accounts"}
                        </Button>
                      ) : null}
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={resolvingFindingAction !== null}
                        onClick={() => handleResolveFinding(finding.id, "dismiss")}
                        className="text-xs h-7 px-2 border-red-200 text-red-800 hover:bg-red-100"
                      >
                        {resolvingFindingAction === `${finding.id}:dismiss` ? "Dismissing..." : "Dismiss"}
                      </Button>
                    </>
                  );
                })()}
              </div>
            </div>
          ))}
        </div>
      ) : aiFindings.some((f) => f.severity === "warning") ? (
        <div
          role="alert"
          className="flex flex-col gap-2 p-3.5 bg-amber-50 border border-amber-300 rounded-[var(--rl-radius-md)] text-xs text-amber-950"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-bold">
              Quotation Workspace Warnings ({aiFindings.filter((f) => f.severity === "warning").length})
            </span>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={reVerifying}
              onClick={handleReverifySession}
              className="text-xs h-6 px-2 border-amber-300 text-amber-900 hover:bg-amber-100"
            >
              {reVerifying ? "Verifying..." : "Re-verify vs PDF"}
            </Button>
          </div>
          {aiFindings
            .filter((f) => f.severity === "warning")
            .map((finding) => (
              <div
                key={finding.id}
                className="flex items-center justify-between gap-2 p-2 bg-white/85 border border-amber-200 rounded-[var(--rl-radius-sm)]"
              >
                <span>{finding.summary}</span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={resolvingFindingAction !== null}
                  onClick={() => handleResolveFinding(finding.id, "dismiss")}
                  className="text-[11px] h-6 px-2 shrink-0"
                >
                  Dismiss
                </Button>
              </div>
            ))}
        </div>
      ) : aiStatus === "verified" ? (
        <div
          role="status"
          className="flex items-center justify-between gap-3 px-3.5 py-2 bg-emerald-50 border border-emerald-200 rounded-[var(--rl-radius-sm)] text-xs text-emerald-950"
        >
          <div className="flex items-center gap-2 min-w-0">
            <ShieldCheck size={16} weight="fill" className="text-emerald-600 shrink-0" />
            <span className="font-semibold shrink-0">AI Verified</span>
            {aiSummary ? (
              <span className="text-emerald-800 truncate">{aiSummary}</span>
            ) : null}
          </div>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={reVerifying}
            onClick={handleReverifySession}
            className="text-xs h-6 px-2 border-emerald-300 text-emerald-900 hover:bg-emerald-100 shrink-0"
          >
            {reVerifying ? "Verifying..." : "Re-verify vs PDF"}
          </Button>
        </div>
      ) : null}
      {/* Vehicle Ownership Conflict Gate Banner */}
      {ownershipConflict?.has_conflict && !ownershipConflict?.resolved ? (
        <div
          role="alert"
          className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 p-4 bg-amber-50 border-2 border-amber-400 rounded-[var(--rl-radius-md)] text-amber-950 shadow-sm"
        >
          <div className="flex items-start gap-3.5">
            <div className="w-9 h-9 rounded-full bg-amber-200 text-amber-900 flex items-center justify-center shrink-0 mt-0.5">
              <Lock size={18} weight="bold" />
            </div>
            <div className="space-y-1">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-bold text-amber-950 text-sm">
                  Action Required: Vehicle Ownership Conflict Gate
                </span>
                <span className="text-[10px] font-bold uppercase tracking-wider bg-amber-200 text-amber-900 px-2 py-0.5 rounded">
                  PDF Export Locked
                </span>
              </div>
              <p className="text-xs text-amber-900/90 leading-relaxed">
                Vehicle <span className="font-mono font-bold bg-white/80 px-1.5 py-0.5 rounded border border-amber-200">{ownershipConflict.vehicle_no || formValues.vehicle_no}</span>
                {ownershipConflict.car_model ? ` (${ownershipConflict.car_model})` : ""} was previously registered to{" "}
                <span className="font-bold text-amber-950">{ownershipConflict.previous_owner}</span> (Inception: {ownershipConflict.previous_date || "Past Policy"}).{" "}
                This quotation is issued for <span className="font-bold text-amber-950">{ownershipConflict.current_owner || formValues.customer_name}</span>. Please verify ownership before issuing.
              </p>
            </div>
          </div>
          <Button
            type="button"
            variant="primary"
            size="sm"
            onClick={() => setConflictModalOpen(true)}
            className="bg-amber-800 hover:bg-amber-900 text-white shrink-0 font-semibold text-xs shadow-xs"
          >
            Resolve Ownership Conflict
          </Button>
        </div>
      ) : null}

      {/* Vehicle Ownership Resolution Confirmation Banner */}
      {ownershipConflict?.resolved && ownershipConflict.resolution ? (
        <div
          role="status"
          className="flex items-center justify-between gap-3 px-3.5 py-2.5 bg-emerald-50 border border-emerald-300 rounded-[var(--rl-radius-sm)] text-xs text-emerald-950"
        >
          <div className="flex items-center gap-2.5">
            <CheckCircle size={16} weight="fill" className="text-emerald-600 shrink-0" />
            <span>
              Ownership verified:{" "}
              <strong>
                {ownershipConflict.resolution.type === "car_sold_new_owner"
                  ? "Car Sold / Ownership Transferred"
                  : ownershipConflict.resolution.type === "old_quote_mistake"
                  ? "Corrected (Old Quote Was Mistake)"
                  : "Pending Geran Verification"}
              </strong>{" "}
              ({ownershipConflict.resolution.new_customer || formValues.customer_name})
            </span>
          </div>
          <span className="text-[11px] font-semibold text-emerald-700 bg-emerald-100/80 px-2 py-0.5 rounded">
            PDF Unlocked
          </span>
        </div>
      ) : null}

      {/* Sequential Owner Transfer Alert Banner */}
      {workspace?.display_options && (workspace.display_options as Record<string, any>).owner_change_alert ? (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 p-3.5 bg-amber-50/90 border border-amber-200 rounded-[var(--rl-radius-sm)]"
        >
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded bg-amber-100 flex items-center justify-center text-amber-800 shrink-0">
              <UserSwitch size={18} weight="bold" />
            </div>
            <div className="text-sm">
              <span className="font-semibold text-amber-900">Owner Changed: </span>
              {String((workspace.display_options as Record<string, any>).owner_change_alert.message || "Ownership discrepancy noted.")}
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <span className="text-xs bg-amber-200/70 text-amber-900 font-semibold px-2.5 py-1 rounded">
              Ownership Updated
            </span>
            {onDismissOwnerChangeAlert && (
              <Button
                variant="secondary"
                size="sm"
                disabled={dismissingOwnerAlert}
                className="text-xs h-7 px-2 border-amber-300 text-amber-900 hover:bg-amber-100"
                onClick={async () => {
                  setDismissingOwnerAlert(true);
                  setBannerError(null);
                  try {
                    await onDismissOwnerChangeAlert();
                  } catch (err) {
                    setBannerError(apiErrorMessage(err));
                  } finally {
                    setDismissingOwnerAlert(false);
                  }
                }}
              >
                {dismissingOwnerAlert ? "Dismissing..." : "Dismiss"}
              </Button>
            )}
          </div>
        </div>
      ) : null}

      {/* Customer Contact & Profile Discrepancy Alerts */}
      {discrepanciesList.length > 0
        ? discrepanciesList.map((disc, idx) => (
          <div
            key={`${disc.field}-${idx}`}
            role="alert"
            className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 p-3.5 bg-blue-50/90 border border-blue-200 rounded-[var(--rl-radius-sm)] shadow-xs"
          >
            <div className="flex items-center gap-3">
              <div className="w-8 h-8 rounded bg-blue-100 flex items-center justify-center text-blue-800 shrink-0 font-bold text-xs">
                ID
              </div>
              <div className="text-sm">
                <span className="font-semibold text-blue-900">Customer Profile Notice: </span>
                <span className="text-blue-800">{disc.message}</span>
              </div>
            </div>
            <div className="flex items-center gap-2 self-end sm:self-auto shrink-0">
              <Button
                variant="primary"
                size="sm"
                disabled={resolvingField !== null}
                className="bg-blue-600 hover:bg-blue-700 text-white text-xs h-7 px-2.5"
                onClick={async () => {
                  setResolvingField(`${disc.field}:update`);
                  setBannerError(null);
                  try {
                    await api(`/sessions/${workspace.session_id}/resolve-customer-discrepancy`, {
                      method: "POST",
                      body: JSON.stringify({ action: "update_master", field: disc.field, value: disc.detected }),
                    });
                    if (onRefresh) await onRefresh();
                  } catch (err) {
                    setBannerError(apiErrorMessage(err));
                  } finally {
                    setResolvingField(null);
                  }
                }}
              >
                {resolvingField === `${disc.field}:update` ? "Updating..." : "Update Master Profile"}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={resolvingField !== null}
                className="text-xs h-7 px-2 border-blue-300 text-blue-700 hover:bg-blue-100"
                onClick={async () => {
                  setResolvingField(`${disc.field}:dismiss`);
                  setBannerError(null);
                  try {
                    await api(`/sessions/${workspace.session_id}/resolve-customer-discrepancy`, {
                      method: "POST",
                      body: JSON.stringify({ action: "dismiss", field: disc.field }),
                    });
                    if (onRefresh) await onRefresh();
                  } catch (err) {
                    setBannerError(apiErrorMessage(err));
                  } finally {
                    setResolvingField(null);
                  }
                }}
              >
                {resolvingField === `${disc.field}:dismiss` ? "Saving..." : "Keep Current"}
              </Button>
            </div>
          </div>
        ))
        : null}
    </>
  );
}
