/* eslint-disable @next/next/no-img-element */
"use client";

import React from "react";
import type {
  CompanyAddonCatalog,
  ComparisonEntry,
  DynamicAddonDefinition,
  RoundingMode,
  TenureSpec,
} from "../../types";
import {
  formatCoveragePeriodLong,
  formatVehicleSummary,
  resolveHeaderVehicleField,
} from "../formatters";
import {
  DEFAULT_BETTERMENT_NOTES,
  type BettermentNotesConfig,
  type SnapshotVisibilityMap,
} from "../types";
import { ExecutiveSnapshotCard } from "./ExecutiveSnapshotCard";

export interface ExecutiveSnapshotTemplateProps {
  tenure: TenureSpec;
  snapshotVisibleCards: ComparisonEntry[];
  activeWinnerPeriod: string;
  visibleRanksMap: Record<string, number>;
  ncdData?: {
    current?: number | null;
    next?: number | null;
  };
  roundingMode?: RoundingMode;
  activeDynamicAddons?: DynamicAddonDefinition[];
  companyAddonCatalogs?: Record<string, CompanyAddonCatalog>;
  showBundleRow?: boolean;
  visibility: SnapshotVisibilityMap;
  hiddenAddons: Record<string, boolean>;
  bettermentNotes?: BettermentNotesConfig;
  highlightedCardIds?: ReadonlySet<string>;
  failedLogos: Record<string, boolean>;
  onLogoError: (logoKey: string) => void;
}

