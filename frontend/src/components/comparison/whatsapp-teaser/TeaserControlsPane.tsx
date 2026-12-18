"use client";

import React, { useState } from "react";
import { CaretDown, CaretUp, PencilSimple, Trash } from "@phosphor-icons/react";
import type {
  RoadtaxPresetKey,
  TeaserOptions,
  TeaserQuoteMode,
  TeaserStudioState,
  WhatsAppTeaserTemplate,
} from "./types";

type TeaserControlsPaneProps = {
  studio: TeaserStudioState;
  quoteMode: TeaserQuoteMode;
  selectedEntryIds: string[];
  activeTemplateId: string | null;
  activeBuiltinId: TeaserOptions["format"];
  activeRoadtaxPreset: RoadtaxPresetKey | null;
  options: TeaserOptions;
  deletingTemplateId: string | null;
  onToggleEntry: (entryId: string) => void;
  onSelectAllVisible: () => void;
  onSelectRecommended: () => void;
  onSelectRoadtaxPreset: (key: RoadtaxPresetKey) => void;
  onSelectBuiltin: (styleId: TeaserOptions["format"]) => void;
  onSelectSavedTemplate: (tpl: WhatsAppTeaserTemplate) => void;
  onEditTemplate: (tpl: WhatsAppTeaserTemplate) => void;
  onDeleteTemplate: (tplId: string) => void;
  onOptionChange: <K extends keyof TeaserOptions>(key: K, value: TeaserOptions[K]) => void;
};

