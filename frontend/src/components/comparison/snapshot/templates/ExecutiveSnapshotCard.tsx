/* eslint-disable @next/next/no-img-element */
"use client";

import React from "react";
import {
  formatTitleCaseInsurerName,
  getCompanyInitials,
  getCompanyLogoPath,
} from "@/lib/company-logos";
import { formatMoneyWithRounding } from "../../types";
import type {
  ComparisonEntry,
  DynamicAddonDefinition,
  RoundingMode,
  TenureSpec,
} from "../../types";
import { buildCardSpecRows, resolveCardRef } from "../formatters";
import type { SnapshotVisibilityMap } from "../types";

interface ExecutiveSnapshotCardProps {
  card: ComparisonEntry;
  rankNum: number;
  tenure: TenureSpec;
  ncdData?: {
    current?: number | null;
    next?: number | null;
  };
  roundingMode: RoundingMode;
  payableSublabel: string;
  visibleDynamicAddons: DynamicAddonDefinition[];
  visibility: SnapshotVisibilityMap;
  isCompact: boolean;
  isDense: boolean;
  isWideMulti: boolean;
  failedLogos: Record<string, boolean>;
  onLogoError: (logoKey: string) => void;
}

export function ExecutiveSnapshotCard({
  card,
  rankNum,
  tenure,
  ncdData,
  roundingMode,
  payableSublabel,
  visibleDynamicAddons,
  visibility,
  isCompact,
  isDense,
  isWideMulti,
  failedLogos,
  onLogoError,
}: ExecutiveSnapshotCardProps) {
  const isTopRank = rankNum === 1;
  const logoPath = getCompanyLogoPath(card.company_name);
  const logoKey = `${card.id}:${logoPath ?? ""}`;
  const showLogo = Boolean(logoPath && !failedLogos[logoKey]);
  const displayInsurer = formatTitleCaseInsurerName(card.company_name);

  const grossTotal =
    roundingMode === "whole"
      ? (card.whole_total_payable ?? card.exact_total_payable ?? card.total_payable)
      : roundingMode === "5cent" || roundingMode === "bnm5"
        ? (card.bnm_5cent_total_payable ?? card.exact_total_payable ?? card.total_payable)
        : (card.exact_total_payable ?? card.total_payable);

  const effectiveDiscount = card.effective_discount ?? tenure.quotation_discount ?? 0;

  const netTotal =
    roundingMode === "whole"
      ? (card.whole_net_total_payable ?? card.net_total_payable ?? grossTotal)
      : roundingMode === "5cent" || roundingMode === "bnm5"
        ? (card.bnm_5cent_net_total_payable ?? card.net_total_payable ?? grossTotal)
        : (card.net_total_payable ?? grossTotal);

  const formattedPayable = formatMoneyWithRounding(
    effectiveDiscount > 0 ? netTotal : grossTotal,
    roundingMode
  );
  const isLongPayableAmount = formattedPayable.length >= 10;

  const ncdValue =
    card.ncd_percentage ?? ncdData?.next ?? tenure.ncd_percentage ?? ncdData?.current ?? 0;

  const specRows = buildCardSpecRows(card, ncdValue, visibility, visibleDynamicAddons);
  const hasVisibleSpecs = specRows.length > 0;

  const showTopRibbon = isTopRank && visibility.rank_badge;
  const showInlineRankBadge = !isTopRank && visibility.rank_badge;
  const showCardHeaderBand =
    visibility.insurer_logo ||
    showInlineRankBadge ||
    visibility.quote_ref ||
    visibility.insurer_name;
  const rightHeaderCount =
    Number(showInlineRankBadge) +
    Number(visibility.quote_ref) +
    Number(visibility.insurer_name);
  const reserveCardHeaderHeight = visibility.insurer_logo || rightHeaderCount >= 2;
  const cardHeaderMinHeight = showTopRibbon
    ? isDense
      ? "52px"
      : "58px"
    : isDense
      ? "78px"
      : "84px";

  const payableValueSizeClass = isWideMulti
    ? isLongPayableAmount
      ? "text-[14.5px]"
      : "text-[16px]"
    : isDense
      ? isLongPayableAmount
        ? "text-[15.5px]"
        : "text-[17px]"
      : isCompact
        ? "text-[18px]"
        : "text-[21px]";

  return (
    <div
      className={
        isTopRank
          ? "min-w-0 flex flex-col justify-between overflow-hidden rounded-[12px]"
          : "min-w-0 bg-[#F6F7F9] flex flex-col justify-between overflow-hidden rounded-[4px]"
      }
      style={
        isTopRank
          ? {
              background: "linear-gradient(180deg, #FFFFFF 0%, #FFFDFD 100%)",
              border: "2px solid #D61B22",
              boxShadow:
                "0 14px 32px -8px rgba(214, 27, 34, 0.16), 0 4px 12px -2px rgba(17, 24, 39, 0.08)",
            }
          : undefined
      }
    >
      <div>
        {showTopRibbon && (
          <div
            className={`flex items-center justify-between gap-2 ${
              isWideMulti
                ? "px-3 py-1.5"
                : isDense
                  ? "px-3.5 py-2"
                  : isCompact
                    ? "px-4 py-2"
                    : "px-5 py-2.5"
            }`}
            style={{ background: "linear-gradient(90deg, #DC1422 0%, #B91C1C 100%)" }}
          >
            <div className="flex items-center gap-1.5 min-w-0">
              <svg
                width="11"
                height="11"
                viewBox="0 0 24 24"
                fill="#FFFFFF"
                aria-hidden="true"
                className="shrink-0"
              >
                <path d="M12 2l2.92 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l7.08-1.01L12 2z" />
              </svg>
              <span
                className={`font-extrabold uppercase text-white whitespace-nowrap leading-none ${
                  isWideMulti ? "text-[9.5px] tracking-[0.05em]" : "text-[10.5px] tracking-[0.07em]"
                }`}
              >
                RECOMMENDED CHOICE
              </span>
            </div>
            <span
              className={`rounded-full bg-[#111827] text-white font-extrabold uppercase whitespace-nowrap leading-none ${
                isWideMulti
                  ? "px-2 py-0.5 text-[9.5px] tracking-[0.03em]"
                  : "px-2.5 py-1 text-[10px] tracking-[0.04em]"
              }`}
            >
              RANK #1
            </span>
          </div>
        )}

        <div
          className={
            showTopRibbon
              ? isDense
                ? "px-4 pt-3.5 pb-5"
                : isCompact
                  ? "px-5 pt-4 pb-6"
                  : "px-7 pt-5 pb-7"
              : isDense
                ? "px-4 pt-4 pb-5"
                : isCompact
                  ? "px-5 pt-5 pb-6"
                  : "px-7 pt-6 pb-7"
          }
        >
          {showCardHeaderBand && (
            <div
              className="flex items-start justify-between gap-3 mb-4"
              style={reserveCardHeaderHeight ? { minHeight: cardHeaderMinHeight } : undefined}
            >
              {visibility.insurer_logo ? (
                <div className="shrink-0 flex items-center pt-0.5">
                  {showLogo ? (
                    <img
                      src={logoPath!}
                      alt={displayInsurer}
                      loading="eager"
                      onError={() => onLogoError(logoKey)}
                      style={{
                        height: isDense ? "36px" : isCompact ? "42px" : "48px",
                        maxWidth: isDense ? "84px" : isCompact ? "100px" : "126px",
                        objectFit: "contain",
                        objectPosition: "left center",
                        display: "block",
                      }}
                    />
                  ) : (
                    <div
                      className={
                        isTopRank
                          ? "rounded-xl bg-[#111827] border border-[#111827] flex items-center justify-center font-extrabold tracking-tight text-white shadow-sm"
                          : "rounded-xl bg-white border border-[#E5E7EB] flex items-center justify-center font-extrabold tracking-tight text-[#374151]"
                      }
                      style={{
                        width: isDense ? "40px" : isCompact ? "44px" : "48px",
                        height: isDense ? "40px" : isCompact ? "44px" : "48px",
                        fontSize: isDense ? "13px" : "16px",
                      }}
                    >
                      {getCompanyInitials(card.company_name)}
                    </div>
                  )}
                </div>
              ) : (
                <div />
              )}

              {(showInlineRankBadge || visibility.quote_ref || visibility.insurer_name) && (
                <div className="text-right flex flex-col items-end min-w-0">
                  {showInlineRankBadge && (
                    <span
                      className={`rounded-[7px] font-bold leading-none whitespace-nowrap bg-[#E4E6EA] text-[#1F2937] ${
                        isCompact ? "px-2.5 py-1 text-[12px]" : "px-3 py-1 text-[13.5px]"
                      }`}
                    >
                      {`Rank#${rankNum}`}
                    </span>
                  )}

                  {visibility.quote_ref && (
                    <span
                      className={`leading-tight truncate max-w-full ${
                        showInlineRankBadge ? "mt-1.5" : ""
                      } ${isCompact ? "text-[10px]" : "text-[11px]"}`}
                      style={{ color: "#6B7280" }}
                    >
                      {`Ref : ${resolveCardRef(card)}`}
                    </span>
                  )}

                  {visibility.insurer_name && (
                    <h4
                      className={`mt-1 font-bold leading-snug line-clamp-2 max-w-full ${
                        isDense
                          ? "text-[13.5px]"
                          : isCompact
                            ? "text-[14.5px]"
                            : "text-[16px]"
                      }`}
                      style={{ color: "#111827" }}
                      title={card.company_name}
                    >
                      {displayInsurer}
                    </h4>
                  )}
                </div>
              )}
            </div>
          )}

          {/* White Price Highlight Box */}
          <div
            className={`${isTopRank ? "rounded-[14px]" : "bg-white rounded-[16px]"} ${
              isCompact ? "px-3.5 py-2.5" : "px-4 py-3"
            } ${hasVisibleSpecs ? (isCompact ? "mb-5" : "mb-6") : "mb-0"}`}
            style={
              isTopRank
                ? {
                    background: "linear-gradient(180deg, #FFFBFB 0%, #FFF5F5 100%)",
                    border: "1px solid #F5C2C7",
                    boxShadow:
                      "inset 0 1px 0 rgba(255, 255, 255, 0.9), 0 2px 8px rgba(214, 27, 34, 0.06)",
                  }
                : {
                    border: "1px solid #C6CAD1",
                  }
            }
          >
            {visibility.sum_insured && (
              <div
                className={`flex items-start justify-between gap-2 pb-2 border-b ${
                  isTopRank ? "border-[#F3D2D5]" : "border-[#E5E7EB]"
                }`}
              >
                <span
                  className={`font-bold shrink-0 ${isCompact ? "text-[12px]" : "text-[13px]"}`}
                  style={{ color: "#111827" }}
                >
                  Sum Insured:
                </span>
                <div className="text-right min-w-0">
                  <div
                    className={`font-extrabold tabular-nums whitespace-nowrap ${
                      isDense
                        ? "text-[13.5px]"
                        : isCompact
                          ? "text-[14px]"
                          : "text-[14.5px]"
                    }`}
                    style={{ color: "#111827" }}
                  >
                    MYR{" "}
                    {(card.sum_insured ?? 0).toLocaleString("en-MY", {
                      minimumFractionDigits: 2,
                      maximumFractionDigits: 2,
                    })}
                  </div>
                  {visibility.valuation_badge && (
                    <div
                      className="text-[10.5px] font-semibold leading-tight mt-0.5 whitespace-nowrap"
                      style={{ color: "#6B7280" }}
                    >
                      ({card.valuation_type === "agreed_value" ? "Agreed Value" : "Market Value"})
                    </div>
                  )}
                </div>
              </div>
            )}

            {effectiveDiscount > 0 ? (
              <div className={`${visibility.sum_insured ? "pt-2" : "pt-0"} space-y-1`}>
                <div
                  className={`flex items-baseline justify-between gap-2 ${
                    isCompact ? "text-[11px]" : "text-[12px]"
                  }`}
                  style={{ color: "#6B7280" }}
                >
                  <span className="shrink-0">Total Payable:</span>
                  <span className="font-medium line-through tabular-nums whitespace-nowrap shrink-0 text-right">
                    MYR {formatMoneyWithRounding(grossTotal, roundingMode)}
                  </span>
                </div>

                <div
                  className={`flex items-baseline justify-between gap-2 ${
                    isCompact ? "text-[11px]" : "text-[12px]"
                  }`}
                  style={{ color: "#15803D" }}
                >
                  <span className="font-medium shrink-0">
                    {(card.motor_discount_pct ?? tenure.motor_discount_pct ?? 0) > 0
                      ? `Motor Disc (${Number(
                          card.motor_discount_pct ?? tenure.motor_discount_pct
                        )}%):`
                      : "Discount:"}
                  </span>
                  <span className="font-bold tabular-nums whitespace-nowrap shrink-0 text-right">
                    - MYR{" "}
                    {(effectiveDiscount ?? 0).toLocaleString("en-MY", {
                      minimumFractionDigits: 2,
                      maximumFractionDigits: 2,
                    })}
                  </span>
                </div>

                <div
                  className={`pt-1.5 border-t ${
                    isTopRank ? "border-[#F3D2D5]" : "border-[#E5E7EB]"
                  }`}
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <span
                      className={`font-bold shrink-0 ${
                        isWideMulti
                          ? "text-[13px]"
                          : isDense
                            ? "text-[13.5px]"
                            : isCompact
                              ? "text-[14.5px]"
                              : "text-[16px]"
                      }`}
                      style={{ color: "#111827" }}
                    >
                      Net Payable:
                    </span>
                    <span
                      className={`font-extrabold tabular-nums whitespace-nowrap shrink-0 text-right ${payableValueSizeClass}`}
                      style={{ color: isTopRank ? "#D61B22" : "#111827" }}
                    >
                      MYR {formattedPayable}
                    </span>
                  </div>
                  {visibility.payable_sublabel && (
                    <span
                      className="text-[10px] font-medium leading-tight block mt-0.5"
                      style={{ color: "#6B7280" }}
                    >
                      {payableSublabel}
                    </span>
                  )}
                </div>
              </div>
            ) : (
              <div className={visibility.sum_insured ? "pt-2" : "pt-0"}>
                <div className="flex items-baseline justify-between gap-2">
                  <span
                    className={`font-bold shrink-0 ${
                      isWideMulti
                        ? "text-[13px]"
                        : isDense
                          ? "text-[13.5px]"
                          : isCompact
                            ? "text-[15px]"
                            : "text-[17px]"
                    }`}
                    style={{ color: "#111827" }}
                  >
                    Total Payable:
                  </span>
                  <span
                    className={`font-extrabold tabular-nums whitespace-nowrap shrink-0 text-right ${payableValueSizeClass}`}
                    style={{ color: isTopRank ? "#D61B22" : "#111827" }}
                  >
                    MYR {formattedPayable}
                  </span>
                </div>
                {visibility.payable_sublabel && (
                  <span
                    className="text-[10px] font-medium leading-tight block mt-0.5"
                    style={{ color: "#6B7280" }}
                  >
                    {payableSublabel}
                  </span>
                )}
              </div>
            )}
          </div>

          {/* Specification Rows (1..7 + Dynamic Add-ons) */}
          {hasVisibleSpecs && (
            <div
              className={`px-1.5 ${
                isTopRank ? "divide-y divide-[#F1F2F5]" : "space-y-2.5"
              } ${isDense ? "text-[12px]" : isCompact ? "text-[12.5px]" : "text-[14px]"}`}
            >
              {specRows.map((row) => (
                <div
                  key={row.key}
                  className={`flex items-baseline justify-between gap-3 ${
                    isTopRank ? "py-2 first:pt-0 last:pb-0" : ""
                  }`}
                >
                  <span className="shrink-0" style={{ color: "#6B7280" }}>
                    {row.label}
                  </span>
                  <span
                    className={`min-w-0 break-words text-right ${row.weightClass} ${
                      row.tabular ? "tabular-nums" : ""
                    }`}
                    style={{ color: row.color }}
                  >
                    {row.value}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Bottom Accent Bar (Top Rank Only) */}
      <div
        style={{
          height: isTopRank ? "6px" : "7px",
          width: "100%",
          backgroundColor: isTopRank ? "#111827" : "transparent",
        }}
      />
    </div>
  );
}