export function ExecutiveSnapshotTemplate({
  tenure,
  snapshotVisibleCards,
  activeWinnerPeriod,
  visibleRanksMap,
  ncdData,
  roundingMode = "exact",
  activeDynamicAddons = [],
  companyAddonCatalogs = {},
  showBundleRow = false,
  visibility,
  hiddenAddons,
  bettermentNotes = DEFAULT_BETTERMENT_NOTES,
  highlightedCardIds,
  failedLogos,
  onLogoError,
}: ExecutiveSnapshotTemplateProps) {
  const cardCount = snapshotVisibleCards.length;
  const isCompact = cardCount >= 3;
  const isDense = cardCount >= 4;
  const isWideMulti = cardCount >= 5;

  const gapPx = cardCount <= 1 ? 0 : cardCount === 2 ? 20 : cardCount <= 6 ? 16 : 14;
  const dynamicCardWidthPx = cardCount <= 6 ? 348 : 332;

  const canvasWidthPx =
    cardCount <= 1
      ? 1140
      : cardCount === 2
        ? 1180
        : cardCount === 3
          ? 1280
          : 80 + cardCount * dynamicCardWidthPx + (cardCount - 1) * gapPx;

  const gridStyle: React.CSSProperties =
    cardCount <= 1
      ? {
          gridTemplateColumns: "minmax(0, 520px)",
          justifyContent: "center",
        }
      : {
          gridTemplateColumns: `repeat(${cardCount}, minmax(0, 1fr))`,
          gridAutoFlow: "column",
          gap: `${gapPx}px`,
        };

  const headerVehicle = resolveHeaderVehicleField(tenure);
  const fixedCostsDisplay = (tenure.fixed_costs_total ?? 0).toLocaleString("en-MY", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const payableSublabel =
    tenure.include_road_tax === false && tenure.include_runner_fee === false
      ? "(Motor Insurance only)"
      : tenure.include_road_tax === false
        ? "(including Runner Fee)"
        : tenure.include_runner_fee === false
          ? "(including Road tax)"
          : "(including Road tax & Runner Fee)";

  const hasMotorDiscount = (tenure.motor_discount_pct ?? 0) > 0;
  const hasQuotationDiscount = (tenure.quotation_discount ?? 0) > 0;
  const hasAnyDiscountLines =
    visibility.discounts && (hasMotorDiscount || hasQuotationDiscount);

  const showMetadataColumn =
    visibility.customer_name ||
    visibility.vehicle_no ||
    visibility.vehicle_summary ||
    visibility.roadtax_runner_fee ||
    hasAnyDiscountLines ||
    visibility.coverage_period;

  const showMetadataBand = showMetadataColumn || visibility.contact_qr;
  const visibleDynamicAddons = activeDynamicAddons.filter(
    (addon) => !hiddenAddons[addon.key]
  );

  return (
    <div
      className="bg-white text-[#1B1717] overflow-hidden"
      style={{
        width: `${canvasWidthPx}px`,
        minWidth: `${canvasWidthPx}px`,
        fontFamily: "var(--font-inter), Inter, system-ui, -apple-system, sans-serif",
      }}
    >
      {/* Top Brand & Title Header */}
      <div className="px-10 pt-8 pb-4 flex items-center justify-between gap-6">
        <div className="shrink-0">
          <img
            src="/assets/brand/logo-horizontal-black.png"
            alt="Risk Locker"
            loading="eager"
            style={{ height: "44px", width: "auto", objectFit: "contain", display: "block" }}
          />
        </div>

        <div className="text-right">
          <h2
            className="font-bold tracking-tight"
            style={{ fontSize: "27px", lineHeight: 1.15, letterSpacing: "-0.02em" }}
          >
            <span style={{ color: "#1B1717" }}>Motor Quotation </span>
            <span style={{ color: "#ED1C24" }}>Comparison</span>
          </h2>
        </div>
      </div>

      {/* Metadata & Contact QR Row (auto-collapses if all items hidden) */}
      {showMetadataBand && (
        <>
          <div className="px-10 pb-5 flex items-end justify-between gap-6">
            {showMetadataColumn ? (
              <div className="min-w-0">
                {visibility.customer_name && (
                  <p
                    className="font-extrabold uppercase tracking-tight mb-2"
                    style={{ fontSize: "18px", color: "#1B1717", lineHeight: 1.2 }}
                  >
                    {(tenure.customer_name || "VALUED CUSTOMER").toUpperCase()}
                  </p>
                )}

                <div className="text-[13px] leading-[1.45] space-y-0.5">
                  {visibility.vehicle_no && (
                    <div className="flex items-baseline gap-1.5">
                      <span className="font-medium" style={{ color: "#3F3F46" }}>
                        {headerVehicle.label}
                      </span>
                      <span className="font-bold" style={{ color: "#1B1717" }}>
                        {headerVehicle.value}
                      </span>
                    </div>
                  )}

                  {visibility.vehicle_summary && (
                    <div className="flex items-baseline gap-1.5">
                      <span className="font-medium" style={{ color: "#3F3F46" }}>
                        Vehicle :
                      </span>
                      <span className="font-bold" style={{ color: "#1B1717" }}>
                        {formatVehicleSummary(tenure)}
                      </span>
                    </div>
                  )}

                  {visibility.roadtax_runner_fee && (
                    <div className="flex items-baseline gap-1.5">
                      <span className="font-medium" style={{ color: "#3F3F46" }}>
                        Roadtax &amp; Runner Fee :
                      </span>
                      <span className="font-bold tabular-nums" style={{ color: "#1B1717" }}>
                        MYR {fixedCostsDisplay}
                      </span>
                    </div>
                  )}

                  {visibility.discounts && hasMotorDiscount && (
                    <div
                      className="flex items-baseline gap-1.5 font-semibold"
                      style={{ color: "#15803D" }}
                    >
                      <span>Motor Insurance Discount :</span>
                      <span className="font-bold tabular-nums">
                        -
                        {(tenure.motor_discount_pct ?? 0) % 1 === 0
                          ? (tenure.motor_discount_pct ?? 0).toFixed(0)
                          : tenure.motor_discount_pct}
                        %
                      </span>
                    </div>
                  )}

                  {visibility.discounts && hasQuotationDiscount && (
                    <div
                      className="flex items-baseline gap-1.5 font-semibold"
                      style={{ color: "#15803D" }}
                    >
                      <span>Quotation Discount :</span>
                      <span className="font-bold tabular-nums">
                        - MYR{" "}
                        {(tenure.quotation_discount ?? 0).toLocaleString("en-MY", {
                          minimumFractionDigits: 2,
                          maximumFractionDigits: 2,
                        })}
                      </span>
                    </div>
                  )}

                  {visibility.coverage_period && (
                    <div className="flex items-baseline gap-1.5">
                      <span className="font-medium" style={{ color: "#3F3F46" }}>
                        Coverage Period :
                      </span>
                      <span className="font-bold" style={{ color: "#1B1717" }}>
                        {formatCoveragePeriodLong(activeWinnerPeriod)}
                      </span>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div />
            )}

            {visibility.contact_qr && (
              <div className="flex items-center justify-end shrink-0">
                <div className="flex items-center gap-3">
                  <div
                    className="text-[11px] font-semibold leading-[1.3] text-right"
                    style={{ color: "#27272A" }}
                  >
                    <div>Contact Us For</div>
                    <div>More Information</div>
                  </div>
                  <img
                    src="/assets/whatsapp_qr_dark.png"
                    alt="Contact Us QR"
                    loading="eager"
                    style={{
                      width: "64px",
                      height: "64px",
                      objectFit: "contain",
                      display: "block",
                      flexShrink: 0,
                    }}
                  />
                </div>
              </div>
            )}
          </div>

          <div className="mx-10 border-t border-[#E5E7EB]" />
        </>
      )}

      {/* Insurer Comparison Cards Grid */}
      <div
        className={`px-10 ${showMetadataBand ? "pt-5" : "pt-2"} ${
          !visibility.tagline && !visibility.footer_banner ? "pb-8" : "pb-4"
        }`}
      >
        <div className="grid" style={gridStyle}>
          {snapshotVisibleCards.map((card, idx) => {
            const cardCatalog =
              (card.company_id && companyAddonCatalogs[card.company_id]) ||
              Object.values(companyAddonCatalogs).find(
                (cat) =>
                  cat?.company_code &&
                  cat.company_code.toLowerCase() === String(card.company_name || "").trim().toLowerCase()
              ) ||
              null;
            return (
              <ExecutiveSnapshotCard
                key={card.id}
                card={card}
                rankNum={visibleRanksMap[card.id] || card.rank || idx + 1}
                tenure={tenure}
                ncdData={ncdData}
                roundingMode={roundingMode}
                payableSublabel={payableSublabel}
                visibleDynamicAddons={visibleDynamicAddons}
                visibility={visibility}
                bettermentNotes={bettermentNotes}
                companyCatalog={cardCatalog}
                showBundleRow={showBundleRow}
                isManuallyHighlighted={Boolean(highlightedCardIds?.has(card.id))}
                isCompact={isCompact}
                isDense={isDense}
                isWideMulti={isWideMulti}
                failedLogos={failedLogos}
                onLogoError={onLogoError}
              />
            );
          })}
        </div>
      </div>

      {/* Tagline */}
      {visibility.tagline && (
        <div className={`pt-4 ${visibility.footer_banner ? "pb-5" : "pb-7"} text-center`}>
          <p
            style={{
              fontFamily: 'Georgia, "Times New Roman", Times, serif',
              fontVariant: "small-caps",
              fontSize: "19px",
              letterSpacing: "0.06em",
              color: "#27272A",
              margin: 0,
            }}
          >
            Your Shield Against The Unexpected
          </p>
        </div>
      )}

      {/* Full-Bleed Red Footer Banner */}
      {visibility.footer_banner && (
        <div
          className={`h-[46px] px-10 flex items-center justify-between ${
            visibility.tagline ? "" : "mt-4"
          }`}
          style={{ backgroundColor: "#ED1C24", color: "#FFFFFF" }}
        >
          <div className="flex items-center gap-2.5 text-[14.5px] font-bold tracking-[0.03em]">
            <span>CONFIDENTIAL</span>
            <span className="opacity-85">|</span>
            <span>RISKLOCKER SDN.BHD.</span>
          </div>

          <div className="flex items-center gap-9 text-[12.5px] font-medium">
            <div className="flex items-center gap-2.5">
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="currentColor"
                aria-hidden="true"
                style={{ flexShrink: 0 }}
              >
                <path d="M4 21h16v-2h-1V9h-5V4H5v15H4v2zm3-15h5v13H7V6zm7 5h3v8h-3v-8zM9 8h1.5v2H9V8zm0 3.5h1.5v2H9v-2zm0 3.5h1.5v2H9v-2z" />
              </svg>
              <span>011 1011 6880 ( Office )</span>
            </div>

            <div className="flex items-center gap-2.5">
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="currentColor"
                aria-hidden="true"
                style={{ flexShrink: 0 }}
              >
                <path d="M20 4H4c-1.1 0-1.99.9-1.99 2L2 18c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2zm0 4l-8 5-8-5V6l8 5 8-5v2z" />
              </svg>
              <span>admin@risklocker.com</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
