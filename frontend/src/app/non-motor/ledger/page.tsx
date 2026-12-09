"use client";

import Link from "next/link";
import type { Route } from "next";
import { useEffect, useMemo, useState } from "react";
import { ArrowRight, FileText, MagnifyingGlass, WarningCircle } from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { NonMotorBlueprintBanner } from "@/components/non-motor/NonMotorBlueprintBanner";
import {
  BLUEPRINT_CASES,
  RISK_DOMAIN_META,
  type RiskDomainKey,
} from "@/components/non-motor/non-motor-blueprint-data";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export default function NonMotorLedgerPage() {
  const [search, setSearch] = useState("");
  const [domainFilter, setDomainFilter] = useState<"all" | RiskDomainKey>("all");

  useEffect(() => {
    if (typeof window === "undefined") return;
    const d = new URLSearchParams(window.location.search).get("domain");
    if (d === "property" || d === "people" || d === "projects" || d === "operations") {
      setDomainFilter(d);
    }
  }, []);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return BLUEPRINT_CASES.filter((item) => {
      if (domainFilter !== "all" && item.domain !== domainFilter) return false;
      if (!q) return true;
      return (
        item.accountName.toLowerCase().includes(q) ||
        item.accountCode.toLowerCase().includes(q) ||
        item.policyLineLabel.toLowerCase().includes(q) ||
        item.subjectSummary.toLowerCase().includes(q)
      );
    });
  }, [search, domainFilter]);

  return (
    <AppShell>
      <section className="grid gap-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[28px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Client Policy Ledgers (3-Year History + Current)
            </h1>
            <p className="text-[14px] text-[var(--rl-text-muted)]">
              Every client account stores its last 3 years through current cycle together so policies can be compared side-by-side in one click.
            </p>
          </div>
          <Link href={"/non-motor/compare" as Route}>
            <Button variant="primary" icon={<ArrowRight size={16} weight="bold" />}>
              Comparison Workbench
            </Button>
          </Link>
        </div>

        <NonMotorBlueprintBanner />

        {/* Search + Flexible Domain Filter */}
        <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="relative w-full sm:w-80">
            <MagnifyingGlass
              size={16}
              weight="bold"
              className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
            />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search client, code, or policy line…"
              className="pl-9"
            />
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setDomainFilter("all")}
              className={`rounded-[var(--rl-radius-sm)] px-3 py-1.5 text-[12px] font-semibold transition-colors cursor-pointer ${
                domainFilter === "all"
                  ? "bg-[var(--rl-black)] text-white"
                  : "border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)] hover:bg-[var(--rl-bg)]"
              }`}
            >
              All Domains
            </button>
            {(Object.keys(RISK_DOMAIN_META) as RiskDomainKey[]).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => setDomainFilter(key)}
                className={`rounded-[var(--rl-radius-sm)] px-3 py-1.5 text-[12px] font-semibold transition-colors cursor-pointer ${
                  domainFilter === key
                    ? "bg-[var(--rl-red)] text-white"
                    : "border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)] hover:bg-[var(--rl-bg)]"
                }`}
              >
                {RISK_DOMAIN_META[key].label}
              </button>
            ))}
          </div>
        </Card>

        {/* Client Account Multi-Year Ledger Cards */}
        <div className="grid gap-4">
          {filtered.map((account) => (
            <Card key={account.id} className="p-5 space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[12px] font-bold rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-0.5 text-[var(--rl-text-strong)]">
                      {account.accountCode}
                    </span>
                    <h2 className="text-[18px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
                      {account.accountName}
                    </h2>
                    <Badge variant="default">{account.domainLabel}</Badge>
                  </div>
                  <p className="text-[13px] text-[var(--rl-text-muted)]">
                    {account.policyLineLabel} · {account.subjectSummary} · Renewal Target:{" "}
                    <span className="font-mono font-semibold text-[var(--rl-text-strong)]">{account.renewalDate}</span>
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  {account.flaggedCount > 0 && (
                    <span className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-2.5 py-1 text-[12px] font-semibold text-[var(--rl-red)]">
                      <WarningCircle size={14} weight="fill" />
                      {account.flaggedCount} Crucial Differences
                    </span>
                  )}
                  <Link href={`/non-motor/compare?case=${account.id}` as Route}>
                    <Button variant="primary" size="sm" icon={<ArrowRight size={14} weight="bold" />}>
                      Compare Side-by-Side
                    </Button>
                  </Link>
                </div>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {account.years.map((yr) => (
                  <div
                    key={yr.year}
                    className={`rounded-[var(--rl-radius-sm)] border p-3 space-y-1.5 ${
                      yr.status === "Comparing"
                        ? "border-[var(--rl-red)] bg-[var(--rl-red-light)]"
                        : yr.status === "Expiring"
                          ? "border-[var(--rl-black)] bg-[var(--rl-bg)]"
                          : "border-[var(--rl-border)] bg-[var(--rl-bg)]"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-[14px] font-bold text-[var(--rl-text-strong)]">
                        {yr.year}
                      </span>
                      <Badge
                        variant={
                          yr.status === "Comparing"
                            ? "danger"
                            : yr.status === "Expiring"
                              ? "warning"
                              : "default"
                        }
                      >
                        {yr.status}
                      </Badge>
                    </div>
                    <div className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">{yr.insurer}</div>
                    <div className="font-mono text-[12px] text-[var(--rl-text-strong)]">{yr.totalPayable}</div>
                    <div className="flex items-center justify-between text-[11px] text-[var(--rl-text-muted)] pt-1 border-t border-[var(--rl-border)]">
                      <span className="truncate pr-2">{yr.keyChange}</span>
                      <span className="inline-flex items-center gap-1 font-mono shrink-0">
                        <FileText size={11} weight="bold" />
                        {yr.pagesCount}p
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          ))}
        </div>
      </section>
    </AppShell>
  );
}
