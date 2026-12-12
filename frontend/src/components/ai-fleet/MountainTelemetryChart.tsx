"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";

export type TimeseriesGranularity = "10s" | "1m" | "1h" | "1d7" | "1d28" | "1w90";
export type TimeseriesMetric = "tokens" | "requests" | "errors" | "latency";

export interface TimeseriesPoint {
  label: string;
  start_iso: string;
  end_iso: string;
  requests: number;
  errors: number;
  error_503: number;
  error_504: number;
  error_429: number;
  tokens: number;
  prompt_tokens: number;
  candidate_tokens: number;
  avg_latency_ms: number;
}

export interface TimeseriesPeak {
  label: string;
  metric: TimeseriesMetric;
  value: number;
  errors: number;
  tokens: number;
  start_iso: string;
  end_iso: string;
  filter_status: string;
  badge_text: string;
}

export interface Summary60m {
  calls: number;
  success_calls: number;
  errors: number;
  error_503: number;
  error_504: number;
  error_429: number;
  other_errors: number;
  success_rate_pct: number;
  tokens: number;
  avg_latency_ms: number;
}

export interface CycleInfo {
  pt_date: string;
  local_now_myt: string;
  next_reset_pt: string;
  next_reset_myt: string;
  seconds_until_reset: number;
  cycle_reset_display: string;
}

export interface TimeseriesResponse {
  granularity: TimeseriesGranularity;
  current_cycle: CycleInfo;
  summary_60m: Summary60m;
  ceilings: Record<TimeseriesMetric, number>;
  points: TimeseriesPoint[];
  peaks: TimeseriesPeak[];
}

export interface SelectedTimeWindow {
  label: string;
  fromIso: string;
  toIso: string;
  status?: string;
}

const GRANULARITY_OPTIONS: Array<{ id: TimeseriesGranularity; label: string }> = [
  { id: "10s", label: "10s · Live" },
  { id: "1m", label: "1m · 1h" },
  { id: "1h", label: "1h · 24h" },
  { id: "1d7", label: "1d · 7d" },
  { id: "1d28", label: "1d · 28d" },
  { id: "1w90", label: "1w · 90d" },
];

const METRIC_OPTIONS: Array<{ id: TimeseriesMetric; label: string }> = [
  { id: "tokens", label: "Tokens" },
  { id: "requests", label: "Requests" },
  { id: "errors", label: "Errors" },
  { id: "latency", label: "Latency" },
];