export function TeaserControlsPane({
  studio,
  quoteMode,
  selectedEntryIds,
  activeTemplateId,
  activeBuiltinId,
  activeRoadtaxPreset,
  options,
  deletingTemplateId,
  onToggleEntry,
  onSelectAllVisible,
  onSelectRecommended,
  onSelectRoadtaxPreset,
  onSelectBuiltin,
  onSelectSavedTemplate,
  onEditTemplate,
  onDeleteTemplate,
  onOptionChange,
}: TeaserControlsPaneProps) {
  const [showMoreOptions, setShowMoreOptions] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const hasEntries = studio.entries.length > 0;
  const recommendedCount = studio.entries.filter((e) => e.is_recommended).length;
  const rt12m = studio.tenure.road_tax_12m ?? studio.tenure.road_tax ?? 0;
  const rt6m = studio.tenure.road_tax_6m ?? 0;

  return (
    <div className="lg:col-span-5 border-b lg:border-b-0 lg:border-r border-[var(--rl-border)] overflow-y-auto p-4 grid gap-4 content-start bg-[#fafafa]">
      {/* 1. Quotation & Roadtax */}
      <section className="grid gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 flex-wrap">
            <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              1. Quotation &amp; Roadtax
            </span>
            {hasEntries && (
              <label
                title="Show recalculated motor insurance without add-ons/perils (Basic - NCD + 8% SST + RM 10 Stamp)"
                className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-semibold cursor-pointer transition-colors select-none ${
                  options.include_no_perils
                    ? "border-emerald-600 bg-emerald-50 text-emerald-900"
                    : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:bg-neutral-50"
                }`}
              >
                <input
                  type="checkbox"
                  checked={options.include_no_perils}
                  onChange={(e) => onOptionChange("include_no_perils", e.target.checked)}
                  className="h-3.5 w-3.5 accent-emerald-600 cursor-pointer"
                />
                <span>Premium (No Perils)</span>
              </label>
            )}
          </div>
          {hasEntries && (
            <div className="flex items-center gap-1.5 text-[11px]">
              <button
                type="button"
                onClick={onSelectAllVisible}
                className="font-semibold text-[var(--rl-text-strong)] hover:underline"
              >
                All ({studio.entries.length})
              </button>
              {recommendedCount > 0 && (
                <>
                  <span className="text-[var(--rl-text-muted)]">·</span>
                  <button
                    type="button"
                    onClick={onSelectRecommended}
                    className="font-semibold text-emerald-700 hover:underline"
                  >
                    Recommended ({recommendedCount})
                  </button>
                </>
              )}
            </div>
          )}
        </div>

        {!hasEntries ? (
          <div className="rounded-lg border border-dashed border-[var(--rl-border)] bg-white px-3 py-2 text-[11.5px] text-[var(--rl-text-muted)]">
            No visible quotations yet — select a Roadtax Message below or upload a quote.
          </div>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {studio.entries.map((e) => {
              const active = !activeRoadtaxPreset && selectedEntryIds.includes(e.id);
              return (
                <button
                  key={e.id}
                  type="button"
                  onClick={() => onToggleEntry(e.id)}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[12px] font-medium transition-all ${
                    active
                      ? "border-emerald-600 bg-emerald-50 text-emerald-950 shadow-2xs"
                      : "border-[var(--rl-border)] bg-white text-[var(--rl-text-muted)] hover:bg-neutral-50"
                  }`}
                >
                  <span
                    className={`inline-flex h-3.5 w-3.5 items-center justify-center rounded border text-[9px] ${
                      active ? "border-emerald-600 bg-emerald-600 text-white" : "border-neutral-300 bg-white"
                    }`}
                  >
                    {active ? "✓" : ""}
                  </span>
                  <span className="truncate max-w-[140px]">{e.display_company_name}</span>
                  {e.is_recommended && <span className="text-amber-500">★</span>}
                  <span className="font-mono text-[11px] opacity-80">
                    RM {e.final_payable.toLocaleString("en-MY", {
                      minimumFractionDigits: options.pricing_precision === "whole" ? 0 : 2,
                      maximumFractionDigits: options.pricing_precision === "whole" ? 0 : 2,
                    })}
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {/* Roadtax Quick Message Buttons */}
        {studio.roadtax_presets && (
          <div className="pt-1.5 border-t border-[var(--rl-border)]/80 space-y-1.5">
            <span className="block text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Roadtax Messages
            </span>
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => onSelectRoadtaxPreset("12m")}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11.5px] font-semibold transition-all cursor-pointer ${
                  activeRoadtaxPreset === "12m"
                    ? "border-[#1b1717] bg-[#1b1717] text-white shadow-2xs"
                    : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-neutral-400"
                }`}
              >
                <span>Roadtax - 12 months</span>
                {rt12m > 0 && (
                  <span className={`font-mono text-[10.5px] ${activeRoadtaxPreset === "12m" ? "text-emerald-300" : "text-neutral-500"}`}>
                    RM {rt12m.toFixed(2)}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={() => onSelectRoadtaxPreset("6m")}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11.5px] font-semibold transition-all cursor-pointer ${
                  activeRoadtaxPreset === "6m"
                    ? "border-[#1b1717] bg-[#1b1717] text-white shadow-2xs"
                    : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-neutral-400"
                }`}
              >
                <span>Roadtax - 6 months</span>
                {rt6m > 0 && (
                  <span className={`font-mono text-[10.5px] ${activeRoadtaxPreset === "6m" ? "text-emerald-300" : "text-neutral-500"}`}>
                    RM {rt6m.toFixed(2)}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={() => onSelectRoadtaxPreset("max")}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11.5px] font-semibold transition-all cursor-pointer ${
                  activeRoadtaxPreset === "max"
                    ? "border-[#1b1717] bg-[#1b1717] text-white shadow-2xs"
                    : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-neutral-400"
                }`}
              >
                <span>Roadtax - Maximum Period</span>
              </button>
            </div>
          </div>
        )}
      </section>

      {/* 2. Message Style & Saved Templates */}
      <section className={`grid gap-2.5 ${!hasEntries ? "opacity-50 pointer-events-none" : ""}`}>
        <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
          2. Style &amp; Templates
        </span>

        <div className="grid grid-cols-2 gap-1.5">
          {studio.builtin_styles.map((style) => {
            const active = !activeRoadtaxPreset && !activeTemplateId && activeBuiltinId === style.id;
            return (
              <button
                key={style.id}
                type="button"
                disabled={!hasEntries}
                title={style.description}
                onClick={() => onSelectBuiltin(style.id)}
                className={`text-left rounded-lg border px-3 py-2 text-[12px] font-bold transition-all ${
                  active
                    ? "border-[var(--rl-black)] bg-white text-[var(--rl-text-strong)] shadow-2xs ring-1 ring-[var(--rl-black)]"
                    : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-neutral-300"
                }`}
              >
                {style.name}
              </button>
            );
          })}
        </div>

        {studio.templates.length > 0 && (
          <div className="grid gap-1.5 pt-0.5 max-h-40 overflow-y-auto pr-0.5">
            {studio.templates.map((tpl) => {
              const active = !activeRoadtaxPreset && activeTemplateId === tpl.id;
              const isDefault = tpl.is_default_single || tpl.is_default_multi;
              const isConfirmingDel = confirmDeleteId === tpl.id;
              return (
                <div
                  key={tpl.id}
                  className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 transition-all ${
                    active
                      ? "border-emerald-600 bg-emerald-50/70 ring-1 ring-emerald-600"
                      : "border-[var(--rl-border)] bg-white hover:border-neutral-300"
                  }`}
                >
                  <button
                    type="button"
                    disabled={!hasEntries}
                    onClick={() => {
                      setConfirmDeleteId(null);
                      onSelectSavedTemplate(tpl);
                    }}
                    className="flex-1 min-w-0 flex items-center gap-1.5 text-left"
                  >
                    <span className="text-[12px] font-semibold text-[var(--rl-text-strong)] truncate">
                      {tpl.name}
                    </span>
                    {isDefault && (
                      <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800 shrink-0">
                        Default
                      </span>
                    )}
                  </button>
                  <div className="flex items-center gap-1 shrink-0">
                    {isConfirmingDel ? (
                      <>
                        <button
                          type="button"
                          disabled={deletingTemplateId === tpl.id}
                          onClick={() => {
                            setConfirmDeleteId(null);
                            onDeleteTemplate(tpl.id);
                          }}
                          className="rounded bg-red-600 px-1.5 py-0.5 text-[10px] font-semibold text-white hover:bg-red-700 disabled:opacity-40"
                        >
                          {deletingTemplateId === tpl.id ? "..." : "Confirm"}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="rounded border border-[var(--rl-border)] bg-white px-1.5 py-0.5 text-[10px] font-medium text-[var(--rl-text-muted)] hover:bg-neutral-50"
                        >
                          Cancel
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          type="button"
                          title="Edit template"
                          onClick={() => onEditTemplate(tpl)}
                          className="rounded p-1 text-[var(--rl-text-muted)] hover:bg-black/5 hover:text-[var(--rl-text-strong)]"
                        >
                          <PencilSimple size={13} weight="bold" />
                        </button>
                        <button
                          type="button"
                          title="Delete template"
                          disabled={deletingTemplateId === tpl.id}
                          onClick={() => setConfirmDeleteId(tpl.id)}
                          className="rounded p-1 text-[var(--rl-text-muted)] hover:bg-red-50 hover:text-red-600 disabled:opacity-40"
                        >
                          <Trash size={13} weight="bold" />
                        </button>
                      </>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* 3. Quick Settings */}
      <section className={`grid gap-2 ${!hasEntries ? "opacity-50 pointer-events-none" : ""}`}>
        <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
          3. Language & Tone
        </span>
        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className="block text-[11px] font-semibold text-[var(--rl-text-muted)] mb-1">
              Language
            </label>
            <select
              value={options.language}
              onChange={(e) => onOptionChange("language", e.target.value as TeaserOptions["language"])}
              className="w-full rounded-lg border border-[var(--rl-border)] bg-white px-2.5 py-1.5 text-[12px]"
            >
              <option value="en">English</option>
              <option value="bm">Bahasa Melayu</option>
              <option value="manglish">Manglish (Casual MY)</option>
              <option value="zh">Chinese (中文)</option>
              <option value="en_bm">Bilingual (EN + BM)</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-[var(--rl-text-muted)] mb-1">
              Tone
            </label>
            <select
              value={options.tone}
              onChange={(e) => onOptionChange("tone", e.target.value as TeaserOptions["tone"])}
              className="w-full rounded-lg border border-[var(--rl-border)] bg-white px-2.5 py-1.5 text-[12px]"
            >
              <option value="professional">Professional</option>
              <option value="friendly">Friendly</option>
              <option value="direct">Short & Direct</option>
              <option value="casual">Casual</option>
            </select>
          </div>
        </div>
      </section>

      {/* 4. Collapsible More Options */}
      <section className={`rounded-lg border border-[var(--rl-border)] bg-white overflow-hidden ${!hasEntries ? "opacity-50 pointer-events-none" : ""}`}>
        <button
          type="button"
          onClick={() => setShowMoreOptions((v) => !v)}
          className="w-full flex items-center justify-between px-3 py-2 text-[12px] font-semibold text-[var(--rl-text-strong)] hover:bg-neutral-50"
        >
          <span>More Options (Audience, Emojis, Details)</span>
          {showMoreOptions ? <CaretUp size={14} weight="bold" /> : <CaretDown size={14} weight="bold" />}
        </button>

        {showMoreOptions && (
          <div className="px-3 pb-3 pt-2 border-t border-[var(--rl-border)] grid gap-2.5 text-[12px]">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Audience</label>
                <select
                  value={options.audience}
                  onChange={(e) => onOptionChange("audience", e.target.value as TeaserOptions["audience"])}
                  className="w-full rounded border border-[var(--rl-border)] bg-white px-2 py-1 text-[12px]"
                >
                  <option value="client">Direct Client</option>
                  <option value="corporate">Corporate / Fleet PIC</option>
                  <option value="subagent">Subagent / Broker</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Emojis</label>
                <select
                  value={options.emoji_level}
                  onChange={(e) => onOptionChange("emoji_level", e.target.value as TeaserOptions["emoji_level"])}
                  className="w-full rounded border border-[var(--rl-border)] bg-white px-2 py-1 text-[12px]"
                >
                  <option value="clean">Clean</option>
                  <option value="none">None (Plain)</option>
                  <option value="expressive">Expressive</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Roadtax & Runner</label>
                <select
                  value={options.roadtax_mode}
                  onChange={(e) => onOptionChange("roadtax_mode", e.target.value as TeaserOptions["roadtax_mode"])}
                  className="w-full rounded border border-[var(--rl-border)] bg-white px-2 py-1 text-[12px]"
                >
                  <option value="auto">Auto (Hide RM 0)</option>
                  <option value="combined">Combined</option>
                  <option value="split">Split Separately</option>
                  <option value="hide">Hide</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Discount Display</label>
                <select
                  value={options.discount_mode}
                  onChange={(e) => onOptionChange("discount_mode", e.target.value as TeaserOptions["discount_mode"])}
                  className="w-full rounded border border-[var(--rl-border)] bg-white px-2 py-1 text-[12px]"
                >
                  <option value="show_savings">Show Savings</option>
                  <option value="net_only">Net Payable Only</option>
                </select>
              </div>
            </div>

            <div>
              <label className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Closing Call-to-Action</label>
              <select
                value={options.cta_mode}
                onChange={(e) => onOptionChange("cta_mode", e.target.value as TeaserOptions["cta_mode"])}
                className="w-full rounded border border-[var(--rl-border)] bg-white px-2 py-1 text-[12px]"
              >
                <option value="ask_preference">Ask Preferred Insurer</option>
                <option value="ready_confirm">Ask to Reply CONFIRM</option>
                <option value="pdf_attached">Quotation PDF Attached</option>
                <option value="none">No Closing Line</option>
              </select>
            </div>

            <div className="grid grid-cols-2 gap-1.5 pt-1">
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={options.include_perils}
                  onChange={(e) => onOptionChange("include_perils", e.target.checked)}
                />
                <span>Add-ons / Perils</span>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={options.include_specs}
                  onChange={(e) => onOptionChange("include_specs", e.target.checked)}
                />
                <span>Towing & Betterment</span>
              </label>
              {quoteMode === "multi" && (
                <label className="inline-flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={options.include_recommendation}
                    onChange={(e) => onOptionChange("include_recommendation", e.target.checked)}
                  />
                  <span>Recommended Footer</span>
                </label>
              )}
              {studio.has_previous_policy && (
                <label className="inline-flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={options.include_yoy}
                    onChange={(e) => onOptionChange("include_yoy", e.target.checked)}
                  />
                  <span>Last Year Delta</span>
                </label>
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
