"use client";

import React from "react";
import { Check, Checks } from "@phosphor-icons/react";

function renderFormattedLine(line: string, keyPrefix: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  // Safe inline tokenizer for WhatsApp *bold*, _italic_, ~strike~, `mono`
  const pattern = /(\*[^*\n]+\*|_[^_\n]+_|~[^~\n]+~|`[^`\n]+`)/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;
  let partIdx = 0;

  while ((match = pattern.exec(line)) !== null) {
    if (match.index > lastIdx) {
      nodes.push(line.slice(lastIdx, match.index));
    }
    const token = match[0];
    const inner = token.slice(1, -1);
    const k = `${keyPrefix}-${partIdx++}`;
    if (token.startsWith("*")) {
      nodes.push(
        <strong key={k} className="font-bold text-[#111b21]">
          {inner}
        </strong>
      );
    } else if (token.startsWith("_")) {
      nodes.push(
        <em key={k} className="italic text-[#3b4a54]">
          {inner}
        </em>
      );
    } else if (token.startsWith("~")) {
      nodes.push(
        <del key={k} className="line-through text-[#667781]">
          {inner}
        </del>
      );
    } else if (token.startsWith("`")) {
      nodes.push(
        <code key={k} className="rounded bg-black/5 px-1 py-0.5 font-mono text-[12px]">
          {inner}
        </code>
      );
    }
    lastIdx = match.index + token.length;
  }

  if (lastIdx < line.length) {
    nodes.push(line.slice(lastIdx));
  }
  return nodes.length > 0 ? nodes : [line];
}

export function WhatsAppBubblePreview({
  text,
  recipientLabel,
}: {
  text: string;
  recipientLabel?: string;
}) {
  const lines = (text || "").split("\n");
  const charCount = (text || "").length;
  const lineCount = lines.length;
  const nearFold = charCount > 768 || lineCount > 18;

  return (
    <div className="flex flex-col h-full rounded-xl border border-[#d1d7db] bg-[#efeae2] overflow-hidden">
      {/* Subtle WhatsApp chat header strip */}
      <div className="flex items-center justify-between px-3.5 py-2 bg-[#f0f2f5] border-b border-[#e2e5e9]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-emerald-600 text-[11px] font-bold text-white">
            RL
          </span>
          <span className="truncate text-[12px] font-semibold text-[#111b21]">
            {recipientLabel || "Client WhatsApp Preview"}
          </span>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-[#54656f] shrink-0">
          <span>{lineCount} lines</span>
          <span>·</span>
          <span className={nearFold ? "font-semibold text-amber-700" : ""}>
            {charCount} chars
          </span>
        </div>
      </div>

      {/* Chat wallpaper message bubble */}
      <div className="flex-1 overflow-y-auto p-3.5">
        <div className="ml-auto max-w-[94%] rounded-lg rounded-tr-none bg-[#d9fdd3] px-3.5 py-2.5 shadow-2xs border border-[#c5ecc0] text-[13px] leading-[1.45] text-[#111b21] break-words [overflow-wrap:anywhere]">
          {lines.map((ln, idx) => (
            <div key={idx} className={ln.trim() === "" ? "h-2.5" : ""}>
              {ln.trim() !== "" ? renderFormattedLine(ln, `ln-${idx}`) : null}
            </div>
          ))}
          <div className="mt-1.5 flex items-center justify-end gap-1 text-[10px] text-[#667781]">
            <span>Now</span>
            <Checks size={13} weight="bold" className="text-[#53bdeb]" />
          </div>
        </div>

        {nearFold && (
          <div className="mt-2.5 flex items-center gap-1.5 rounded-lg bg-amber-50/95 border border-amber-200 px-2.5 py-1.5 text-[11px] text-amber-800">
            <Check size={12} weight="bold" className="shrink-0 text-amber-600" />
            <span>
              Messages over ~768 chars show a &ldquo;Read more&rdquo; fold on mobile WhatsApp. Put your key hook & price near the top.
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
