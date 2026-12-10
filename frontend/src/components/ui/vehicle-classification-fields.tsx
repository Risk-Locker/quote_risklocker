"use client";

import React from "react";
import {
  OWNERSHIP_OPTIONS,
  VEHICLE_CATEGORIES,
  combineVehicleCategoryOwnership,
  splitVehicleType,
  type OwnershipTypeValue,
  type VehicleCategoryValue,
} from "@/lib/vehicle-classification";

export interface VehicleClassificationFieldsProps {
  vehicleType?: string | null;
  ownershipType?: string | null;
  onChange: (nextVehicleType: string, nextOwnershipType: OwnershipTypeValue, prevCategory: VehicleCategoryValue, nextCategory: VehicleCategoryValue) => void;
  inputClassName?: string;
  compact?: boolean;
}

/**
 * Shared 2-step classification control:
 * Step 1: Select physical vehicle category (Passenger Car, SUV/MPV, EV, Motorcycle, Lorry/Commercial)
 * Step 2: Select ownership (Private vs Company)
 *
 * Selecting Lorry / EVCommercial auto-defaults Ownership to Company without locking it;
 * switching from Lorry to a non-Lorry category auto-defaults to that category's default (Private).
 * Users can override Private/Company at any time.
 */
export function VehicleClassificationFields({
  vehicleType,
  ownershipType,
  onChange,
  inputClassName = "w-full rounded-lg px-3 py-2 text-xs border border-[#e5e5ea] bg-white text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]",
  compact = false,
}: VehicleClassificationFieldsProps) {
  const { category, ownership } = splitVehicleType(vehicleType, ownershipType);

  const handleCategoryChange = (nextCat: VehicleCategoryValue) => {
    const meta = VEHICLE_CATEGORIES.find((c) => c.value === nextCat);
    const defaultOwn: OwnershipTypeValue = meta?.defaultOwnership ?? "Private";
    const combined = combineVehicleCategoryOwnership(nextCat, defaultOwn);
    onChange(combined, defaultOwn, category, nextCat);
  };

  const handleOwnershipChange = (nextOwn: OwnershipTypeValue) => {
    const combined = combineVehicleCategoryOwnership(category, nextOwn);
    onChange(combined, nextOwn, category, category);
  };

  return (
    <div className={compact ? "space-y-2" : "grid grid-cols-1 sm:grid-cols-2 gap-3"}>
      <div>
        <label className="text-[11px] font-semibold text-[#454545] block mb-1">
          1. Vehicle Category
        </label>
        <select
          value={category}
          onChange={(e) => handleCategoryChange(e.target.value as VehicleCategoryValue)}
          className={inputClassName}
        >
          {VEHICLE_CATEGORIES.map((cat) => (
            <option key={cat.value} value={cat.value}>
              {cat.label}
            </option>
          ))}
        </select>
      </div>

      <div>
        <label className="text-[11px] font-semibold text-[#454545] block mb-1">
          2. Ownership
        </label>
        <div className="grid grid-cols-2 gap-1.5 rounded-lg border border-[#e5e5ea] bg-white p-1">
          {OWNERSHIP_OPTIONS.map((opt) => {
            const active = ownership === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => handleOwnershipChange(opt.value)}
                className={`px-2 py-1.5 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
                  active
                    ? "bg-[#1b1717] text-white"
                    : "text-[#6e6e73] hover:text-[#1b1717] hover:bg-[#f5f5f7]"
                }`}
              >
                {opt.value === "Private" ? "Private" : "Company"}
              </button>
            );
          })}
        </div>
        {(category === "Lorry" || category === "EVCommercial") && (
          <p className="text-[10px] text-[#6e6e73] mt-1">
            Commercial vehicles default to Company; switch to Private if personally registered.
          </p>
        )}
      </div>
    </div>
  );
}