function formatMetricValue(val: number, metric: TimeseriesMetric): string {
  if (metric === "tokens") {
    if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M`;
    if (val >= 1_000) return `${(val / 1_000).toFixed(1)}k`;
    return String(val);
  }
  if (metric === "latency") {
    return val >= 1000 ? `${(val / 1000).toFixed(1)}s` : `${val}ms`;
  }
  return val.toLocaleString();
}

export function MountainTelemetryChart({
  refreshNonce = 0,
  activeWindow,
  onSelectWindow,
  onClearWindow,
  onTelemetryLoaded,
}: {
  refreshNonce?: number;
  activeWindow: SelectedTimeWindow | null;
  onSelectWindow: (win: SelectedTimeWindow) => void;
  onClearWindow: () => void;
  onTelemetryLoaded?: (data: TimeseriesResponse) => void;
}) {
  const [granularity, setGranularity] = useState<TimeseriesGranularity>("1m");
  const [metric, setMetric] = useState<TimeseriesMetric>("tokens");
  const [data, setData] = useState<TimeseriesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const fetchSeries = useCallback(
    async (g: TimeseriesGranularity) => {
      setLoading(true);
      setError("");
      try {
        const res = await api<TimeseriesResponse>(`/settings/gemini/timeseries?granularity=${g}`);
        if (res) {
          setData(res);
          setHoveredIdx(null);
          onTelemetryLoaded?.(res);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load telemetry time-series.");
      } finally {
        setLoading(false);
      }
    },
    [onTelemetryLoaded]
  );

  useEffect(() => {
    fetchSeries(granularity);
    const timer = setInterval(() => {
      fetchSeries(granularity);
    }, granularity === "10s" ? 15_000 : 30_000);
    return () => clearInterval(timer);
  }, [granularity, refreshNonce, fetchSeries]);

  const points = useMemo(() => data?.points ?? [], [data?.points]);
  const ceiling = data?.ceilings?.[metric] ?? 1;

  const chartGeometry = useMemo(() => {
    const W = 960;
    const H = 250;
    const padL = 56;
    const padR = 20;
    const padT = 26;
    const padB = 30;
    const innerW = W - padL - padR;
    const innerH = H - padT - padB;

    const getVal = (p: TimeseriesPoint) => {
      if (metric === "tokens") return p.tokens;
      if (metric === "requests") return p.requests;
      if (metric === "errors") return p.errors;
      return p.avg_latency_ms;
    };

    const vals = points.map(getVal);
    const maxData = vals.length > 0 ? Math.max(...vals) : 0;
    const maxVal = Math.max(maxData, ceiling > 0 ? ceiling * 0.45 : 1, 1) * 1.18;
    const maxErr = points.length > 0 ? Math.max(...points.map((p) => p.errors), 1) : 1;

    const xFor = (i: number) =>
      padL + (points.length <= 1 ? innerW / 2 : (i / (points.length - 1)) * innerW);
    const yFor = (v: number) => padT + innerH - (v / maxVal) * innerH;

    const coords = points.map((p, i) => ({
      x: xFor(i),
      y: yFor(getVal(p)),
      val: getVal(p),
      point: p,
    }));

    const linePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    const areaPath =
      coords.length > 0
        ? `M ${coords[0].x.toFixed(1)},${(padT + innerH).toFixed(1)} L ${coords
            .map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`)
            .join(" L ")} L ${coords[coords.length - 1].x.toFixed(1)},${(padT + innerH).toFixed(1)} Z`
        : "";

    const gridLines = [0, 1, 2, 3, 4].map((g) => ({
      y: padT + (innerH * g) / 4,
      value: Math.round(maxVal * (1 - g / 4)),
    }));

    const ceilingY = ceiling > 0 && ceiling <= maxVal ? yFor(ceiling) : null;
    const step = Math.max(1, Math.ceil(points.length / 8));
    const sliceW = points.length > 1 ? innerW / (points.length - 1) : innerW;

    return {
      W,
      H,
      padL,
      padR,
      padT,
      padB,
      innerW,
      innerH,
      maxVal,
      maxErr,
      coords,
      linePoints,
      areaPath,
      gridLines,
      ceilingY,
      step,
      sliceW,
    };
  }, [points, metric, ceiling]);

  const hoveredCoord = hoveredIdx !== null ? chartGeometry.coords[hoveredIdx] ?? null : null;
  const strokeColor = metric === "errors" ? "var(--rl-red)" : "var(--rl-black)";
  const fillOpacity = metric === "errors" ? 0.1 : 0.07;

  return (
    <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)]">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-[var(--rl-border)]">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--rl-text-strong)]">
            Traffic &amp; Anomaly Profile
          </h2>
          <div className="flex items-center border border-[var(--rl-border)] rounded-[var(--rl-radius-sm)] p-0.5 text-xs">
            {METRIC_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setMetric(opt.id)}
                className={`px-2.5 py-0.5 rounded-[4px] font-medium transition-colors cursor-pointer ${
                  metric === opt.id
                    ? "bg-[var(--rl-black)] text-white"
                    : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center border border-[var(--rl-border)] rounded-[var(--rl-radius-sm)] p-0.5 text-xs font-mono tabular-nums overflow-x-auto max-w-full">
          {GRANULARITY_OPTIONS.map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setGranularity(opt.id)}
              className={`px-2 py-0.5 rounded-[4px] whitespace-nowrap transition-colors cursor-pointer ${
                granularity === opt.id
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Interactive Crosshair Readout Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-b border-[var(--rl-border)] bg-[var(--rl-bg)] text-xs">
        <div className="font-mono tabular-nums text-[var(--rl-text-strong)] flex flex-wrap items-center gap-3">
          {hoveredCoord ? (
            <>
              <span className="font-semibold">{hoveredCoord.point.label}</span>
              <span>{hoveredCoord.point.requests} req</span>
              <span>{formatMetricValue(hoveredCoord.point.tokens, "tokens")} tok</span>
              <span className={hoveredCoord.point.errors > 0 ? "text-[var(--rl-red)] font-semibold" : "text-[var(--rl-text-muted)]"}>
                {hoveredCoord.point.errors} err
              </span>
              <span className="text-[var(--rl-text-muted)]">
                {formatMetricValue(hoveredCoord.point.avg_latency_ms, "latency")} avg
              </span>
              <span className="underline text-[var(--rl-text-muted)]">Click to filter ledger →</span>
            </>
          ) : (
            <span className="font-sans text-[var(--rl-text-muted)]">
              Hover or click any point on the mountain to filter the ledger below
            </span>
          )}
        </div>

        <div className="flex items-center gap-4 text-xs text-[var(--rl-text-muted)] shrink-0">
          <span className="flex items-center gap-1.5">
            <span className="inline-block w-3 h-[2px] bg-[var(--rl-black)]" />
            Primary series
          </span>
          <span className="flex items-center gap-1.5">
            <span className="inline-block w-1.5 h-3 bg-[var(--rl-red)]" />
            Error burst
          </span>
          <span className="flex items-center gap-1.5">
            <span className="inline-block w-3 border-t border-dashed border-[var(--rl-text-muted)]" />
            Safe ceiling
          </span>
        </div>
      </div>

      {/* SVG Mountain Canvas (Zero Gradients) */}
      <div className="p-4">
        {error ? (
          <div className="mb-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)] px-3 py-2 text-xs text-[var(--rl-red)]">
            {error}
          </div>
        ) : null}

        <div className={`relative w-full overflow-x-auto transition-opacity ${loading && points.length > 0 ? "opacity-70" : "opacity-100"}`}>
          <svg
            className="w-full min-w-[560px] h-[250px] block select-none"
            viewBox={`0 0 ${chartGeometry.W} ${chartGeometry.H}`}
            preserveAspectRatio="none"
            onMouseLeave={() => setHoveredIdx(null)}
          >
            {/* Horizontal Hairlines & Y-Axis Ticks */}
            {chartGeometry.gridLines.map((gl, idx) => (
              <g key={idx}>
                <line
                  x1={chartGeometry.padL}
                  y1={gl.y}
                  x2={chartGeometry.W - chartGeometry.padR}
                  y2={gl.y}
                  stroke="var(--rl-border)"
                  strokeWidth={1}
                />
                <text
                  x={chartGeometry.padL - 8}
                  y={gl.y + 4}
                  textAnchor="end"
                  fill="var(--rl-text-muted)"
                  fontSize={12}
                  className="font-mono tabular-nums"
                >
                  {formatMetricValue(gl.value, metric)}
                </text>
              </g>
            ))}

            {/* Safe Ceiling Line */}
            {chartGeometry.ceilingY !== null && (
              <g>
                <line
                  x1={chartGeometry.padL}
                  y1={chartGeometry.ceilingY}
                  x2={chartGeometry.W - chartGeometry.padR}
                  y2={chartGeometry.ceilingY}
                  stroke="var(--rl-text-muted)"
                  strokeWidth={1}
                  strokeDasharray="4 4"
                  opacity={0.75}
                />
                <text
                  x={chartGeometry.W - chartGeometry.padR}
                  y={chartGeometry.ceilingY - 5}
                  textAnchor="end"
                  fill="var(--rl-text-muted)"
                  fontSize={12}
                  className="font-mono tabular-nums"
                >
                  Ceiling {formatMetricValue(ceiling, metric)}
                </text>
              </g>
            )}

            {/* Flat Solid Mountain Terrain + Sharp Ridge */}
            {chartGeometry.areaPath && (
              <>
                <path d={chartGeometry.areaPath} fill={strokeColor} fillOpacity={fillOpacity} />
                <polyline
                  points={chartGeometry.linePoints}
                  fill="none"
                  stroke={strokeColor}
                  strokeWidth={1.75}
                  strokeLinejoin="miter"
                />
              </>
            )}

            {/* Crimson Error Burst Stems (when viewing non-error metrics) */}
            {metric !== "errors" &&
              chartGeometry.coords.map((c, i) => {
                if (c.point.errors <= 0) return null;
                const h = Math.max(8, (c.point.errors / chartGeometry.maxErr) * (chartGeometry.innerH * 0.42));
                const baseY = chartGeometry.padT + chartGeometry.innerH;
                return (
                  <line
                    key={`err-${i}`}
                    x1={c.x}
                    y1={baseY}
                    x2={c.x}
                    y2={baseY - h}
                    stroke="var(--rl-red)"
                    strokeWidth={3}
                    opacity={0.85}
                  />
                );
              })}

            {/* Peak Callout Pins */}
            {(data?.peaks ?? []).map((pk, idx) => {
              const coord = chartGeometry.coords.find((c) => c.point.label === pk.label);
              if (!coord) return null;
              const isErrPeak = pk.metric === "errors";
              const pinColor = isErrPeak ? "var(--rl-red)" : "var(--rl-black)";
              const baseY = chartGeometry.padT + chartGeometry.innerH;
              const pinY =
                isErrPeak && metric !== "errors"
                  ? baseY - Math.max(12, (coord.point.errors / chartGeometry.maxErr) * (chartGeometry.innerH * 0.42))
                  : coord.y;
              const alignRight = coord.x > chartGeometry.W - 190;
              return (
                <g key={`pk-${idx}`}>
                  <circle
                    cx={coord.x}
                    cy={pinY}
                    r={3.5}
                    fill="var(--rl-surface)"
                    stroke={pinColor}
                    strokeWidth={1.75}
                  />
                  <text
                    x={alignRight ? coord.x - 8 : coord.x + 8}
                    y={Math.max(chartGeometry.padT + 12, pinY - 6)}
                    textAnchor={alignRight ? "end" : "start"}
                    fill={pinColor}
                    fontSize={12}
                    fontWeight={600}
                    className="font-mono tabular-nums"
                  >
                    {pk.badge_text}
                  </text>
                </g>
              );
            })}

            {/* X-Axis Labels */}
            {chartGeometry.coords.map((c, i) => {
              if (i % chartGeometry.step !== 0 && i !== chartGeometry.coords.length - 1) return null;
              return (
                <text
                  key={`xl-${i}`}
                  x={c.x}
                  y={chartGeometry.H - 8}
                  textAnchor="middle"
                  fill="var(--rl-text-muted)"
                  fontSize={12}
                  className="font-mono tabular-nums"
                >
                  {c.point.label}
                </text>
              );
            })}

            {/* Hover Crosshair */}
            {hoveredCoord && (
              <>
                <line
                  x1={hoveredCoord.x}
                  y1={chartGeometry.padT}
                  x2={hoveredCoord.x}
                  y2={chartGeometry.padT + chartGeometry.innerH}
                  stroke="var(--rl-black)"
                  strokeWidth={1}
                  strokeDasharray="2 2"
                  opacity={0.45}
                />
                <circle cx={hoveredCoord.x} cy={hoveredCoord.y} r={4} fill="var(--rl-black)" />
              </>
            )}

            {/* Hit Strips */}
            {chartGeometry.coords.map((c, i) => (
              <rect
                key={`hit-${i}`}
                x={Math.max(chartGeometry.padL, c.x - chartGeometry.sliceW / 2)}
                y={chartGeometry.padT}
                width={chartGeometry.sliceW}
                height={chartGeometry.innerH}
                fill="transparent"
                className="cursor-pointer"
                onMouseEnter={() => setHoveredIdx(i)}
                onClick={() =>
                  onSelectWindow({
                    label: c.point.label,
                    fromIso: c.point.start_iso,
                    toIso: c.point.end_iso,
                    status: c.point.errors > 0 ? "errors" : "all",
                  })
                }
              />
            ))}
          </svg>
        </div>

        {/* Detected Peaks Quick-Jump Strip */}
        <div className="mt-3 pt-3 border-t border-[var(--rl-border)] flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[var(--rl-text-muted)]">Detected peaks:</span>
            {!data?.peaks || data.peaks.length === 0 ? (
              <span className="font-mono text-[var(--rl-text-muted)]">No traffic spikes in this window</span>
            ) : (
              data.peaks.map((pk, idx) => {
                const isErr = pk.metric === "errors";
                return (
                  <button
                    key={idx}
                    type="button"
                    onClick={() =>
                      onSelectWindow({
                        label: pk.label,
                        fromIso: pk.start_iso,
                        toIso: pk.end_iso,
                        status: pk.filter_status,
                      })
                    }
                    className="font-mono tabular-nums px-2 py-1 border border-[var(--rl-border)] hover:border-[var(--rl-black)] rounded-[var(--rl-radius-sm)] cursor-pointer flex items-center gap-1.5 transition-colors"
                  >
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        isErr ? "bg-[var(--rl-red)]" : "bg-[var(--rl-black)] opacity-45"
                      }`}
                    />
                    <span>{pk.badge_text}</span>
                  </button>
                );
              })
            )}
          </div>

          {activeWindow ? (
            <span className="font-mono text-xs px-2 py-1 border border-[var(--rl-black)] rounded-[var(--rl-radius-sm)] flex items-center gap-2">
              <span>Window: {activeWindow.label}</span>
              <button
                type="button"
                onClick={onClearWindow}
                aria-label="Clear selected window"
                className="font-bold cursor-pointer hover:opacity-70"
              >
                ×
              </button>
            </span>
          ) : null}
        </div>
      </div>
    </div>
  );
}
