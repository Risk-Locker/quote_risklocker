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
          <span key={i} className="underline decoration-[var(--rl-red)]/65 underline-offset-2 text-[var(--rl-text-strong)] font-semibold">
            {tok}
          </span>
        ) : (
          <Fragment key={i}>{tok}</Fragment>
        );
      })}
    </>
  );
}
