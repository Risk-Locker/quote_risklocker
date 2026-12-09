"use client";

import Link from "next/link";
import { ArrowRight, Buildings, Globe, ShieldWarning, Truck } from "@phosphor-icons/react";
import { Card } from "@/components/ui/card";

export function RestrictedGateView() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-between bg-[var(--rl-bg)] px-5 py-10">
      <div aria-hidden="true" />

      <div className="w-full max-w-[780px] grid gap-6">
        <div className="text-center">
          <img
            src="/assets/brand/logo-black.png"
            alt="RiskLocker"
            className="mx-auto h-10 w-auto"
          />
          <div className="mt-4 inline-flex items-center gap-2 rounded-full border border-red-200 bg-[var(--rl-red-light)] px-3 py-1 text-[12px] font-bold uppercase tracking-wider text-[var(--rl-red)]">
            <ShieldWarning size={14} weight="fill" />
            <span>Authorized Staff Portal Only</span>
          </div>
          <h1 className="mt-3 text-[28px] font-bold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            RiskLocker Internal Quotation System
          </h1>
          <p className="mx-auto mt-2 max-w-[560px] text-[14px] leading-relaxed text-[var(--rl-text-muted)]">
            This portal (<strong>quote.risklocker.com</strong>) is reserved exclusively for internal RiskLocker staff.
            Unauthorized login attempts are logged, geo-traced, and permanently blocked. Looking for our public client services? Choose one of our official websites below.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <a
            href="https://risklocker.com"
            rel="noopener noreferrer"
            className="group block focus:outline-none"
          >
            <Card className="h-full p-5 transition-all hover:border-[var(--rl-text-strong)] hover:shadow-md">
              <div className="flex items-start justify-between gap-3">
                <div className="grid h-10 w-10 place-items-center rounded-[var(--rl-radius-sm)] bg-[var(--rl-surface-muted)] text-[var(--rl-text-strong)]">
                  <Globe size={20} weight="duotone" />
                </div>
                <ArrowRight
                  size={18}
                  weight="bold"
                  className="text-[var(--rl-text-muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--rl-text-strong)]"
                />
              </div>
              <h2 className="mt-4 text-[16px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
                RiskLocker Official Website
              </h2>
              <p className="mt-1 text-[13px] leading-relaxed text-[var(--rl-text-muted)]">
                Learn more about RiskLocker, explore motor &amp; commercial insurance solutions, and contact our advisors at{" "}
                <span className="font-semibold text-[var(--rl-text-strong)]">risklocker.com</span>.
              </p>
            </Card>
          </a>

          <a
            href="https://track.risklocker.com"
            rel="noopener noreferrer"
            className="group block focus:outline-none"
          >
            <Card className="h-full p-5 transition-all hover:border-[var(--rl-text-strong)] hover:shadow-md">
              <div className="flex items-start justify-between gap-3">
                <div className="grid h-10 w-10 place-items-center rounded-[var(--rl-radius-sm)] bg-[var(--rl-surface-muted)] text-[var(--rl-text-strong)]">
                  <Truck size={20} weight="duotone" />
                </div>
                <ArrowRight
                  size={18}
                  weight="bold"
                  className="text-[var(--rl-text-muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--rl-text-strong)]"
                />
              </div>
              <h2 className="mt-4 text-[16px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
                Track Roadtax &amp; Delivery
              </h2>
              <p className="mt-1 text-[13px] leading-relaxed text-[var(--rl-text-muted)]">
                Check live renewal status, courier delivery dates, and policy progress anytime at{" "}
                <span className="font-semibold text-[var(--rl-text-strong)]">track.risklocker.com</span>.
              </p>
            </Card>
          </a>
        </div>

        <Card className="flex flex-col items-center justify-between gap-4 border-dashed p-5 sm:flex-row">
          <div className="flex items-center gap-3">
            <div className="grid h-10 w-10 shrink-0 place-items-center rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] text-[var(--rl-red)]">
              <Buildings size={20} weight="duotone" />
            </div>
            <div>
              <p className="text-[14px] font-bold text-[var(--rl-text-strong)]">Are you RiskLocker Staff?</p>
              <p className="text-[12.5px] text-[var(--rl-text-muted)]">
                Requires live location verification, pre-assigned Google Workspace email, and Outlook OTP.
              </p>
            </div>
          </div>
          <Link
            href="/login"
            className="inline-flex h-10 shrink-0 items-center gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red)] px-5 text-[13.5px] font-semibold text-white transition-colors hover:opacity-95"
          >
            <span>Proceed to Staff Login</span>
            <ArrowRight size={15} weight="bold" />
          </Link>
        </Card>
      </div>

      <footer className="mt-10 text-center text-[11px] leading-relaxed text-[var(--rl-text-muted)]">
        <p>RiskLocker Sdn Bhd · 202301041962 (1535879-U) · Internal Staff Access Monitored</p>
      </footer>
    </main>
  );
}
