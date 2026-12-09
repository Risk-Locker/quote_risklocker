"use client";

import { useEffect, useRef } from "react";
import type LType from "leaflet";
import "leaflet/dist/leaflet.css";
import { formatMalaysiaDateTime } from "@/lib/date-format";
import type { SecurityMapFeed, SecurityMapMarker } from "./types";

function escapeHtml(raw: string | null | undefined): string {
  return String(raw ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function markerColor(kind: SecurityMapMarker["kind"]): string {
  if (kind === "active_session") return "#16a34a";
  if (kind === "recent_login") return "#2563eb";
  return "#dc2626";
}

export function LeafletSocMap({
  feed,
  visibleKinds,
}: {
  feed: SecurityMapFeed | null;
  visibleKinds: Record<SecurityMapMarker["kind"], boolean>;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<LType.Map | null>(null);
  const layerGroupRef = useRef<LType.LayerGroup | null>(null);

  useEffect(() => {
    let mounted = true;
    async function initMap() {
      if (!containerRef.current || mapRef.current) return;
      const L = (await import("leaflet")).default;
      if (!mounted || !containerRef.current) return;

      const map = L.map(containerRef.current, {
        center: [1.5469, 103.7128],
        zoom: 7,
        scrollWheelZoom: true,
      });

      L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", {
        attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
        maxZoom: 19,
      }).addTo(map);

      const group = L.layerGroup().addTo(map);
      mapRef.current = map;
      layerGroupRef.current = group;
    }

    void initMap();
    return () => {
      mounted = false;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        layerGroupRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function syncMarkers() {
      const map = mapRef.current;
      const group = layerGroupRef.current;
      if (!map || !group || !feed) return;
      const L = (await import("leaflet")).default;
      if (cancelled) return;

      group.clearLayers();
      const boundsPoints: Array<[number, number]> = [];

      if (feed.geofence) {
        L.circle([feed.geofence.lat, feed.geofence.lng], {
          radius: feed.geofence.radius_km * 1000,
          color: "#b91c1c",
          weight: 1.5,
          dashArray: "6 6",
          fillColor: "#fee2e2",
          fillOpacity: 0.14,
        })
          .bindPopup(
            `<strong>${escapeHtml(feed.geofence.label)}</strong><br/>Radius: ${feed.geofence.radius_km} km (${escapeHtml(feed.geofence.action)})`,
          )
          .addTo(group);
        boundsPoints.push([feed.geofence.lat, feed.geofence.lng]);
      }

      for (const m of feed.markers) {
        if (!visibleKinds[m.kind]) continue;
        const color = markerColor(m.kind);
        const radius = m.kind === "blocked_threat" ? Math.min(14, 6 + Math.log2((m.hit_count || 1) + 1) * 2) : 8;
        const marker = L.circleMarker([m.lat, m.lng], {
          radius,
          color,
          fillColor: color,
          fillOpacity: 0.78,
          weight: 2,
        });

        const labelKind =
          m.kind === "active_session"
            ? "Active Session"
            : m.kind === "recent_login"
              ? "Recent Login"
              : `Blocked Threat (${escapeHtml(m.severity || "high")})`;
        const coordBadge = m.coord_source === "browser_gps" ? "Exact Browser GPS" : "GeoIP Approx";
        const distNote =
          m.gps_ip_distance_km !== undefined && m.gps_ip_distance_km !== null
            ? `<br/>GPS/IP Drift: ${m.gps_ip_distance_km.toFixed(1)} km`
            : "";

        marker.bindPopup(
          `<div style="font-size:12px;line-height:1.45;min-width:190px">
            <div style="font-weight:700;color:${color}">${labelKind}</div>
            <div style="font-weight:700;margin-top:2px">${escapeHtml(m.title)}</div>
            <div>${escapeHtml(m.subtitle)}</div>
            <div style="margin-top:4px;font-family:monospace">${escapeHtml(m.ip_address || "unknown")}</div>
            <div>${escapeHtml([m.city, m.country].filter(Boolean).join(", ") || "Unknown")} · ${escapeHtml(m.isp || "")}</div>
            <div>Source: <strong>${coordBadge}</strong>${distNote}</div>
            <div style="color:#64748b;margin-top:2px">${m.timestamp ? escapeHtml(formatMalaysiaDateTime(m.timestamp)) : ""}</div>
          </div>`,
        );
        marker.addTo(group);
        boundsPoints.push([m.lat, m.lng]);
      }

      if (boundsPoints.length > 0) {
        const bounds = L.latLngBounds(boundsPoints);
        map.fitBounds(bounds, { padding: [36, 36], maxZoom: 12 });
      }
    }

    void syncMarkers();
    return () => {
      cancelled = true;
    };
  }, [feed, visibleKinds]);

  return (
    <div
      ref={containerRef}
      className="h-[480px] w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface-muted)] z-0"
    />
  );
}
