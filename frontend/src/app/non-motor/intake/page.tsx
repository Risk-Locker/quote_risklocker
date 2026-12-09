"use client";

import { useState } from "react";
import { CloudArrowUp, FilePdf, Keyboard, Plus } from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { NonMotorBlueprintBanner } from "@/components/non-motor/NonMotorBlueprintBanner";
import { RISK_DOMAIN_META, type RiskDomainKey } from "@/components/non-motor/non-motor-blueprint-data";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";

type DraftEntry = {
  id: string;
  account: string;
  year: string;
  domain: RiskDomainKey;
  insurer: string;
  totalPayable: string;
};

export default function NonMotorIntakePage() {
  const { toast } = useToast();
  const [account, setAccount] = useState("");
  const [year, setYear] = useState("2026");
  const [domain, setDomain] = useState<RiskDomainKey>("property");
  const [insurer, setInsurer] = useState("");
  const [totalPayable, setTotalPayable] = useState("");
  const [stagedRows, setStagedRows] = useState<DraftEntry[]>([
    { id: "1", account: "Meridian Management Corp", year: "2025", domain: "property", insurer: "Insurer Alpha", totalPayable: "RM 46,400.00" },
    { id: "2", account: "Veritas Tech Workforce Sdn Bhd", year: "2026", domain: "people", insurer: "Insurer Delta", totalPayable: "RM 162,100.00" },
  ]);

  function handleAddPreviewRow(e: React.FormEvent) {
    e.preventDefault();
    if (!account.trim()) return;
    setStagedRows((prev) => [
      {
        id: String(Date.now()),
        account: account.trim(),
        year,
        domain,
        insurer: insurer.trim() || "Manual Entry",
        totalPayable: totalPayable.trim() || "Pending",
      },
      ...prev,
    ]);
    setAccount("");
    setInsurer("");
    setTotalPayable("");
    toast("Added to UI blueprint intake list (in-memory preview).", "info");
  }

  return (
    <AppShell>
      <section className="grid gap-6">
        <div>
          <h1 className="text-[28px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            Non-Motor Document &amp; Value Intake
          </h1>
          <p className="text-[14px] text-[var(--rl-text-muted)]">
            Dual-path intake blueprint: upload 30+ page quotation/policy packs for AI reading OR key in historical 3-year figures quickly.
          </p>
        </div>

        <NonMotorBlueprintBanner />

        <div className="grid gap-5 lg:grid-cols-2">
          <Card className="p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <CloudArrowUp size={20} weight="bold" className="text-[var(--rl-red)]" />
                <h2 className="text-[16px] font-bold text-[var(--rl-text-strong)]">
                  30+ Page Schedule &amp; Quote PDF Intake
                </h2>
              </div>
              <Badge variant="default">Pending PDF Schema</Badge>
            </div>
            <div className="rounded-[var(--rl-radius)] border-2 border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)] p-8 text-center space-y-2">
              <FilePdf size={32} weight="bold" className="mx-auto text-[var(--rl-text-muted)]" />
              <div className="text-[14px] font-semibold text-[var(--rl-text-strong)]">
                Multi-Page Policy &amp; Quotation Dropzone (Blueprint)
              </div>
              <p className="text-[12.5px] text-[var(--rl-text-muted)] max-w-md mx-auto">
                Once real Non-Motor PDFs are provided, this dropzone will store uploads in the isolated{" "}
                <code className="font-mono">risklocker-nonmotor-pdfs</code> bucket and extract page-indexed schedules, limits, excesses, and warranties.
              </p>
            </div>
          </Card>

          <Card className="p-5 space-y-4">
            <div className="flex items-center gap-2">
              <Keyboard size={20} weight="bold" className="text-[var(--rl-text-strong)]" />
              <h2 className="text-[16px] font-bold text-[var(--rl-text-strong)]">
                Fast Manual 3-Year Value Entry (Preview)
              </h2>
            </div>
            <form onSubmit={handleAddPreviewRow} className="grid gap-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="grid gap-1">
                  <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Client Account</label>
                  <Input
                    value={account}
                    onChange={(e) => setAccount(e.target.value)}
                    placeholder="e.g. Meridian Management Corp"
                    required
                  />
                </div>
                <div className="grid gap-1">
                  <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Policy Year</label>
                  <Select value={year} onChange={(e) => setYear(e.target.value)}>
                    <option value="2023">2023 (Historical)</option>
                    <option value="2024">2024 (Historical)</option>
                    <option value="2025">2025 (Expiring)</option>
                    <option value="2026">2026 (Current)</option>
                  </Select>
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="grid gap-1">
                  <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Risk Domain</label>
                  <Select value={domain} onChange={(e) => setDomain(e.target.value as RiskDomainKey)}>
                    {(Object.keys(RISK_DOMAIN_META) as RiskDomainKey[]).map((k) => (
                      <option key={k} value={k}>
                        {RISK_DOMAIN_META[k].label}
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="grid gap-1">
                  <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Insurer</label>
                  <Input value={insurer} onChange={(e) => setInsurer(e.target.value)} placeholder="e.g. Insurer Alpha" />
                </div>
                <div className="grid gap-1">
                  <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Total Payable</label>
                  <Input value={totalPayable} onChange={(e) => setTotalPayable(e.target.value)} placeholder="RM 0.00" />
                </div>
              </div>
              <div>
                <Button type="submit" variant="primary" size="sm" icon={<Plus size={14} weight="bold" />}>
                  Add Preview Entry
                </Button>
              </div>
            </form>

            <div className="border-t border-[var(--rl-border)] pt-3 space-y-2">
              <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                In-Session Preview Queue
              </div>
              {stagedRows.map((r) => (
                <div
                  key={r.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2 text-[12.5px]"
                >
                  <div>
                    <span className="font-semibold text-[var(--rl-text-strong)]">{r.account}</span>
                    <span className="text-[var(--rl-text-muted)]"> · {RISK_DOMAIN_META[r.domain].label} · {r.insurer}</span>
                  </div>
                  <div className="flex items-center gap-2 font-mono">
                    <Badge variant="default">{r.year}</Badge>
                    <span className="font-semibold text-[var(--rl-text-strong)]">{r.totalPayable}</span>
                  </div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      </section>
    </AppShell>
  );
}
