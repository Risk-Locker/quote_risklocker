"use client";

import React from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowSquareOut,
  Buildings,
  Car,
  Truck,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { SubagentBadgeButton } from "@/components/subagents/SubagentBadgeButton";
import type { SubagentAssignTarget } from "@/components/subagents/SubagentAssignDialog";
import type { CompanyFleetItem } from "@/components/subagents/types";

interface CompanyFleetDrawerProps {
  company: CompanyFleetItem | null;
  onClose: () => void;
  onAssignChannel: (target: SubagentAssignTarget) => void;
}

export function CompanyFleetDrawer({
  company,
  onClose,
  onAssignChannel,
}: CompanyFleetDrawerProps) {
  if (!company) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/30 backdrop-blur-[1px]"
      onClick={onClose}
    >
      <aside
        className="w-full max-w-2xl h-full bg-white border-l border-[#e5e5ea] shadow-2xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-5 py-4 border-b border-[#e5e5ea] bg-[#fafafa] flex items-start justify-between gap-3 shrink-0">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <div className="size-8 rounded-lg bg-[#1b1717] text-white flex items-center justify-center shrink-0">
                <Buildings size={16} weight="bold" />
              </div>
              <div className="min-w-0">
                <h2 className="text-sm font-bold text-[#1b1717] truncate">
                  {company.name}
                </h2>
                <div className="text-[11px] text-[#6e6e73] flex flex-wrap items-center gap-2.5 mt-0.5">
                  {company.id_number && <span className="font-mono">BRN: {company.id_number}</span>}
                  {company.phone && <span>Tel: {company.phone}</span>}
                  {company.email && <span>{company.email}</span>}
                </div>
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-[#6e6e73] hover:text-[#1b1717] hover:bg-neutral-200/70 transition-colors cursor-pointer"
            aria-label="Close fleet drawer"
          >
            <X size={17} weight="bold" />
          </button>
        </div>

        {/* Company Default Channel Strip */}
        <div className="px-5 py-3 border-b border-[#e5e5ea] bg-white flex flex-wrap items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2 text-xs">
            <span className="text-[10.5px] font-bold uppercase tracking-wider text-[#6e6e73]">
              Default Channel:
            </span>
            <SubagentBadgeButton
              mode={company.subagent_mode}
              subagentName={company.subagent_name}
              whatsappNumber={company.subagent_whatsapp}
              isBusinessAccount={true}
              scope="company"
              onClick={() =>
                onAssignChannel({
                  companyId: company.id,
                  companyName: company.name,
                  companyVehiclesCount: company.vehicles_count,
                  isBusinessAccount: true,
                  currentMode: company.subagent_mode,
                  currentSubagentId: company.subagent_id,
                  currentScope: "company",
                })
              }
            />
          </div>

          <div className="flex items-center gap-2 text-[11px] text-[#6e6e73]">
            <span className="inline-flex items-center gap-1 font-semibold text-[#1b1717]">
              <Car size={13} weight="bold" />
              {company.vehicles_count} vehicle{company.vehicles_count === 1 ? "" : "s"}
            </span>
            {company.commercial_vehicles_count > 0 && (
              <Badge variant="warning">
                <Truck size={11} className="mr-1" />
                {company.commercial_vehicles_count} commercial
              </Badge>
            )}
          </div>
        </div>

        {/* Fleet Vehicle Table */}
        <div className="flex-1 overflow-y-auto p-5">
          {company.vehicles.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[#e5e5ea] bg-[#fafafa] p-8 text-center text-xs text-[#6e6e73]">
              No vehicles currently linked to this corporate account.
            </div>
          ) : (
            <div className="rounded-xl border border-[#e5e5ea] overflow-hidden bg-white">
              <table className="w-full text-left text-xs border-collapse">
                <thead className="bg-[#f9f9fb] border-b border-[#e5e5ea] text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
                  <tr>
                    <th className="px-3.5 py-2.5">Vehicle</th>
                    <th className="px-3.5 py-2.5">Specs</th>
                    <th className="px-3.5 py-2.5">Latest Term</th>
                    <th className="px-3.5 py-2.5">Channel Override</th>
                    <th className="px-3.5 py-2.5 text-right">Matrix</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#f2f2f7]">
                  {company.vehicles.map((v) => (
                    <tr key={v.id} className="hover:bg-[#fafafa] transition-colors">
                      <td className="px-3.5 py-2.5 align-top">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-mono font-bold text-[#1b1717]">
                            {v.vehicle_no}
                          </span>
                          {v.is_commercial && <Badge variant="warning">Commercial</Badge>}
                        </div>
                        {(v.car_brand || v.car_model) && (
                          <div className="text-[11px] text-[#6e6e73] mt-0.5">
                            {[v.car_brand, v.car_model].filter(Boolean).join(" ")}
                          </div>
                        )}
                      </td>
                      <td className="px-3.5 py-2.5 align-top text-[11px] text-neutral-600">
                        {[v.vehicle_type, v.engine_cc ? `${v.engine_cc}cc` : null, v.manufacture_year]
                          .filter(Boolean)
                          .join(" · ") || "—"}
                      </td>
                      <td className="px-3.5 py-2.5 align-top text-[11px] text-neutral-700">
                        <div className="font-mono">{v.latest_expiry_month || "—"}</div>
                        {v.latest_stage && (
                          <div className="text-[10px] text-[#6e6e73]">{v.latest_stage}</div>
                        )}
                      </td>
                      <td className="px-3.5 py-2.5 align-top">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          {v.latest_tenure_id ? (
                            <SubagentBadgeButton
                              compact
                              mode={v.subagent_mode}
                              subagentName={v.subagent_name}
                              whatsappNumber={v.subagent_whatsapp}
                              isBusinessAccount={true}
                              scope={v.has_term_override ? "tenure" : "company"}
                              onClick={() =>
                                onAssignChannel({
                                  tenureId: v.latest_tenure_id,
                                  vehicleNo: v.vehicle_no,
                                  customerName: company.name,
                                  companyName: company.name,
                                  companyVehiclesCount: company.vehicles_count,
                                  isBusinessAccount: true,
                                  currentMode: v.subagent_mode,
                                  currentSubagentId: v.subagent_id,
                                  currentScope: v.has_term_override ? "tenure" : "company",
                                })
                              }
                            />
                          ) : (
                            <span className="text-[11px] text-neutral-500">
                              {v.subagent_name || "Inherits company"}
                            </span>
                          )}
                          {v.has_term_override && (
                            <span className="inline-flex items-center gap-0.5 rounded bg-amber-100 px-1.5 py-0.5 text-[9.5px] font-bold text-amber-900">
                              <WarningCircle size={10} />
                              Override
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-3.5 py-2.5 align-top text-right whitespace-nowrap">
                        {v.latest_tenure_id ? (
                          <Link
                            href={`/comparison?tenure_id=${v.latest_tenure_id}` as Route}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 font-bold text-[11px] text-[#1b1717] hover:underline"
                          >
                            <span>Open</span>
                            <ArrowSquareOut size={12} weight="bold" />
                          </Link>
                        ) : (
                          <span className="text-neutral-400">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
