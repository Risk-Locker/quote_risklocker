"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowSquareOut,
  Buildings,
  Car,
  Envelope,
  Phone,
  SpinnerGap,
  Tag,
  UserCheck,
  WhatsappLogo,
  X,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { normalizeWhatsAppHref, type SubagentItem } from "@/components/subagents/types";

interface SubagentDetail extends SubagentItem {
  companies: Array<{
    id: string;
    name: string;
    id_number: string | null;
    vehicles_count: number;
  }>;
  vehicles: Array<{
    id: string;
    vehicle_no: string;
    car_brand: string | null;
    car_model: string | null;
    customer_name: string | null;
    is_commercial: boolean;
  }>;
  tenures: Array<{
    id: string;
    vehicle_no: string;
    customer_name: string;
    expiry_month: string | null;
    coverage_end_date: string | null;
    stage: string;
    status: string;
  }>;
}

interface SubagentPortfolioDrawerProps {
  subagentId: string | null;
  onClose: () => void;
}

export function SubagentPortfolioDrawer({
  subagentId,
  onClose,
}: SubagentPortfolioDrawerProps) {
  const [detail, setDetail] = useState<SubagentDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!subagentId) {
      setDetail(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    void api<SubagentDetail>(`/subagents/${subagentId}`)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch((err) => {
        if (!cancelled) setError(apiErrorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [subagentId]);

  if (!subagentId) return null;

  const waHref = normalizeWhatsAppHref(detail?.whatsapp_number || detail?.phone);

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/30 backdrop-blur-[1px]"
      onClick={onClose}
    >
      <aside
        className="w-full max-w-xl h-full bg-white border-l border-[#e5e5ea] shadow-2xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-5 py-4 border-b border-[#e5e5ea] bg-[#fafafa] flex items-start justify-between gap-3 shrink-0">
          <div className="flex items-start gap-2.5 min-w-0">
            <div className="size-8 rounded-lg bg-[#1b1717] text-white flex items-center justify-center shrink-0">
              <UserCheck size={16} weight="bold" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-sm font-bold text-[#1b1717] truncate">
                  {detail ? `${detail.name} — Portfolio` : "Subagent Portfolio"}
                </h2>
                {detail?.agency_group && (
                  <span className="inline-flex items-center gap-1 rounded bg-neutral-100 border border-[#e5e5ea] px-1.5 py-0.5 text-[10px] font-semibold text-neutral-700">
                    <Tag size={10} />
                    {detail.agency_group}
                  </span>
                )}
              </div>
              {detail && (
                <div className="flex flex-wrap items-center gap-3 mt-1 text-[11px] text-[#6e6e73]">
                  {detail.whatsapp_number && waHref && (
                    <a
                      href={waHref}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-emerald-700 font-semibold hover:underline"
                    >
                      <WhatsappLogo size={13} weight="fill" />
                      {detail.whatsapp_number}
                    </a>
                  )}
                  {detail.phone && (
                    <span className="inline-flex items-center gap-1">
                      <Phone size={12} />
                      {detail.phone}
                    </span>
                  )}
                  {detail.email && (
                    <span className="inline-flex items-center gap-1">
                      <Envelope size={12} />
                      {detail.email}
                    </span>
                  )}
                </div>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-[#6e6e73] hover:text-[#1b1717] hover:bg-neutral-200/70 transition-colors cursor-pointer"
            aria-label="Close portfolio drawer"
          >
            <X size={17} weight="bold" />
          </button>
        </div>

        {/* Hairline summary strip */}
        {detail && (
          <div className="px-5 py-2.5 border-b border-[#e5e5ea] bg-white flex items-center gap-4 text-[11px] text-[#6e6e73] shrink-0">
            <span>
              <strong className="font-mono text-[#1b1717]">{detail.companies.length}</strong> Companies
            </span>
            <span>·</span>
            <span>
              <strong className="font-mono text-[#1b1717]">{detail.vehicles.length}</strong> Vehicles
            </span>
            <span>·</span>
            <span>
              <strong className="font-mono text-[#1b1717]">{detail.tenures.length}</strong> Policy Terms
            </span>
          </div>
        )}

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-12 text-[#6e6e73]">
              <SpinnerGap size={18} className="animate-spin text-[#1b1717]" />
              <span>Loading partner portfolio...</span>
            </div>
          ) : error ? (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-rose-800 font-semibold">
              {error}
            </div>
          ) : detail ? (
            <>
              {/* Companies */}
              <div>
                <h3 className="text-[10.5px] font-bold uppercase tracking-wider text-[#6e6e73] mb-2 flex items-center gap-1.5">
                  <Buildings size={13} weight="bold" />
                  <span>Corporate Accounts ({detail.companies.length})</span>
                </h3>
                {detail.companies.length === 0 ? (
                  <div className="text-[#6e6e73] italic">No corporate accounts assigned.</div>
                ) : (
                  <div className="rounded-xl border border-[#e5e5ea] divide-y divide-[#f2f2f7] bg-white">
                    {detail.companies.map((c) => (
                      <div key={c.id} className="px-3.5 py-2.5 flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-bold text-[#1b1717] truncate">{c.name}</div>
                          {c.id_number && (
                            <div className="font-mono text-[10px] text-[#6e6e73]">BRN: {c.id_number}</div>
                          )}
                        </div>
                        <Badge variant="default">{c.vehicles_count} vehicle(s)</Badge>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Vehicles */}
              <div>
                <h3 className="text-[10.5px] font-bold uppercase tracking-wider text-[#6e6e73] mb-2 flex items-center gap-1.5">
                  <Car size={13} weight="bold" />
                  <span>Assigned Vehicles · Corporate, Individual &amp; Own ({detail.vehicles.length})</span>
                </h3>
                {detail.vehicles.length === 0 ? (
                  <div className="text-[#6e6e73] italic">No vehicles assigned yet.</div>
                ) : (
                  <div className="rounded-xl border border-[#e5e5ea] divide-y divide-[#f2f2f7] bg-white">
                    {detail.vehicles.map((v) => (
                      <div key={v.id} className="px-3.5 py-2.5 flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-bold text-[#1b1717]">{v.vehicle_no}</span>
                            {v.is_commercial && <Badge variant="warning">Commercial</Badge>}
                          </div>
                          <div className="text-[11px] text-[#6e6e73] truncate">
                            {[v.customer_name, v.car_brand, v.car_model].filter(Boolean).join(" · ") || "—"}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Recent Policy Terms */}
              <div>
                <h3 className="text-[10.5px] font-bold uppercase tracking-wider text-[#6e6e73] mb-2">
                  Policy Terms ({detail.tenures.length})
                </h3>
                {detail.tenures.length === 0 ? (
                  <div className="text-[#6e6e73] italic">No policy terms assigned yet.</div>
                ) : (
                  <div className="rounded-xl border border-[#e5e5ea] divide-y divide-[#f2f2f7] bg-white">
                    {detail.tenures.slice(0, 30).map((t) => (
                      <div key={t.id} className="px-3.5 py-2.5 flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-bold text-[#1b1717] truncate">
                            {t.customer_name}{" "}
                            <span className="font-mono font-semibold text-neutral-600">({t.vehicle_no})</span>
                          </div>
                          <div className="text-[10.5px] text-[#6e6e73]">
                            Expiry: {t.expiry_month || t.coverage_end_date || "—"} · Stage: {t.stage}
                          </div>
                        </div>
                        <Link
                          href={`/comparison?tenure_id=${t.id}` as Route}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-[11px] font-bold text-[#1b1717] hover:underline shrink-0"
                        >
                          <span>Comparison</span>
                          <ArrowSquareOut size={12} weight="bold" />
                        </Link>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : null}
        </div>
      </aside>
    </div>
  );
}
