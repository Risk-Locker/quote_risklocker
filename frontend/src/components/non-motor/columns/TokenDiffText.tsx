"use client";

import { Fragment } from "react";
import { normCompareText, normalizeWhitespace } from "./aligned-tracks";

export function TokenDiffText({
  text,
  baselineText,
  active,
}: {
  text: string | null | undefined;
  baselineText: string | null | undefined;
  active: boolean;
}) {
  const val = normalizeWhitespace(text);
  const normBase = normalizeWhitespace(baselineText);

  if (!val) return <span className="text-[var(--rl-text-muted)]">—</span>;
  if (!active || !normBase || normCompareText(val) === normCompareText(normBase)) {
    return <>{val}</>;
  }

  const baseWords = new Set(normBase.toLowerCase().split(/\s+/).filter(Boolean));
  const tokens = val.split(/(\s+)/);

  return (
    <>
      {tokens.map((tok, i) => {
        if (/^\s+$/.test(tok)) return <Fragment key={i}>{tok}</Fragment>;
        const isChanged = !baseWords.has(tok.toLowerCase());
        return isChanged ? (
          <mark key={i} className="rounded bg-amber-200/80 px-0.5 text-[var(--rl-text-strong)] font-semibold">
            {tok}
          </mark>
        ) : (
          <Fragment key={i}>{tok}</Fragment>
        );
      })}
    </>
  );
}
