"use client";

import { useState } from "react";
import { CheckCircle, Crosshair, MapPin, WarningCircle } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";

export type CapturedGeoLocation = {
  lat: number;
  lng: number;
  accuracy_m: number;
  captured_at: string;
};

export function LocationPermissionStep({
  required,
  geofenceLabel,
  value,
  onChange,
}: {
  required: boolean;
  geofenceLabel?: string | null;
  value: CapturedGeoLocation | null;
  onChange: (next: CapturedGeoLocation | null) => void;
}) {
  const [requesting, setRequesting] = useState(false);
  const [geoError, setGeoError] = useState("");

  function requestLocation() {
    setGeoError("");
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
      setGeoError("Your browser does not support Geolocation services.");
      return;
    }
    setRequesting(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setRequesting(false);
        onChange({
          lat: Number(pos.coords.latitude.toFixed(6)),
          lng: Number(pos.coords.longitude.toFixed(6)),
          accuracy_m: Number((pos.coords.accuracy || 0).toFixed(1)),
          captured_at: new Date().toISOString(),
        });
      },
      (err) => {
        setRequesting(false);
        onChange(null);
        if (err.code === err.PERMISSION_DENIED) {
          setGeoError(
            "Location permission was denied. Click the site settings/lock icon in your browser address bar, allow Location for this site, and click Try Again.",
          );
        } else if (err.code === err.TIMEOUT) {
          setGeoError("Location request timed out. Move near a window or retry with Wi-Fi enabled.");
        } else {
          setGeoError(err.message || "Unable to read live location. Please retry.");
        }
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    );
  }

  return (
    <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3.5 grid gap-2.5">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <MapPin size={17} weight="fill" className={value ? "text-emerald-600" : "text-[var(--rl-red)]"} />
          <span className="text-[13px] font-bold text-[var(--rl-text-strong)]">
            {required ? "Step 1: Live Location Verification (Required)" : "Optional Location Verification"}
          </span>
        </div>
        {value ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
            <CheckCircle size={12} weight="fill" />
            Verified (~{Math.round(value.accuracy_m)}m)
          </span>
        ) : null}
      </div>

      <p className="text-[12px] leading-relaxed text-[var(--rl-text-muted)]">
        Shared strictly for a few minutes during sign-in to confirm authorized RiskLocker staff access
        {geofenceLabel ? ` (${geofenceLabel})` : ""} and detect spoofed logins.
      </p>

      {geoError ? (
        <div className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2 text-[12px] font-medium text-[var(--rl-red)]">
          <WarningCircle size={15} weight="fill" className="shrink-0 mt-0.5" />
          <span>{geoError}</span>
        </div>
      ) : null}

      <div className="flex items-center gap-2">
        <Button
          type="button"
          size="sm"
          variant={value ? "secondary" : "primary"}
          loading={requesting}
          icon={<Crosshair size={14} weight="bold" />}
          onClick={requestLocation}
        >
          {value ? "Refresh Location" : "Allow & Share Live Location"}
        </Button>
        {value ? (
          <span className="text-[11px] font-mono text-[var(--rl-text-muted)]">
            {value.lat.toFixed(4)}, {value.lng.toFixed(4)}
          </span>
        ) : null}
      </div>
    </div>
  );
}
