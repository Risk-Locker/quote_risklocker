"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CornersOut, GlobeHemisphereEast, MagnifyingGlass, MapPin } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { formatMalaysiaDateTime } from "@/lib/date-format";
import { SocMapCanvas, type SocMapSelectionTrigger, type SocMapStyle } from "./SocMapCanvas";
import type { SecurityMapFeed, SecurityMapMarker } from "./types";

type SecurityMapTabProps = {
  refreshNonce: number;
  hours: number;
  onHoursChange: (hours: number) => void;
};

export function SecurityMapTab({ refreshNonce, hours, onHoursChange }: SecurityMapTabProps) {
  const [feed, setFeed] = useState<SecurityMapFeed | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [mapStyle, setMapStyle] = useState<SocMapStyle>("street");
  const [pinFilter, setPinFilter] = useState("");
  const [fitAllNonce, setFitAllNonce] = useState(0);
  const [selectionTrigger, setSelectionTrigger] = useState<SocMapSelectionTrigger>(null);
  const selectionSeqRef = useRef(0);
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
  }, [loadMap, refreshNonce]);

  function toggleKind(kind: SecurityMapMarker["kind"]) {
    setVisibleKinds((prev) => ({ ...prev, [kind]: !prev[kind] }));
  }

  function handleSelectPin(markerId: string) {
    selectionSeqRef.current += 1;
    setSelectionTrigger({ id: markerId, seq: selectionSeqRef.current });
  }

  const visibleMarkers = useMemo(() => {
    const base = (feed?.markers || []).filter((m) => visibleKinds[m.kind]);
    const q = pinFilter.trim().toLowerCase();
    if (!q) return base;
    return base.filter((m) =>
      [m.title, m.subtitle, m.ip_address, m.gps_address, m.city, m.country, m.isp]
        .filter(Boolean)
        .some((val) => String(val).toLowerCase().includes(q)),
    );
  }, [feed, visibleKinds, pinFilter]);

  return (
    <div className="grid gap-4">
      <Card className="p-3 flex flex-wrap items-center justify-between gap-3">
        <div
          className="inline-flex flex-wrap items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 gap-0.5"
          role="group"
          aria-label="Map marker layers"
        >
          <button
            type="button"
            onClick={() => toggleKind("active_session")}
            aria-pressed={visibleKinds.active_session}
            className={`inline-flex items-center gap-2 rounded-[4px] px-3 py-1.5 text-[12.5px] font-semibold transition-colors ${
              visibleKinds.active_session
                ? "bg-[var(--rl-surface)] text-[var(--rl-text-strong)] shadow-sm"
                : "text-[var(--rl-text-muted)] opacity-60 hover:opacity-90"
            }`}
          >
            <span className="h-2 w-2 rounded-[2px] bg-[var(--rl-success)]" />
            <span>Active</span>
            <span className="font-mono tabular-nums text-[11.5px] text-[var(--rl-text-muted)]">
              {feed?.counts?.active_sessions ?? 0}
            </span>
          </button>

          <button
            type="button"
            onClick={() => toggleKind("recent_login")}
            aria-pressed={visibleKinds.recent_login}
            className={`inline-flex items-center gap-2 rounded-[4px] px-3 py-1.5 text-[12.5px] font-semibold transition-colors ${
              visibleKinds.recent_login
                ? "bg-[var(--rl-surface)] text-[var(--rl-text-strong)] shadow-sm"
                : "text-[var(--rl-text-muted)] opacity-60 hover:opacity-90"
            }`}
          >
            <span className="h-2 w-2 rounded-[2px] bg-[var(--rl-black)]" />
            <span>Recent</span>
            <span className="font-mono tabular-nums text-[11.5px] text-[var(--rl-text-muted)]">
              {feed?.counts?.recent_logins ?? 0}
            </span>
          </button>

          <button
            type="button"
            onClick={() => toggleKind("blocked_threat")}
            aria-pressed={visibleKinds.blocked_threat}
            className={`inline-flex items-center gap-2 rounded-[4px] px-3 py-1.5 text-[12.5px] font-semibold transition-colors ${
              visibleKinds.blocked_threat
                ? "bg-[var(--rl-surface)] text-[var(--rl-text-strong)] shadow-sm"
                : "text-[var(--rl-text-muted)] opacity-60 hover:opacity-90"
            }`}
          >
            <span className="h-2 w-2 rounded-[2px] bg-[var(--rl-red)]" />
            <span>Threats</span>
            <span className="font-mono tabular-nums text-[11.5px] text-[var(--rl-text-muted)]">
              {feed?.counts?.blocked_threats ?? 0}
            </span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5">
            <button
              type="button"
              onClick={() => setMapStyle("street")}
              className={`rounded-[4px] px-3 py-1.5 text-[12.5px] font-semibold transition-colors ${
                mapStyle === "street"
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              Street
            </button>
            <button
              type="button"
              onClick={() => setMapStyle("satellite")}
              className={`rounded-[4px] px-3 py-1.5 text-[12.5px] font-semibold inline-flex items-center gap-1.5 transition-colors ${
                mapStyle === "satellite"
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              <GlobeHemisphereEast size={13} weight="bold" />
              Satellite
            </button>
          </div>

          <Select
            value={String(hours)}
            onChange={(e) => onHoursChange(Number(e.target.value))}
            className="w-[148px] min-h-[36px] py-1.5 text-[13px]"
            aria-label="Map activity timeframe"
          >
            <option value="24">Last 24 hours</option>
            <option value="72">Last 72 hours</option>
            <option value="168">Last 7 days</option>
            <option value="720">Last 30 days</option>
          </Select>

          <Button
            type="button"
            variant="secondary"
            size="sm"
            icon={<CornersOut size={14} weight="bold" />}
            onClick={() => setFitAllNonce((n) => n + 1)}
          >
            Fit all
          </Button>
        </div>
      </Card>

      {error ? (
        <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3.5 py-2.5 text-[13px] font-semibold text-[var(--rl-red)]">
          {error}
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_350px] items-start">
        <SocMapCanvas
          feed={feed}
          visibleKinds={visibleKinds}
          mapStyle={mapStyle}
          selectionTrigger={selectionTrigger}
          fitAllNonce={fitAllNonce}
        />

        <Card className="h-[560px] flex flex-col overflow-hidden">
          <div className="p-3.5 border-b border-[var(--rl-border)] grid gap-2.5 shrink-0">
            <div className="flex items-center justify-between gap-2">
              <div className="text-[13px] font-bold text-[var(--rl-text-strong)] flex items-center gap-1.5">
                <MapPin size={15} weight="bold" />
                <span>Pinned Activity</span>
              </div>
              <span className="font-mono tabular-nums text-[12px] font-semibold text-[var(--rl-text-muted)]">
                {loading ? "Syncing..." : `${visibleMarkers.length} pin${visibleMarkers.length === 1 ? "" : "s"}`}
              </span>
            </div>
            <div className="relative">
              <MagnifyingGlass
                size={14}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
              />
              <Input
                value={pinFilter}
                onChange={(e) => setPinFilter(e.target.value)}
                placeholder="Filter by user, street, IP..."
                className="min-h-[36px] pl-8 py-1.5 text-[13px]"
                aria-label="Filter pinned locations"
              />
            </div>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-[var(--rl-border)]">
            {visibleMarkers.length === 0 ? (
              <div className="p-6 text-center text-[13px] text-[var(--rl-text-muted)]">
                {loading ? "Loading verified GPS activity..." : "No verified GPS pins or threat markers match your current filters."}
              </div>
            ) : (
              visibleMarkers.map((m) => {
                const isSelected = selectionTrigger?.id === m.id;
                const dotColor =
                  m.kind === "active_session"
                    ? "bg-[var(--rl-success)]"
                    : m.kind === "recent_login"
                      ? "bg-[var(--rl-black)]"
                      : "bg-[var(--rl-red)]";
                const locLine =
                  m.gps_address ||
                  [m.city, m.country].filter(Boolean).join(", ") ||
                  `${m.lat.toFixed(4)}, ${m.lng.toFixed(4)}`;

                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => handleSelectPin(m.id)}
                    className={`w-full text-left px-3.5 py-3 grid gap-1 transition-colors ${
                      isSelected ? "bg-[var(--rl-bg)]" : "hover:bg-[var(--rl-bg)]/60"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className={`h-2 w-2 shrink-0 rounded-[2px] ${dotColor}`} />
                        <span className="text-[13px] font-semibold text-[var(--rl-text-strong)] truncate">
                          {m.title}
                        </span>
                      </div>
                      <span className="font-mono tabular-nums text-[11px] text-[var(--rl-text-muted)] shrink-0">
                        {m.ip_address || "unknown"}
                      </span>
                    </div>

                    <div className="text-[12px] text-[var(--rl-text)] leading-snug line-clamp-2">
                      {locLine}
                    </div>

                    <div className="flex items-center justify-between gap-2 text-[11px] text-[var(--rl-text-muted)]">
                      <span className="truncate">{m.subtitle || (m.coord_source === "browser_gps" ? "Exact GPS" : "GeoIP")}</span>
                      <span className="tabular-nums shrink-0">
                        {m.timestamp ? formatMalaysiaDateTime(m.timestamp) : ""}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
