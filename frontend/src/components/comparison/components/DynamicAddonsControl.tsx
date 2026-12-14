"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { CaretDown, Check, Eye, EyeSlash, MagnifyingGlass, Plus, X } from "@phosphor-icons/react";
import type { DynamicAddonDefinition } from "../types";
import { useFloatingPopover } from "../hooks/useFloatingPopover";

export const DEFAULT_DYNAMIC_ADDON_CATALOG: DynamicAddonDefinition[] = [
  { key: "ehailing", label: "E-Hailing" },
  { key: "srcc", label: "Strike & Riot" },
  { key: "child_seat", label: "Child Safety" },
  { key: "respray", label: "Full Respray" },
  { key: "ev_battery", label: "EV Battery" },
  { key: "ev_other", label: "EV Protection" },
  { key: "cart", label: "CART" },
  { key: "key_care", label: "Key Care" },
  { key: "accessories", label: "Vehicle Accessories" },
  { key: "telematics", label: "Drive-Less Save-More" },
];

export interface DynamicAddonsControlProps {
  currentExtraAddons?: Record<string, string> | null;
  catalog?: DynamicAddonDefinition[];
  pinnedKeys?: string[];
  offeredKeys?: string[] | null;
  onSetAddon: (key: string, val: "Yes" | "No") => Promise<void> | void;
  onPinToggle?: (key: string, pin: boolean) => Promise<void> | void;
  onAddCustomAddon?: (label: string) => Promise<void> | void;
  showBundleRow?: boolean;
  hasBundles?: boolean;
  onToggleBundleRow?: (show: boolean) => Promise<void> | void;
  disabled?: boolean;
  label?: string;
}

/**
 * Searchable 2-Step '+ Add-on' selector:
 * 1) Choose which DB catalog or custom add-on rows appear in the comparison matrix.
 * 2) Toggle Included / Not Included for items offered by this insurer.
 */
