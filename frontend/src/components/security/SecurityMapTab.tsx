"use client";

import { useCallback, useEffect, useState } from "react";
import { ArrowsClockwise, MapPin, ShieldWarning, UserCheck } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { LeafletSocMap } from "./LeafletSocMap";
import type { SecurityMapFeed, SecurityMapMarker } from "./types";

export function SecurityMapTab() {
  const [hours, setHours] = useState(72);
  const [feed, setFeed] = useState<SecurityMapFeed | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [visibleKinds, setVisibleKinds] = useState<Record<SecurityMapMarker["kind"], boolean>>({
    active_session: true,
    recent_login: true,
    blocked_threat: true,
  });

  const loadMap = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api<SecurityMapFeed>(`/security/map?hours=${hours}`);
      setFeed(res);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [hours]);

  useEffect(() => {
    void loadMap();
  }, [loadMap]);

  function toggleKind(kind: SecurityMapMarker["kind"]) {
    setVisibleKinds((prev) => ({ ...prev, [kind]: !prev[kind] }));
  }

  return (
    <div className="grid gap-4">
      <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => toggleKind("active_session")}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12px] font-semibold transition-opacity ${
              visibleKinds.active_session ? "border-emerald-300 bg-emerald-50 text-emerald-900" : "opacity-45 border-[var(--rl-border)]"
            }`}
          >
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" />
            <UserCheck size={14} weight="bold" />
            Active Sessions ({feed?.counts.active_sessions ?? 0})
          </button>

          <button
            type="button"
            onClick={() => toggleKind("recent_login")}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12px] font-semibold transition-opacity ${
              visibleKinds.recent_login ? "border-blue-300 bg-blue-50 text-blue-900" : "opacity-45 border-[var(--rl-border)]"
            }`}
          >
            <span className="h-2.5 w-2.5 rounded-full bg-blue-600" />
            <MapPin size={14} weight="bold" />
            Recent Logins ({feed?.counts.recent_logins ?? 0})
          </button>

          <button
            type="button"
            onClick={() => toggleKind("blocked_threat")}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12px] font-semibold transition-opacity ${
              visibleKinds.blocked_threat ? "border-red-300 bg-[var(--rl-red-light)] text-[var(--rl-red)]" : "opacity-45 border-[var(--rl-border)]"
            }`}
          >
            <span className="h-2.5 w-2.5 rounded-full bg-red-600" />
            <ShieldWarning size={14} weight="bold" />
            Blocked Threats &amp; Bots ({feed?.counts.blocked_threats ?? 0})
          </button>
        </div>

        <div className="flex items-center gap-2">
          <Select value={String(hours)} onChange={(e) => setHours(Number(e.target.value))} className="w-[140px]">
            <option value="24">Last 24 hours</option>
            <option value="72">Last 72 hours</option>
            <option value="168">Last 7 days</option>
            <option value="720">Last 30 days</option>
          </Select>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={loading}
            icon={<ArrowsClockwise size={14} weight="bold" />}
            onClick={() => void loadMap()}
          >
            Refresh Map
          </Button>
        </div>
      </Card>

      {error ? (
        <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2 text-[13px] font-semibold text-[var(--rl-red)]">
          {error}
        </div>
      ) : null}

      <Card className="p-3 grid gap-2">
        <LeafletSocMap feed={feed} visibleKinds={visibleKinds} />
        <p className="text-[11.5px] text-[var(--rl-text-muted)]">
          Green markers use exact Browser GPS coordinates when shared (falling back to GeoIP coordinates). Red markers show OWASP WAF blocks, honeypot probes (`/wp-admin`, `/.env`), and unauthorized Google attempts.
        </p>
      </Card>
    </div>
  );
}
