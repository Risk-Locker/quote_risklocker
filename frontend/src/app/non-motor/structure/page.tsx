"use client";

import { SlidersHorizontal } from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { NonMotorBlueprintBanner } from "@/components/non-motor/NonMotorBlueprintBanner";
import { RISK_DOMAIN_META, type RiskDomainKey } from "@/components/non-motor/non-motor-blueprint-data";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";

export default function NonMotorStructurePage() {
  return (
    <AppShell>
      <section className="grid gap-6">
        <div>
          <h1 className="text-[28px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            Non-Motor Policy Structure &amp; Domain Templates
          </h1>
          <p className="text-[14px] text-[var(--rl-text-muted)]">
            Admin blueprint showing how Non-Motor accommodates diverse insurance categories (buildings, people, projects, operations, and specialty lines) inside one isolated system.
          </p>
        </div>

        <NonMotorBlueprintBanner />

        <div className="grid gap-4 md:grid-cols-2">
          {(Object.keys(RISK_DOMAIN_META) as RiskDomainKey[]).map((key) => {
            const meta = RISK_DOMAIN_META[key];
            return (
              <Card key={key} className="p-5 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <SlidersHorizontal size={18} weight="bold" className="text-[var(--rl-red)]" />
                    <h2 className="text-[16px] font-bold text-[var(--rl-text-strong)]">{meta.label}</h2>
                  </div>
                  <Badge variant="default">Blueprint Template</Badge>
                </div>
                <p className="text-[13px] text-[var(--rl-text-muted)]">{meta.description}</p>
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3 text-[12px] text-[var(--rl-text-strong)]">
                  <span className="font-bold">Comparison Dimensions:</span> {meta.examples}
                </div>
              </Card>
            );
          })}
        </div>
      </section>
    </AppShell>
  );
}