export function DynamicAddonsControl({
  currentExtraAddons,
  catalog = DEFAULT_DYNAMIC_ADDON_CATALOG,
  pinnedKeys = [],
  offeredKeys = null,
  onSetAddon,
  onPinToggle,
  onAddCustomAddon,
  showBundleRow = false,
  hasBundles = false,
  onToggleBundleRow,
  disabled = false,
  label = "+ Add-on",
}: DynamicAddonsControlProps) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [customLabel, setCustomLabel] = useState("");
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [creatingCustom, setCreatingCustom] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleClose = useCallback(() => {
    setOpen(false);
    setErrorMsg(null);
  }, []);
  const { triggerRef, portalRef, coords } = useFloatingPopover(open, handleClose, 312);

  useEffect(() => {
    if (!open) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") handleClose();
    };
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open, handleClose]);

  const activeMap = currentExtraAddons || {};
  const pinnedSet = useMemo(() => new Set(pinnedKeys), [pinnedKeys]);
  const offeredSet = useMemo(() => (offeredKeys ? new Set(offeredKeys) : null), [offeredKeys]);

  const filteredCatalog = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return catalog;
    return catalog.filter(
      (def) => def.label.toLowerCase().includes(q) || def.key.toLowerCase().includes(q)
    );
  }, [catalog, search]);

  const handleChoose = async (key: string, val: "Yes" | "No") => {
    setSavingKey(key);
    setErrorMsg(null);
    try {
      await onSetAddon(key, val);
      setOpen(false);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update add-on.");
    } finally {
      setSavingKey(null);
    }
  };

  const handlePin = async (key: string, nextPin: boolean) => {
    if (!onPinToggle) return;
    setSavingKey(`pin:${key}`);
    setErrorMsg(null);
    try {
      await onPinToggle(key, nextPin);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update comparison row visibility.");
    } finally {
      setSavingKey(null);
    }
  };

  const handleCreateCustom = async () => {
    if (!onAddCustomAddon) return;
    const clean = customLabel.trim();
    if (!clean) {
      setErrorMsg("Enter a custom add-on name.");
      return;
    }
    setCreatingCustom(true);
    setErrorMsg(null);
    try {
      await onAddCustomAddon(clean);
      setCustomLabel("");
      setOpen(false);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to add custom add-on.");
    } finally {
      setCreatingCustom(false);
    }
  };

  return (
    <div ref={triggerRef} className="relative inline-block">
      <button
        type="button"
        disabled={disabled}
        onClick={() => {
          setErrorMsg(null);
          setOpen((v) => !v);
        }}
        className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] hover:bg-[#ebebef] hover:border-[#d1d1d6] px-2 py-1 text-[11px] font-semibold text-[#1b1717] transition-colors cursor-pointer disabled:opacity-50"
      >
        <Plus size={11} weight="bold" />
        <span>{label.replace(/^\+\s*/, "")}</span>
        <CaretDown size={10} weight="bold" className="text-[#6e6e73]" />
      </button>

      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={portalRef}
            style={{ top: `${coords.top}px`, left: `${coords.left}px` }}
            className="fixed z-[70] w-[312px] rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-[#ffffff] shadow-xl p-2.5 space-y-2 no-print"
          >
            <div className="flex items-center justify-between pb-1.5 border-b border-[#e5e5ea]">
              <div>
                <div className="text-[11px] font-bold text-[#1b1717]">Comparison Extra Add-ons</div>
                <div className="text-[9.5px] text-[#6e6e73]">
                  Show rows in comparison & toggle Included / Not Included
                </div>
              </div>
              <button
                type="button"
                onClick={handleClose}
                className="p-0.5 text-[#6e6e73] hover:text-[#1b1717] rounded-[var(--rl-radius-sm)] cursor-pointer"
                aria-label="Close add-on menu"
              >
                <X size={12} weight="bold" />
              </button>
            </div>

            {catalog.length > 5 && (
              <div className="relative">
                <MagnifyingGlass
                  size={12}
                  weight="bold"
                  className="absolute left-2 top-1/2 -translate-y-1/2 text-[#8e8e93]"
                />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search add-ons..."
                  className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] pl-6 pr-2 py-1 text-[11px] text-[#1b1717] focus:border-[#1b1717] focus:bg-white focus:outline-none"
                />
              </div>
            )}

            {hasBundles && onToggleBundleRow && (
              <div className="flex items-center justify-between rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7]/70 px-2 py-1">
                <span className="text-[10.5px] font-semibold text-[#1b1717]">
                  Bundle / PA Plan Row
                </span>
                <button
                  type="button"
                  disabled={savingKey === "bundle_row"}
                  onClick={async () => {
                    setSavingKey("bundle_row");
                    try {
                      await onToggleBundleRow(!showBundleRow);
                    } catch (err: any) {
                      setErrorMsg(err?.message || "Failed to toggle bundle row.");
                    } finally {
                      setSavingKey(null);
                    }
                  }}
                  className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2 py-0.5 text-[10px] font-semibold cursor-pointer ${
                    showBundleRow
                      ? "bg-[#1b1717] text-white border-[#1b1717]"
                      : "bg-white text-[#6e6e73] border-[#e5e5ea]"
                  }`}
                >
                  {showBundleRow ? <Eye size={10} weight="bold" /> : <EyeSlash size={10} weight="bold" />}
                  {showBundleRow ? "Shown" : "Hidden"}
                </button>
              </div>
            )}

            <div className="max-h-56 overflow-y-auto space-y-1 pr-0.5">
              {filteredCatalog.length === 0 ? (
                <div className="py-3 text-center text-[11px] text-[#8e8e93]">
                  No matching add-ons found.
                </div>
              ) : (
                filteredCatalog.map((def) => {
                  const cur = activeMap[def.key];
                  const isYes = cur === "Yes";
                  const isNo = cur === "No";
                  const isPinned = pinnedSet.has(def.key);
                  const isOffered =
                    Boolean(def.is_custom) ||
                    !offeredSet ||
                    offeredSet.has(def.key) ||
                    isYes;
                  const busy = savingKey === def.key || savingKey === `pin:${def.key}`;

                  return (
                    <div
                      key={def.key}
                      className="flex items-center justify-between gap-1.5 rounded-[var(--rl-radius-sm)] px-1.5 py-1 hover:bg-[#f5f5f7]"
                    >
                      <div className="min-w-0 flex items-center gap-1">
                        {onPinToggle && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handlePin(def.key, !isPinned)}
                            title={isPinned ? "Hide row from comparison" : "Show row in comparison"}
                            className={`p-1 rounded-[var(--rl-radius-sm)] border cursor-pointer shrink-0 transition-colors ${
                              isPinned
                                ? "bg-[#1b1717] text-white border-[#1b1717]"
                                : "bg-white text-[#8e8e93] border-[#e5e5ea] hover:text-[#1b1717]"
                            }`}
                          >
                            {isPinned ? <Eye size={10} weight="bold" /> : <EyeSlash size={10} weight="bold" />}
                          </button>
                        )}
                        <span className="text-[11px] font-semibold text-[#1b1717] truncate" title={def.label}>
                          {def.label}
                        </span>
                        {def.is_custom && (
                          <span className="rounded bg-amber-50 border border-amber-200 px-1 py-0 text-[9px] font-bold text-amber-800 shrink-0">
                            Custom
                          </span>
                        )}
                      </div>

                      {isOffered ? (
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleChoose(def.key, "Yes")}
                            className={`inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border px-1.5 py-0.5 text-[10px] font-semibold cursor-pointer transition-colors ${
                              isYes
                                ? "bg-emerald-700 text-white border-emerald-700"
                                : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-emerald-50"
                            }`}
                          >
                            {isYes && <Check size={9} weight="bold" />}
                            Included
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleChoose(def.key, "No")}
                            className={`rounded-[var(--rl-radius-sm)] border px-1.5 py-0.5 text-[10px] font-semibold cursor-pointer transition-colors ${
                              isNo
                                ? "bg-[#1b1717] text-white border-[#1b1717]"
                                : "bg-white text-[#6e6e73] border-[#e5e5ea] hover:bg-neutral-100"
                            }`}
                          >
                            No
                          </button>
                        </div>
                      ) : (
                        <span
                          className="text-[9.5px] font-medium text-[#8e8e93] shrink-0"
                          title="Not offered in this insurer's catalog"
                        >
                          Not Offered
                        </span>
                      )}
                    </div>
                  );
                })
              )}
            </div>

            {onAddCustomAddon && (
              <div className="pt-1.5 border-t border-[#e5e5ea] space-y-1">
                <div className="text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
                  Add Custom Add-on
                </div>
                <div className="flex items-center gap-1">
                  <input
                    type="text"
                    maxLength={80}
                    value={customLabel}
                    onChange={(e) => setCustomLabel(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        void handleCreateCustom();
                      }
                    }}
                    placeholder="e.g. Special Endorsement..."
                    className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-1 text-[11px] text-[#1b1717] focus:border-[#1b1717] focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={creatingCustom || !customLabel.trim()}
                    onClick={() => void handleCreateCustom()}
                    className="shrink-0 rounded-[var(--rl-radius-sm)] bg-[#1b1717] text-white px-2 py-1 text-[10.5px] font-semibold hover:bg-black disabled:opacity-50 cursor-pointer"
                  >
                    {creatingCustom ? "..." : "Add"}
                  </button>
                </div>
              </div>
            )}

            {errorMsg && (
              <p className="text-[10px] font-semibold text-[#ed1c24]">{errorMsg}</p>
            )}
          </div>,
          document.body
        )}
    </div>
  );
}
