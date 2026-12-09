"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowsClockwise, GlobeHemisphereEast, MapPin, ShieldWarning, UserCheck } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { formatMalaysiaDateTime } from "@/lib/date-format";
import { LeafletSocMap, type SocMapStyle } from "./LeafletSocMap";
import type { SecurityMapFeed, SecurityMapMarker } from "./types";

export function SecurityMapTab() {
  const [hours, setHours] = useState(72);
  const [feed, setFeed] = useState<SecurityMapFeed | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [mapStyle, setMapStyle] = useState<SocMapStyle>("street");
  const [selectedMarkerId, setSelectedMarkerId] = useState<string | null>(null);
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

  const visibleMarkers = useMemo(
    () => (feed?.markers || []).filter((m) => visibleKinds[m.kind]),
    [feed, visibleKinds],
  );

  return (
    <div className="grid gap-4">
      <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => toggleKind("active_session")}
            className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-3 py-1.5 text-[12px] font-semibold transition-opacity ${
              visibleKinds.active_session ? "border-emerald-300 bg-emerald-50 text-emerald-900" : "opacity-45 border-[var(--rl-border)]"
            }`}
          >
            <span className="h-2.5 w-2.5 rounded-sm bg-emerald-600" />
            <UserCheck size={14} weight="bold" />
            Active Sessions ({feed?.counts.active_sessions ?? 0})
          </button>

          <button
            type="button"
            onClick={() => toggleKind("recent_login")}
            className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-3 py-1.5 text-[12px] font-semibold transition-opacity ${
              visibleKinds.recent_login ? "border-blue-300 bg-blue-50 text-blue-900" : "opacity-45 border-[var(--rl-border)]"
            }`}
          >
            <span className="h-2.5 w-2.5 rounded-sm bg-blue-600" />
            <MapPin size={14} weight="bold" />
            Recent Logins ({feed?.counts.recent_logins ?? 0})
          </button>

          <button
            type="button"
            onClick={() => toggleKind("blocked_threat")}
            className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-3 py-1.5 text-[12px] font-semibold transition-opacity ${
              visibleKinds.blocked_threat ? "border-red-300 bg-[var(--rl-red-light)] text-[var(--rl-red)]" : "opacity-45 border-[var(--rl-border)]"
            }`}
          >
            <span className="h-2.5 w-2.5 rounded-sm bg-red-600" />
            <ShieldWarning size={14} weight="bold" />
            Blocked Threats ({feed?.counts.blocked_threats ?? 0})
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] overflow-hidden">
            <button
              type="button"
              onClick={() => setMapStyle("street")}
              className={`px-2.5 py-1.5 text-[12px] font-semibold ${
                mapStyle === "street"
                  ? "bg-[var(--rl-text-strong)] text-white"
                  : "bg-[var(--rl-surface)] text-[var(--rl-text-muted)]"
              }`}
            >
              Street Map
            </button>
            <button
              type="button"
              onClick={() => setMapStyle("satellite")}
              className={`px-2.5 py-1.5 text-[12px] font-semibold inline-flex items-center gap-1 ${
                mapStyle === "satellite"
                  ? "bg-[var(--rl-text-strong)] text-white"
                  : "bg-[var(--rl-surface)] text-[var(--rl-text-muted)]"
              }`}
            >
              <GlobeHemisphereEast size={13} weight="bold" />
              Satellite
            </button>
          </div>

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
            Refresh
          </Button>
        </div>
      </Card>

      {error ? (
        <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2 text-[13px] font-semibold text-[var(--rl-red)]">
          {error}
        </div>
      ) : null}

      <Card className="p-3 grid gap-3">
        <LeafletSocMap
          feed={feed}
          visibleKinds={visibleKinds}
          mapStyle={mapStyle}
          selectedMarkerId={selectedMarkerId}
        />
        <p className="text-[11.5px] text-[var(--rl-text-muted)]">
          Green pins show active staff using exact Browser GPS when shared (with accuracy radius ring) or GeoIP city fallback. Red pins show OWASP WAF, honeypot probes, and blocked Google login attempts.
        </p>

        {visibleMarkers.length > 0 ? (
          <div className="border-t border-[var(--rl-border)] pt-3 grid gap-1.5 max-h-[240px] overflow-y-auto">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Pinned Coordinates ({visibleMarkers.length}) — Click to Zoom
            </div>
            {visibleMarkers.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setSelectedMarkerId(m.id)}
                className={`w-full text-left flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border px-3 py-2 text-[12px] transition-colors ${
                  selectedMarkerId === m.id
                    ? "border-[var(--rl-text-strong)] bg-[var(--rl-surface-muted)]"
                    : "border-[var(--rl-border)] hover:bg-[var(--rl-surface-muted)]/60"
                }`}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    className={`h-2.5 w-2.5 shrink-0 rounded-sm ${
                      m.kind === "active_session"
                        ? "bg-emerald-600"
                        : m.kind === "recent_login"
                          ? "bg-blue-600"
                          : "bg-red-600"
                    }`}
                  />
                  <span className="font-semibold text-[var(--rl-text-strong)] truncate">{m.title}</span>
                  <span className="text-[var(--rl-text-muted)] truncate">{m.subtitle}</span>
                </div>
                <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] text-[var(--rl-text-muted)]">
                  <span>{m.ip_address || "unknown"}</span>
                  <span>
                    {m.lat.toFixed(5)}, {m.lng.toFixed(5)} ({m.coord_source === "browser_gps" ? "Exact GPS" : "GeoIP"})
                  </span>
                  <span>{m.timestamp ? formatMalaysiaDateTime(m.timestamp) : ""}</span>
                </div>
              </button>
            ))}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
