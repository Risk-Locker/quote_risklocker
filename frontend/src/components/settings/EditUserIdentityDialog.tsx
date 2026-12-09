"use client";

import { useEffect, useState } from "react";
import { EnvelopeSimple, GoogleLogo, Key, PaperPlaneTilt } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import type { PortalRole, PortalRolesMap } from "@/lib/auth";

export type ManagedUser = {
  id: string;
  name?: string | null;
  email: string;
  role: string;
  status: string;
  portal_roles?: PortalRolesMap;
  accessible_portals?: string[];
  is_online?: boolean;
  google_email?: string | null;
  otp_email?: string | null;
  alert_email?: string | null;
  google_sub_linked?: boolean;
  google_linked_at?: string | null;
  auth_notified_at?: string | null;
};

export function EditUserIdentityDialog({
  user,
  open,
  onOpenChange,
  onSave,
  isDev,
}: {
  user: ManagedUser | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSave: () => Promise<void> | void;
  isDev: boolean;
}) {
  const [name, setName] = useState("");
  const [role, setRole] = useState("staff");
  const [motorAccess, setMotorAccess] = useState<PortalRole>("staff");
  const [nonMotorAccess, setNonMotorAccess] = useState<PortalRole>("staff");
  const [status, setStatus] = useState("active");
  const [googleEmail, setGoogleEmail] = useState("");
  const [otpEmail, setOtpEmail] = useState("");
  const [alertEmail, setAlertEmail] = useState("");
  const [resetGoogleSub, setResetGoogleSub] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [notifying, setNotifying] = useState(false);
  const { toast } = useToast();

  useEffect(() => {
    if (user && open) {
      const fallbackRole: PortalRole =
        user.role === "dev" || user.role === "admin" ? "admin" : "staff";
      setName(user.name || "");
      setRole(user.role);
      setMotorAccess(user.portal_roles?.motor ?? fallbackRole);
      setNonMotorAccess(user.portal_roles?.non_motor ?? fallbackRole);
      setStatus(user.status);
      setGoogleEmail(user.google_email || "");
      setOtpEmail(user.otp_email || "");
      setAlertEmail(user.alert_email || "");
      setResetGoogleSub(false);
      setPassword("");
      setError("");
    }
  }, [user, open]);

  const readOnlyRole = !isDev && user?.role === "dev";
  const hasUnsavedIdentityChanges =
    Boolean(user) &&
    (googleEmail.trim().toLowerCase() !== (user?.google_email || "").toLowerCase() ||
      otpEmail.trim().toLowerCase() !== (user?.otp_email || "").toLowerCase());

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!user) return;
    setSaving(true);
    setError("");
    try {
      const payload: Record<string, unknown> = {
        role,
        status,
        portal_roles: {
          motor: motorAccess,
          non_motor: nonMotorAccess,
        },
        google_email: googleEmail.trim(),
        otp_email: otpEmail.trim(),
        alert_email: alertEmail.trim() || otpEmail.trim(),
        reset_google_sub: resetGoogleSub,
      };
      if (name.trim() !== (user.name || "")) {
        payload.name = name.trim() || null;
      }
      if (password) {
        payload.password = password;
      }

      await api(`/users/${user.id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      toast("Staff identity and security credentials updated.", "success");
      await onSave();
      onOpenChange(false);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleNotifyOnboarding() {
    if (!user) return;
    if (hasUnsavedIdentityChanges) {
      setError("Save your Google Email and Outlook OTP Email changes first before sending onboarding notification.");
      return;
    }
    setNotifying(true);
    setError("");
    try {
      const res = await api<{ notified: boolean; recipient: string }>(`/users/${user.id}/notify-onboarding`, {
        method: "POST",
      });
      toast(`Onboarding email sent to ${res.recipient}.`, "success");
      await onSave();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setNotifying(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Configure Staff Identity: ${user?.name || user?.email || ""}`}
      description="Assign the Google account used for SSO login and the Outlook email that receives 8-digit OTP & alerts."
    >
      <form onSubmit={handleSubmit} className="grid gap-4 mt-2">
        {error ? (
          <div className="text-[13px] text-[var(--rl-red)] font-medium bg-[var(--rl-red-light)] px-3 py-2 rounded-[var(--rl-radius-sm)]">
            {error}
          </div>
        ) : null}

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="grid gap-1.5">
            <label className="text-[13px] font-semibold text-[var(--rl-text-strong)]">Staff Name</label>
            <Input placeholder="e.g. Sadik or Nina" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <label className="text-[13px] font-semibold text-[var(--rl-text-strong)]">Platform Role</label>
            <Select value={role} onChange={(e) => setRole(e.target.value)} disabled={readOnlyRole}>
              <option value="staff">Staff</option>
              <option value="admin">Admin</option>
              {(isDev || role === "dev") && <option value="dev">Dev</option>}
            </Select>
          </div>
        </div>

        <div className="grid gap-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Portal Access Permissions
            </span>
            <span className="text-[11px] text-[var(--rl-text-muted)]">
              Hidden portals cannot be opened or queried
            </span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="grid gap-1">
              <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Motor Portal</label>
              <Select
                value={motorAccess}
                onChange={(e) => setMotorAccess(e.target.value as PortalRole)}
                disabled={readOnlyRole}
              >
                <option value="admin">Admin (Full Motor)</option>
                <option value="staff">Staff (Motor Ops)</option>
                <option value="none">Hidden (No Access)</option>
              </Select>
            </div>
            <div className="grid gap-1">
              <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Non-Motor Portal</label>
              <Select
                value={nonMotorAccess}
                onChange={(e) => setNonMotorAccess(e.target.value as PortalRole)}
                disabled={readOnlyRole}
              >
                <option value="admin">Admin (Full Non-Motor)</option>
                <option value="staff">Staff (Non-Motor Ops)</option>
                <option value="none">Hidden (No Access)</option>
              </Select>
            </div>
          </div>
        </div>

        <div className="grid gap-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12.5px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Dual-Email Auth Mapping
            </span>
            {user?.google_sub_linked ? (
              <Badge variant="success">Google Subject Pinned</Badge>
            ) : (
              <Badge variant="warning">Awaiting First Google Sign-In</Badge>
            )}
          </div>

          <label className="grid gap-1">
            <span className="flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              <GoogleLogo size={14} weight="bold" />
              Google Sign-In Email (OAuth Allowlist)
            </span>
            <Input
              type="email"
              placeholder="staff.login@gmail.com"
              value={googleEmail}
              onChange={(e) => setGoogleEmail(e.target.value)}
            />
          </label>

          <label className="grid gap-1">
            <span className="flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              <EnvelopeSimple size={14} weight="bold" />
              Outlook OTP Delivery Email (8-Digit Code)
            </span>
            <Input
              type="email"
              placeholder="staff@risklocker.com"
              value={otpEmail}
              onChange={(e) => setOtpEmail(e.target.value)}
            />
          </label>

          <label className="grid gap-1">
            <span className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Security Alert Email (Optional Override)
            </span>
            <Input
              type="email"
              placeholder="Defaults to Outlook OTP email"
              value={alertEmail}
              onChange={(e) => setAlertEmail(e.target.value)}
            />
          </label>

          {user?.google_sub_linked ? (
            <label className="flex items-center gap-2 pt-1 text-[12.5px] font-medium text-[var(--rl-text-strong)] cursor-pointer">
              <input
                type="checkbox"
                checked={resetGoogleSub}
                onChange={(e) => setResetGoogleSub(e.target.checked)}
                className="h-4 w-4 rounded border-[var(--rl-border)]"
              />
              <span>Reset pinned Google account ID (re-bind on next sign-in &amp; revoke sessions)</span>
            </label>
          ) : null}
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="grid gap-1.5">
            <label className="text-[13px] font-semibold text-[var(--rl-text-strong)]">Account Status</label>
            <Select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </Select>
          </div>
          <div className="grid gap-1.5">
            <label className="flex items-center gap-1.5 text-[13px] font-semibold text-[var(--rl-text-strong)]">
              <Key size={13} weight="bold" />
              Transition Password (Optional)
            </label>
            <Input
              type="password"
              placeholder="Leave blank to keep unchanged"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={8}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--rl-border)]">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={notifying}
            disabled={!user?.google_email || !user?.otp_email}
            icon={<PaperPlaneTilt size={14} weight="bold" />}
            onClick={handleNotifyOnboarding}
          >
            Send Onboarding Notification
          </Button>
          <div className="flex items-center gap-2">
            <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={saving}>
              Save Identity
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
