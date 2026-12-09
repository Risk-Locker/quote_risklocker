"use client";

import Link from "next/link";
import { ArrowRight, Globe, Truck } from "@phosphor-icons/react";

export function RestrictedGateView() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-between bg-[var(--rl-bg)] px-5 py-12">
      <div aria-hidden="true" />

      <div className="w-full max-w-[640px]">
        <div className="mb-8 text-center">
          <img
            src="/assets/brand/logo-black.png"
            alt="RiskLocker"
            className="mx-auto h-9 w-auto"
          />
          <h1 className="mt-5 text-[24px] font-bold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            RiskLocker
          </h1>
          <p className="mx-auto mt-1.5 max-w-[440px] text-[13.5px] leading-relaxed text-[var(--rl-text-muted)]">
            This address is reserved for internal staff. For customer services, choose a site below.
          </p>
        </div>

        <div className="grid gap-3.5 sm:grid-cols-2">
          <a
            href="https://risklocker.com"
            rel="noopener noreferrer"
            className="group block rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 transition-colors hover:border-[var(--rl-text-strong)] focus:outline-none"
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 text-[var(--rl-text-strong)]">
                <Globe size={18} weight="regular" className="text-[var(--rl-text-muted)]" />
                <span className="text-[12px] font-medium text-[var(--rl-text-muted)]">risklocker.com</span>
              </div>
              <ArrowRight
                size={16}
                weight="bold"
                className="text-[var(--rl-text-muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--rl-text-strong)]"
              />
            </div>
            <h2 className="mt-3 text-[15px] font-semibold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              RiskLocker Website
            </h2>
            <p className="mt-1 text-[13px] leading-relaxed text-[var(--rl-text-muted)]">
              Insurance solutions, company details, and advisor contact.
            </p>
          </a>

          <a
            href="https://track.risklocker.com"
            rel="noopener noreferrer"
            className="group block rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 transition-colors hover:border-[var(--rl-text-strong)] focus:outline-none"
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 text-[var(--rl-text-strong)]">
                <Truck size={18} weight="regular" className="text-[var(--rl-text-muted)]" />
                <span className="text-[12px] font-medium text-[var(--rl-text-muted)]">track.risklocker.com</span>
              </div>
              <ArrowRight
                size={16}
                weight="bold"
                className="text-[var(--rl-text-muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--rl-text-strong)]"
              />
            </div>
            <h2 className="mt-3 text-[15px] font-semibold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Track Roadtax &amp; Delivery
            </h2>
            <p className="mt-1 text-[13px] leading-relaxed text-[var(--rl-text-muted)]">
              Check renewal status and courier delivery updates.
            </p>
          </a>
        </div>

        <div className="mt-4 flex flex-col items-start justify-between gap-4 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 sm:flex-row sm:items-center">
          <div>
            <p className="text-[14px] font-semibold text-[var(--rl-text-strong)]">Staff Portal</p>
            <p className="mt-0.5 text-[12.5px] text-[var(--rl-text-muted)]">
              Authorized RiskLocker personnel only.
            </p>
          </div>
          <Link
            href="/login"
            className="inline-flex h-10 shrink-0 items-center gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-primary)] px-5 text-[13.5px] font-semibold text-white transition-colors hover:bg-[var(--rl-primary-hover)]"
          >
            <span>Staff Sign In</span>
            <ArrowRight size={15} weight="bold" />
          </Link>
        </div>
      </div>

      <footer className="mt-10 text-center text-[11px] leading-relaxed text-[var(--rl-text-muted)]">
        <p>&copy; 2026 RiskLocker Sdn Bhd · 202301041962 (1535879-U)</p>
      </footer>
    </main>
  );
}
