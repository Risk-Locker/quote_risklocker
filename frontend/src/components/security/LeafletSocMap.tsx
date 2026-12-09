"use client";

import { useEffect, useRef, useState } from "react";
import type LType from "leaflet";
import "leaflet/dist/leaflet.css";
import { formatMalaysiaDateTime } from "@/lib/date-format";
import type { SecurityMapFeed, SecurityMapMarker } from "./types";

export type SocMapStyle = "street" | "satellite";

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

function buildPopupHtml(m: SecurityMapMarker, color: string): string {
  const labelKind =
    m.kind === "active_session"
      ? "Active Session"
      : m.kind === "recent_login"
        ? "Recent Login"
        : `Blocked Threat (${escapeHtml(m.severity || "high")})`;
  const coordBadge =
    m.coord_source === "browser_gps"
      ? `Exact GPS${m.accuracy_m ? ` (±${Math.round(m.accuracy_m)}m)` : ""}`
      : "GeoIP Approximate";
  const coordsStr = `${m.lat.toFixed(6)}, ${m.lng.toFixed(6)}`;
  const gmapsUrl = `https://www.google.com/maps?q=${encodeURIComponent(coordsStr)}`;
  const distNote =
    m.gps_ip_distance_km !== undefined && m.gps_ip_distance_km !== null
      ? `<br/>GPS/IP Drift: ${m.gps_ip_distance_km.toFixed(1)} km`
      : "";

  return `<div style="font-size:12px;line-height:1.45;min-width:210px">
    <div style="font-weight:700;color:${color}">${labelKind}</div>
    <div style="font-weight:700;margin-top:2px">${escapeHtml(m.title)}</div>
    <div>${escapeHtml(m.subtitle)}</div>
    <div style="margin-top:4px;font-family:monospace">${escapeHtml(m.ip_address || "unknown")}</div>
    <div>${escapeHtml([m.city, m.country].filter(Boolean).join(", ") || "Unknown")} ${m.isp ? `· ${escapeHtml(m.isp)}` : ""}</div>
    <div>Precision: <strong>${escapeHtml(coordBadge)}</strong>${distNote}</div>
    <div style="font-family:monospace;font-size:11px;margin-top:3px">Coords: ${coordsStr} · <a href="${gmapsUrl}" target="_blank" rel="noopener noreferrer" style="color:#b91c1c;font-weight:600;text-decoration:underline">Google Maps</a></div>
    <div style="color:#64748b;margin-top:3px">${m.timestamp ? escapeHtml(formatMalaysiaDateTime(m.timestamp)) : ""}</div>
  </div>`;
}

export function LeafletSocMap({
  feed,
  visibleKinds,
  mapStyle = "street",
  selectedMarkerId = null,
}: {
  feed: SecurityMapFeed | null;
  visibleKinds: Record<SecurityMapMarker["kind"], boolean>;
  mapStyle?: SocMapStyle;
  selectedMarkerId?: string | null;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<LType.Map | null>(null);
  const tileLayerRef = useRef<LType.TileLayer | null>(null);
  const layerGroupRef = useRef<LType.LayerGroup | null>(null);
  const markerByIdRef = useRef<Map<string, LType.Marker>>(new Map());
  const [mapReady, setMapReady] = useState(false);

  useEffect(() => {
    let mounted = true;
    let resizeObs: ResizeObserver | null = null;
    let invalidateTimer: number | null = null;

    async function initMap() {
      if (!containerRef.current || mapRef.current) return;
      const L = (await import("leaflet")).default;
      if (!mounted || !containerRef.current) return;

      const map = L.map(containerRef.current, {
        center: [1.5469, 103.7128],
        zoom: 12,
        scrollWheelZoom: true,
      });

      const group = L.layerGroup().addTo(map);
      mapRef.current = map;
      layerGroupRef.current = group;

      invalidateTimer = window.setTimeout(() => {
        map.invalidateSize();
      }, 150);

      if (typeof ResizeObserver !== "undefined" && containerRef.current) {
        resizeObs = new ResizeObserver(() => {
          map.invalidateSize();
        });
        resizeObs.observe(containerRef.current);
      }

      setMapReady(true);
    }

    void initMap();
    return () => {
      mounted = false;
      setMapReady(false);
      if (invalidateTimer !== null) window.clearTimeout(invalidateTimer);
      if (resizeObs) resizeObs.disconnect();
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        tileLayerRef.current = null;
        layerGroupRef.current = null;
      }
      markerByIdRef.current.clear();
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function syncTileLayer() {
      const map = mapRef.current;
      if (!map || !mapReady) return;
      const L = (await import("leaflet")).default;
      if (cancelled) return;

      if (tileLayerRef.current) {
        map.removeLayer(tileLayerRef.current);
        tileLayerRef.current = null;
      }

      const url =
        mapStyle === "satellite"
          ? "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
          : "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
      const attribution =
        mapStyle === "satellite"
          ? "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics"
          : "&copy; OpenStreetMap contributors";

      tileLayerRef.current = L.tileLayer(url, {
        attribution,
        maxZoom: 19,
      }).addTo(map);
    }

    void syncTileLayer();
    return () => {
      cancelled = true;
    };
  }, [mapReady, mapStyle]);

  useEffect(() => {
    let cancelled = false;
    async function syncMarkers() {
      const map = mapRef.current;
      const group = layerGroupRef.current;
      if (!map || !group || !feed || !mapReady) return;
      const L = (await import("leaflet")).default;
      if (cancelled) return;

      group.clearLayers();
      markerByIdRef.current.clear();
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
        const size = m.kind === "blocked_threat" ? Math.min(22, 14 + Math.round(Math.log2((m.hit_count || 1) + 1) * 2)) : 16;

        if (m.coord_source === "browser_gps" && m.accuracy_m && m.accuracy_m > 0) {
          L.circle([m.lat, m.lng], {
            radius: Math.min(m.accuracy_m, 500),
            color,
            weight: 1,
            fillColor: color,
            fillOpacity: 0.12,
          }).addTo(group);
        }

        const icon = L.divIcon({
          className: "",
          iconSize: [size, size],
          iconAnchor: [size / 2, size / 2],
          popupAnchor: [0, -(size / 2)],
          html: `<div style="width:${size}px;height:${size}px;border-radius:50%;background:${color};border:2.5px solid #ffffff;box-shadow:0 1px 5px rgba(0,0,0,0.45);"></div>`,
        });

        const marker = L.marker([m.lat, m.lng], { icon });
        marker.bindPopup(buildPopupHtml(m, color));
        marker.addTo(group);
        markerByIdRef.current.set(m.id, marker);
        boundsPoints.push([m.lat, m.lng]);
      }

      if (boundsPoints.length === 1) {
        map.setView(boundsPoints[0], 16);
      } else if (boundsPoints.length > 1) {
        const bounds = L.latLngBounds(boundsPoints);
        map.fitBounds(bounds, { padding: [40, 40], maxZoom: 16 });
      }
      map.invalidateSize();
    }

    void syncMarkers();
    return () => {
      cancelled = true;
    };
  }, [feed, visibleKinds, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !selectedMarkerId || !feed) return;
    const found = feed.markers.find((item) => item.id === selectedMarkerId);
    const marker = markerByIdRef.current.get(selectedMarkerId);
    if (found) {
      map.flyTo([found.lat, found.lng], 17, { duration: 0.5 });
      if (marker) {
        window.setTimeout(() => marker.openPopup(), 250);
      }
    }
  }, [selectedMarkerId, mapReady, feed]);

  return (
    <div
      ref={containerRef}
      className="h-[480px] w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface-muted)] z-0"
    />
  );
}
