"use client";

import React from "react";
import { Car } from "@phosphor-icons/react";
import { getVehicleDisplayName, isUnplatedVehicle, shouldDisplayBrand } from "@/lib/vehicle-utils";
import { formatVehicleCapacity } from "@/lib/vehicle-capacity";
import type { VehicleGroup, TenureRow } from "../types";
import { HighlightText } from "../HighlightText";

interface VehicleCustomerCellProps {
  group: VehicleGroup;
  mainTenure: TenureRow;
  isCompact: boolean;
  search: string;
  onOpenChangeLog?: (tenure: TenureRow) => void;
}

const IDENTIFIER_BADGES: Record<string, { label: string; className: string }> = {
  chassis: { label: "CHASSIS USED", className: "bg-amber-100 text-amber-900 border border-amber-200" },
  engine: { label: "ENGINE USED", className: "bg-indigo-100 text-indigo-900 border border-indigo-200" },
  blank: { label: "NO PLATE", className: "bg-neutral-100 text-neutral-600 border border-neutral-200" },
};

function formatEngineCapacity(raw?: string | null): string {
  return formatVehicleCapacity(raw);
}

function VehicleSpecLine({ group, search, isCompact }: { group: VehicleGroup; search: string; isCompact: boolean }) {
  const hasSpecs = group.car_brand || group.car_model || group.engine_cc || group.manufacture_year;
  if (!hasSpecs) return null;
  const capLabel = formatEngineCapacity(group.engine_cc);
  return (
    <div
      className="text-[10px] text-neutral-500 font-medium mt-0.5 truncate"
      title={[group.car_brand, group.car_model].filter(Boolean).join(" ")}
    >
      {shouldDisplayBrand(group.car_brand, group.car_model) ? (
        <>
          <HighlightText text={group.car_brand!} query={search} />{" "}
        </>
      ) : (
        ""
      )}
      {group.car_model ? <HighlightText text={group.car_model} query={search} /> : ""}
      {capLabel ? ` · ${capLabel}` : ""}
      {group.manufacture_year ? ` · ${isCompact ? "" : "YOM "}${group.manufacture_year}` : ""}
    </div>
  );
}

export function VehicleCustomerCell({
  group,
  mainTenure,
  isCompact,
  search,
  onOpenChangeLog,
}: VehicleCustomerCellProps) {
  const isUnplated = isUnplatedVehicle(
    group.vehicle_no,
    mainTenure.is_plate_undetected || mainTenure.is_provisional,
    group.chassis_no,
    group.engine_no,
  );
  const displayName = getVehicleDisplayName(
    group.vehicle_no,
    group.chassis_no,
    group.engine_no,
    mainTenure.is_plate_undetected || mainTenure.is_provisional,
  );
  const identifierKind: keyof typeof IDENTIFIER_BADGES | null = isUnplated
    ? group.chassis_no && group.chassis_no.trim()
      ? "chassis"
      : group.engine_no && group.engine_no.trim()
        ? "engine"
        : "blank"
    : null;
  const badge = identifierKind ? IDENTIFIER_BADGES[identifierKind] : null;

  return (
    <div className={`min-w-0 ${isCompact ? "max-w-[186px]" : "max-w-[228px]"}`}>
      {/* Primary Top Line: Customer Name allowed to wrap up to 2 rows cleanly without "..." */}
      <div
        className={`font-bold text-[#1b1717] whitespace-normal break-words leading-snug line-clamp-2 ${
          isCompact ? "text-xs" : "text-[12.5px]"
        }`}
        title={group.customer_name || undefined}
      >
        {group.customer_name ? (
          <HighlightText text={group.customer_name} query={search} />
        ) : (
          <span className="text-neutral-400 italic font-normal">No customer name</span>
        )}
      </div>

      {/* Secondary Line: Vehicle Plate + Identifier Badge */}
      <div className="flex items-center gap-1.5 min-w-0 mt-0.5">
        <Car className="w-3 h-3 text-neutral-500 shrink-0" />
        <span
          className={`font-semibold text-neutral-700 font-mono truncate ${isCompact ? "text-[11px]" : "text-xs"}`}
          title={displayName}
        >
          <HighlightText text={displayName} query={search} />
        </span>
        {badge && (
          <span className={`px-1 rounded font-sans text-[9px] font-bold shrink-0 ${badge.className}`}>
            {badge.label}
          </span>
        )}
        {isCompact && group.customer_ic_no ? (
          <span className="text-[10px] text-neutral-400 font-mono font-normal truncate">
            · <HighlightText text={group.customer_ic_no} query={search} />
          </span>
        ) : null}
      </div>

      {!isCompact && group.chassis_no && (
        <div className="text-[10px] text-neutral-500 font-mono mt-0.5 truncate" title={group.chassis_no}>
          Chassis: <HighlightText text={group.chassis_no} query={search} />
        </div>
      )}

      {!isCompact && group.customer_ic_no && (
        <div className="text-[10px] text-neutral-400 font-mono mt-0.5 truncate">
          IC: <HighlightText text={group.customer_ic_no} query={search} />
        </div>
      )}

      <VehicleSpecLine group={group} search={search} isCompact={isCompact} />

      {(mainTenure.created_by_name || mainTenure.last_edited_by_name) && (
        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] text-neutral-500 font-medium leading-tight">
          {mainTenure.created_by_name && (
            <span className="truncate">
              Created by: <span className="text-neutral-800 font-semibold">{mainTenure.created_by_name}</span>
            </span>
          )}
          {mainTenure.last_edited_by_name && (
            <button
              type="button"
              onClick={() => onOpenChangeLog?.(mainTenure)}
              className="truncate text-left hover:text-[#1b1717] hover:underline cursor-pointer"
              title="Click to inspect serious field edits"
            >
              Last edited: <span className="text-neutral-800 font-semibold">{mainTenure.last_edited_by_name}</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}
