"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { MagnifyingGlass, MapPin, X } from "@phosphor-icons/react";
import type * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { api } from "@/lib/api";
import { formatMalaysiaDateTime } from "@/lib/date-format";
import type { SecurityMapFeed, SecurityMapMarker, SecurityMapSearchResult } from "./types";

export type SocMapStyle = "street" | "satellite";
export type SocMapSelectionTrigger = { id: string; seq: number } | null;

const OPENFREEMAP_STREET_STYLE = "https://tiles.openfreemap.org/styles/bright";

function buildSatelliteHybridStyle(): maplibregl.StyleSpecification {
  return {
    version: 8,
    sources: {
      "esri-imagery": {
        type: "raster",
        tiles: [
          "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        ],
        tileSize: 256,
        maxzoom: 19,
        attribution: "Tiles &copy; Esri, Maxar, Earthstar Geographics",
      },
      "esri-roads": {
        type: "raster",
        tiles: [
          "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}",
        ],
        tileSize: 256,
        maxzoom: 19,
      },
      "esri-places": {
        type: "raster",
        tiles: [
          "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
        ],
        tileSize: 256,
        maxzoom: 19,
      },
    },
    layers: [
      { id: "esri-imagery-layer", type: "raster", source: "esri-imagery" },
      {
        id: "esri-roads-layer",
        type: "raster",
        source: "esri-roads",
        paint: { "raster-opacity": 0.85 },
      },
      {
        id: "esri-places-layer",
        type: "raster",
        source: "esri-places",
        paint: { "raster-opacity": 0.95 },
      },
    ],
  };
}

function escapeHtml(raw: string | null | undefined): string {
  return String(raw ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function markerColor(kind: SecurityMapMarker["kind"]): string {
  if (kind === "active_session") return "#2f7d32";
  if (kind === "recent_login") return "#1b1717";
  return "#ed1c24";
}

function createGeoJsonCircle(
  lng: number,
  lat: number,
  radiusMeters: number,
  steps = 64,
): [number, number][][] {
  const coords: [number, number][] = [];
  const earthRadiusM = 6378137;
  const latRad = (lat * Math.PI) / 180;
  const dLat = radiusMeters / earthRadiusM;
  const dLng = dLat / Math.max(0.01, Math.cos(latRad));

  for (let i = 0; i <= steps; i += 1) {
    const theta = (i / steps) * Math.PI * 2;
    const pLat = lat + ((dLat * Math.sin(theta)) * 180) / Math.PI;
    const pLng = lng + ((dLng * Math.cos(theta)) * 180) / Math.PI;
    coords.push([pLng, pLat]);
  }
  return [coords];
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
      ? `Exact GPS${m.accuracy_m ? ` (±${Math.round(m.accuracy_m)} m)` : ""}`
      : "IP Approximate";
  const coordsStr = `${m.lat.toFixed(6)}, ${m.lng.toFixed(6)}`;
  const gmapsUrl = `https://www.google.com/maps?q=${encodeURIComponent(coordsStr)}`;
  const primaryLocation =
    m.gps_address || [m.city, m.country].filter(Boolean).join(", ") || "Location resolving";
  const secondaryNet =
    m.gps_address && (m.city || m.country || m.isp)
      ? `<div style="color:#6e6e73;font-size:11.5px;margin-top:2px">IP Network: ${escapeHtml(
          [m.city, m.country].filter(Boolean).join(", ") || "Unknown",
        )}${m.isp ? ` · ${escapeHtml(m.isp)}` : ""}</div>`
      : m.isp
        ? `<div style="color:#6e6e73;font-size:11.5px;margin-top:2px">ISP: ${escapeHtml(m.isp)}</div>`
        : "";
  const distNote =
    m.gps_ip_distance_km !== undefined && m.gps_ip_distance_km !== null
      ? ` · Drift ${m.gps_ip_distance_km.toFixed(1)} km`
      : "";

  return `<div style="font-family:Inter,-apple-system,sans-serif;font-size:12px;line-height:1.45;min-width:230px;max-width:300px;color:#1b1717">
    <div style="font-weight:700;color:${color}">${labelKind}</div>
    <div style="font-weight:700;font-size:13px;margin-top:2px">${escapeHtml(m.title)}</div>
    <div style="color:#6e6e73">${escapeHtml(m.subtitle)}</div>
    <div style="margin-top:6px;font-weight:600;color:#1b1717">${escapeHtml(primaryLocation)}</div>
    ${secondaryNet}
    <div style="margin-top:5px;font-family:'JetBrains Mono',monospace;font-size:11px;color:#454545">${escapeHtml(m.ip_address || "unknown")}</div>
    <div style="font-size:11.5px;color:#454545">Precision: <strong>${escapeHtml(coordBadge)}</strong>${escapeHtml(distNote)}</div>
    <div style="font-family:'JetBrains Mono',monospace;font-size:11px;margin-top:4px">${coordsStr} · <a href="${gmapsUrl}" target="_blank" rel="noopener noreferrer" style="color:#ed1c24;font-weight:600;text-decoration:underline">Open in Google Maps</a></div>
    <div style="color:#6e6e73;font-size:11px;margin-top:4px">${m.timestamp ? escapeHtml(formatMalaysiaDateTime(m.timestamp)) : ""}</div>
  </div>`;
}

export function SocMapCanvas({
  feed,
  visibleKinds,
  mapStyle = "street",
  selectionTrigger = null,
  fitAllNonce = 0,
}: {
  feed: SecurityMapFeed | null;
  visibleKinds: Record<SecurityMapMarker["kind"], boolean>;
  mapStyle?: SocMapStyle;
  selectionTrigger?: SocMapSelectionTrigger;
  fitAllNonce?: number;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const mlModuleRef = useRef<typeof maplibregl | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const markerByIdRef = useRef<Map<string, { marker: maplibregl.Marker; item: SecurityMapMarker }>>(new Map());
  const searchMarkerRef = useRef<maplibregl.Marker | null>(null);

  const [mapReady, setMapReady] = useState(false);
  const currentStyleRef = useRef<SocMapStyle>(mapStyle);
  const hasInitialFitRef = useRef(false);
  const lastFitAllNonceRef = useRef(0);
  const lastSelectionSeqRef = useRef(0);
  const latestOverlayRef = useRef<{ feed: SecurityMapFeed | null; visibleKinds: Record<SecurityMapMarker["kind"], boolean> }>({
    feed,
    visibleKinds,
  });
  latestOverlayRef.current = { feed, visibleKinds };

  // Place search bar state
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SecurityMapSearchResult[]>([]);
  const [searchBusy, setSearchBusy] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [activeResultIdx, setActiveResultIdx] = useState(-1);
  const skipNextSearchRef = useRef(false);

  const syncOverlaySources = useCallback((map: maplibregl.Map) => {
    const { feed: curFeed, visibleKinds: curKinds } = latestOverlayRef.current;
    if (!curFeed || !map.isStyleLoaded()) return;

    const ringFeatures: Array<{
      type: "Feature";
      properties: { color: string; kind: string };
      geometry: { type: "Polygon"; coordinates: [number, number][][] };
    }> = [];

    if (curFeed.geofence) {
      ringFeatures.push({
        type: "Feature",
        properties: { color: "#ed1c24", kind: "geofence" },
        geometry: {
          type: "Polygon",
          coordinates: createGeoJsonCircle(
            curFeed.geofence.lng,
            curFeed.geofence.lat,
            curFeed.geofence.radius_km * 1000,
          ),
        },
      });
    }

    for (const m of curFeed.markers) {
      if (!curKinds[m.kind]) continue;
      if (m.coord_source === "browser_gps" && m.accuracy_m && m.accuracy_m > 0) {
        ringFeatures.push({
          type: "Feature",
          properties: { color: markerColor(m.kind), kind: "accuracy" },
          geometry: {
            type: "Polygon",
            coordinates: createGeoJsonCircle(m.lng, m.lat, Math.min(m.accuracy_m, 500)),
          },
        });
      }
    }

    const fc = { type: "FeatureCollection" as const, features: ringFeatures };
    const existingSource = map.getSource("rl-soc-rings") as maplibregl.GeoJSONSource | undefined;
    if (existingSource) {
      existingSource.setData(fc);
      return;
    }

    map.addSource("rl-soc-rings", { type: "geojson", data: fc });
    map.addLayer({
      id: "rl-soc-rings-fill",
      type: "fill",
      source: "rl-soc-rings",
      paint: {
        "fill-color": ["get", "color"],
        "fill-opacity": 0.1,
      },
    });
    map.addLayer({
      id: "rl-soc-rings-stroke",
      type: "line",
      source: "rl-soc-rings",
      paint: {
        "line-color": ["get", "color"],
        "line-width": 1.5,
        "line-opacity": 0.75,
      },
    });
  }, []);

  // Initialize MapLibre once
  useEffect(() => {
    let mounted = true;
    let resizeObs: ResizeObserver | null = null;
    const markersMap = markerByIdRef.current;

    async function init() {
      if (!containerRef.current || mapRef.current) return;
      const ml = await import("maplibre-gl");
      if (!mounted || !containerRef.current) return;

      mlModuleRef.current = ml;
      // Bundling maplibre-gl rewrites import.meta.url to build-machine file:// paths; serve the module worker from /public under self CSP.
      ml.setWorkerUrl("/maplibre-gl-worker.mjs");
      const initialStyle =
        currentStyleRef.current === "satellite"
          ? buildSatelliteHybridStyle()
          : OPENFREEMAP_STREET_STYLE;

      const map = new ml.Map({
        container: containerRef.current,
        style: initialStyle,
        center: [103.7128, 1.5469],
        zoom: 12,
        attributionControl: { compact: true },
      });

      map.addControl(new ml.NavigationControl({ visualizePitch: true }), "top-right");
      map.addControl(new ml.FullscreenControl(), "top-right");
      map.addControl(new ml.ScaleControl({ maxWidth: 110, unit: "metric" }), "bottom-left");

      map.on("style.load", () => {
        if (!mounted) return;
        syncOverlaySources(map);
      });

      map.on("load", () => {
        if (!mounted) return;
        syncOverlaySources(map);
        setMapReady(true);
      });

      if (typeof ResizeObserver !== "undefined" && containerRef.current) {
        resizeObs = new ResizeObserver(() => {
          map.resize();
        });
        resizeObs.observe(containerRef.current);
      }

      mapRef.current = map;
    }

    void init();

    return () => {
      mounted = false;
      setMapReady(false);
      if (resizeObs) resizeObs.disconnect();
      for (const mk of markersRef.current) {
        mk.remove();
      }
      markersRef.current = [];
      markersMap.clear();
      if (searchMarkerRef.current) {
        searchMarkerRef.current.remove();
        searchMarkerRef.current = null;
      }
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
  }, [syncOverlaySources]);

  // Switch Street <-> Satellite style without moving camera
  useEffect(() => {
    const map = mapRef.current;
    if (!map || currentStyleRef.current === mapStyle) return;
    currentStyleRef.current = mapStyle;
    map.setStyle(
      mapStyle === "satellite" ? buildSatelliteHybridStyle() : OPENFREEMAP_STREET_STYLE,
    );
  }, [mapStyle]);

  // Sync markers & rings without moving camera after initial load
  useEffect(() => {
    const map = mapRef.current;
    const ml = mlModuleRef.current;
    if (!map || !ml || !feed || !mapReady) return;

    for (const mk of markersRef.current) {
      mk.remove();
    }
    markersRef.current = [];
    markerByIdRef.current.clear();

    const boundsPoints: Array<[number, number]> = [];
    if (feed.geofence) {
      boundsPoints.push([feed.geofence.lng, feed.geofence.lat]);
    }

    for (const m of feed.markers) {
      if (!visibleKinds[m.kind]) continue;
      const color = markerColor(m.kind);
      const size =
        m.kind === "blocked_threat"
          ? Math.min(22, 14 + Math.round(Math.log2((m.hit_count || 1) + 1) * 2))
          : 15;

      const el = document.createElement("button");
      el.type = "button";
      el.setAttribute("aria-label", `${m.title} (${m.gps_address || m.ip_address || "Pin"})`);
      el.style.width = `${size}px`;
      el.style.height = `${size}px`;
      el.style.borderRadius = "50%";
      el.style.background = color;
      el.style.border = "2.5px solid #ffffff";
      el.style.boxShadow = "0 1px 6px rgba(0,0,0,0.45)";
      el.style.cursor = "pointer";
      el.style.padding = "0";

      const popup = new ml.Popup({ offset: 12, maxWidth: "320px" }).setHTML(buildPopupHtml(m, color));
      const marker = new ml.Marker({ element: el })
        .setLngLat([m.lng, m.lat])
        .setPopup(popup)
        .addTo(map);

      markersRef.current.push(marker);
      markerByIdRef.current.set(m.id, { marker, item: m });
      boundsPoints.push([m.lng, m.lat]);
    }

    syncOverlaySources(map);

    const shouldForceFit = fitAllNonce > lastFitAllNonceRef.current;
    if (shouldForceFit) {
      lastFitAllNonceRef.current = fitAllNonce;
    }

    if ((!hasInitialFitRef.current && boundsPoints.length > 0) || (shouldForceFit && boundsPoints.length > 0)) {
      hasInitialFitRef.current = true;
      if (boundsPoints.length === 1) {
        map.flyTo({ center: boundsPoints[0], zoom: 15.5, duration: 450 });
      } else {
        const bounds = new ml.LngLatBounds(boundsPoints[0], boundsPoints[0]);
        for (const pt of boundsPoints.slice(1)) {
          bounds.extend(pt);
        }
        map.fitBounds(bounds, { padding: 56, maxZoom: 15.5, duration: 450 });
      }
    }
  }, [feed, visibleKinds, mapReady, fitAllNonce, syncOverlaySources]);

  // Pan & open popup ONLY when selectionTrigger.seq increments (never on feed refresh)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !selectionTrigger || selectionTrigger.seq === lastSelectionSeqRef.current) {
      return;
    }
    lastSelectionSeqRef.current = selectionTrigger.seq;
    const entry = markerByIdRef.current.get(selectionTrigger.id);
    if (!entry) return;

    map.flyTo({
      center: [entry.item.lng, entry.item.lat],
      zoom: Math.max(map.getZoom(), 15.5),
      duration: 500,
    });
    const popup = entry.marker.getPopup();
    if (popup && !popup.isOpen()) {
      entry.marker.togglePopup();
    }
  }, [mapReady, selectionTrigger]);

  // Debounced place search via backend (/security/map/search -> Geoapify or Photon)
  useEffect(() => {
    if (skipNextSearchRef.current) {
      skipNextSearchRef.current = false;
      return;
    }
    const q = searchQuery.trim();
    if (q.length < 2) {
      setSearchResults([]);
      setSearchOpen(false);
      setSearchBusy(false);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSearchBusy(true);
      try {
        const res = await api<{ provider: string; results: SecurityMapSearchResult[] }>(
          `/security/map/search?q=${encodeURIComponent(q)}&limit=6`,
          { signal: controller.signal },
        );
        setSearchResults(res.results || []);
        setSearchOpen(true);
        setActiveResultIdx(-1);
      } catch {
        if (!controller.signal.aborted) {
          setSearchResults([]);
        }
      } finally {
        if (!controller.signal.aborted) {
          setSearchBusy(false);
        }
      }
    }, 300);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [searchQuery]);

  function handleSelectPlace(place: SecurityMapSearchResult) {
    skipNextSearchRef.current = true;
    setSearchQuery(place.label);
    setSearchOpen(false);
    setActiveResultIdx(-1);

    const map = mapRef.current;
    const ml = mlModuleRef.current;
    if (!map || !ml) return;

    if (searchMarkerRef.current) {
      searchMarkerRef.current.remove();
      searchMarkerRef.current = null;
    }

    const el = document.createElement("div");
    el.style.width = "16px";
    el.style.height = "16px";
    el.style.borderRadius = "50%";
    el.style.background = "#1b1717";
    el.style.border = "3px solid #ed1c24";
    el.style.boxShadow = "0 2px 8px rgba(0,0,0,0.45)";

    const coordsStr = `${place.lat.toFixed(6)}, ${place.lng.toFixed(6)}`;
    const popupHtml = `<div style="font-family:Inter,-apple-system,sans-serif;font-size:12px;line-height:1.45;max-width:260px;color:#1b1717">
      <div style="font-weight:700">${escapeHtml(place.label)}</div>
      ${place.subtitle ? `<div style="color:#6e6e73;margin-top:2px">${escapeHtml(place.subtitle)}</div>` : ""}
      <div style="font-family:'JetBrains Mono',monospace;font-size:11px;margin-top:4px">${coordsStr} · <a href="https://www.google.com/maps?q=${encodeURIComponent(coordsStr)}" target="_blank" rel="noopener noreferrer" style="color:#ed1c24;font-weight:600;text-decoration:underline">Google Maps</a></div>
    </div>`;

    const marker = new ml.Marker({ element: el })
      .setLngLat([place.lng, place.lat])
      .setPopup(new ml.Popup({ offset: 12 }).setHTML(popupHtml))
      .addTo(map);
    marker.togglePopup();
    searchMarkerRef.current = marker;

    if (place.bbox && place.bbox.length === 4) {
      map.fitBounds(
        [
          [place.bbox[0], place.bbox[1]],
          [place.bbox[2], place.bbox[3]],
        ],
        { padding: 60, maxZoom: 16, duration: 550 },
      );
    } else {
      map.flyTo({ center: [place.lng, place.lat], zoom: 15.5, duration: 550 });
    }
  }

  function clearSearch() {
    setSearchQuery("");
    setSearchResults([]);
    setSearchOpen(false);
    setActiveResultIdx(-1);
    if (searchMarkerRef.current) {
      searchMarkerRef.current.remove();
      searchMarkerRef.current = null;
    }
  }

  return (
    <div className="grid gap-2">
      <div className="relative h-[560px] w-full overflow-hidden rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-bg)]">
        <div className="absolute left-3 top-3 z-10 w-[270px] sm:w-[340px]">
          <div className="relative flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-[var(--rl-shadow)]">
            <MagnifyingGlass
              size={15}
              weight="bold"
              className="pointer-events-none absolute left-3 text-[var(--rl-text-muted)]"
            />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onFocus={() => {
                if (searchResults.length > 0) setSearchOpen(true);
              }}
              onKeyDown={(e) => {
                if (!searchOpen || searchResults.length === 0) return;
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setActiveResultIdx((i) => Math.min(searchResults.length - 1, i + 1));
                } else if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setActiveResultIdx((i) => Math.max(0, i - 1));
                } else if (e.key === "Enter" && activeResultIdx >= 0) {
                  e.preventDefault();
                  handleSelectPlace(searchResults[activeResultIdx]);
                } else if (e.key === "Escape") {
                  setSearchOpen(false);
                }
              }}
              placeholder="Search street, Taman, city, or place..."
              aria-label="Search map location"
              className="h-9 w-full rounded-[var(--rl-radius-sm)] bg-transparent pl-9 pr-8 text-[13px] text-[var(--rl-text-strong)] placeholder:text-[var(--rl-text-muted)] focus:outline-none"
            />
            {searchQuery ? (
              <button
                type="button"
                onClick={clearSearch}
                aria-label="Clear location search"
                className="absolute right-2 rounded-[4px] p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              >
                <X size={13} weight="bold" />
              </button>
            ) : null}
          </div>

          {searchOpen && (searchBusy || searchResults.length > 0 || searchQuery.trim().length >= 2) ? (
            <div className="mt-1.5 overflow-hidden rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-[var(--rl-shadow-lift)]">
              {searchBusy ? (
                <div className="px-3 py-2.5 text-[12px] text-[var(--rl-text-muted)]">
                  Searching locations...
                </div>
              ) : searchResults.length === 0 ? (
                <div className="px-3 py-2.5 text-[12px] text-[var(--rl-text-muted)]">
                  No matching locations found.
                </div>
              ) : (
                <ul className="max-h-[240px] overflow-y-auto divide-y divide-[var(--rl-border)]">
                  {searchResults.map((res, idx) => (
                    <li key={`${res.lat}-${res.lng}-${idx}`}>
                      <button
                        type="button"
                        onClick={() => handleSelectPlace(res)}
                        className={`w-full text-left px-3 py-2 flex items-start gap-2 transition-colors ${
                          idx === activeResultIdx ? "bg-[var(--rl-bg)]" : "hover:bg-[var(--rl-bg)]/60"
                        }`}
                      >
                        <MapPin size={14} weight="bold" className="shrink-0 mt-0.5 text-[var(--rl-red)]" />
                        <div className="min-w-0">
                          <div className="text-[12.5px] font-semibold text-[var(--rl-text-strong)] truncate">
                            {res.label}
                          </div>
                          {res.subtitle ? (
                            <div className="text-[11.5px] text-[var(--rl-text-muted)] truncate">
                              {res.subtitle}
                            </div>
                          ) : null}
                        </div>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : null}
        </div>

        <div ref={containerRef} className="h-full w-full z-0" />
      </div>

      <p className="text-[11.5px] text-[var(--rl-text-muted)]">
        Vector street map via OpenFreeMap &amp; hybrid satellite via Esri Imagery + Places (100% free, zero credit card).{" "}
        {feed?.geocoding_provider === "geoapify"
          ? "Address search & street geocoding powered by Geoapify."
          : "Address search & geocoding using zero-key Photon + Nominatim (set optional GEOAPIFY_API_KEY for 3,000/day enhanced Malaysian street lookups)."}
      </p>
    </div>
  );
}
