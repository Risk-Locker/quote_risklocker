"use client";

import React from "react";
import { Badge } from "@/components/ui/badge";

export interface SharedCopilotReserveStatus {
  ai_ready: boolean;
  dedicated_non_motor_keys_count: number;
  active_lanes_count: number;
  total_rpd_remaining: number;
  barrels: Array<{
    lane_id: string;
    scope: string;
    rpd_remaining: number;
    rpd_limit: number;
  }>;
}

export function CopilotReserveBadge({ status }: { status: SharedCopilotReserveStatus | null }) {
  if (!status) return null;

  const totalLimit = status.barrels.reduce((acc, b) => acc + (Number(b.rpd_limit) || 0), 0);
  const pct = totalLimit > 0 ? Math.min(100, Math.round((status.total_rpd_remaining / totalLimit) * 100)) : null;

  if (!status.ai_ready) {
    return (
      <Badge variant="danger" className="font-mono text-[10.5px]">
        No AI Key
      </Badge>
    );
  }

  const label =
    status.dedicated_non_motor_keys_count > 0
      ? `non_motor_only · ${status.dedicated_non_motor_keys_count} Key${status.dedicated_non_motor_keys_count === 1 ? "" : "s"}${pct !== null ? ` · ${pct}% Reserve` : ""} (${status.total_rpd_remaining} RPD)`
      : `Shared Reserve${pct !== null ? ` · ${pct}%` : ""} (${status.total_rpd_remaining} RPD)`;

  return (
    <span title={`${status.active_lanes_count} active lane(s) · ${status.total_rpd_remaining} RPD remaining`}>
      <Badge variant={pct !== null && pct < 15 ? "warning" : "success"} className="font-mono text-[10.5px] tabular-nums">
        {label}
      </Badge>
    </span>
  );
}
