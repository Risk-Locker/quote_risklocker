"use client";

import { useEffect, useState } from "react";
import {
  Plus,
  ArrowsClockwise,
  ArrowCounterClockwise,
  CheckCircle,
  Prohibit,
  Trash,
  PencilSimple,
  PaperPlaneTilt,
  GoogleLogo,
  EnvelopeSimple,
} from "@phosphor-icons/react";
import { SettingsNav } from "@/components/settings-nav";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Tooltip } from "@/components/ui/tooltip";
import { useToast } from "@/components/ui/toast";
import { EditUserIdentityDialog, type ManagedUser } from "@/components/settings/EditUserIdentityDialog";
import { useAuth, type PortalRole } from "@/lib/auth";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { formatMalaysiaDate } from "@/lib/date-format";

export default function SettingsUsersPage() {
  const { user: currentUser } = useAuth();
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [googleEmail, setGoogleEmail] = useState("");
  const [otpEmail, setOtpEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("staff");
  const [motorAccess, setMotorAccess] = useState<PortalRole>("staff");
  const [nonMotorAccess, setNonMotorAccess] = useState<PortalRole>("staff");
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [notifyingId, setNotifyingId] = useState<string | null>(null);
  const [targetUserToDelete, setTargetUserToDelete] = useState<ManagedUser | null>(null);
  const [targetUserToDisable, setTargetUserToDisable] = useState<ManagedUser | null>(null);
  const [targetUserToEdit, setTargetUserToEdit] = useState<ManagedUser | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [togglingStatusId, setTogglingStatusId] = useState<string | null>(null);
  const { toast } = useToast();

  async function load() {
    const result = await api<{ users?: ManagedUser[] }>("/users");
    setUsers(Array.isArray(result?.users) ? result.users : []);
  }

  useEffect(() => {
    load().catch((err) => setError(err instanceof Error ? err.message : "Could not load users."));
  }, []);

  async function createUser(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setCreating(true);
    try {
      await api("/users", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim() || undefined,
          email: email.trim(),
          google_email: googleEmail.trim() || undefined,
          otp_email: otpEmail.trim() || undefined,
          alert_email: otpEmail.trim() || undefined,
          password: password || undefined,
          role,
          portal_roles: {
            motor: motorAccess,
            non_motor: nonMotorAccess,
          },
        }),
      });
      setName("");
      setEmail("");
      setGoogleEmail("");
      setOtpEmail("");
      setPassword("");
      setRole("staff");
      setMotorAccess("staff");
      setNonMotorAccess("staff");
      toast("Staff identity created.", "success");
      await load();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setCreating(false);
    }
  }

  async function revokeSessions(userId: string) {
    try {
      await api(`/users/${userId}/sessions/revoke`, { method: "POST" });
      toast("Sessions revoked immediately.", "success");
      await load();
    } catch (err) {
      setError(apiErrorMessage(err));
    }
  }

  async function sendOnboarding(u: ManagedUser) {
    setNotifyingId(u.id);
    setError("");
    try {
      const res = await api<{ recipient: string }>(`/users/${u.id}/notify-onboarding`, { method: "POST" });
      toast(`Onboarding email sent to ${res.recipient}.`, "success");
      await load();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setNotifyingId(null);
    }
  }

  async function handleToggleUserStatus(u: ManagedUser, nextStatus: "active" | "inactive") {
    setTogglingStatusId(u.id);
    setError("");
    try {
      await api(`/users/${u.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
      toast(
        nextStatus === "inactive"
          ? `Disabled ${u.name || u.email}: all sessions & access blocked immediately.`
          : `Re-enabled ${u.name || u.email}.`,
        "success",
      );
      setTargetUserToDisable(null);
      await load();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setTogglingStatusId(null);
    }
  }

  async function handleDeleteUser() {
    if (!targetUserToDelete) return;
    setDeleting(true);
    try {
      await api(`/users/${targetUserToDelete.id}`, { method: "DELETE" });
      toast(`User ${targetUserToDelete.email} removed.`, "success");
      setTargetUserToDelete(null);
      await load();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setDeleting(false);
    }
  }

  const roleVariant = (r: string): "success" | "warning" | "info" => {
    if (r === "dev") return "warning";
    if (r === "admin") return "success";
    return "info";
  };

  const isDev = currentUser?.role === "dev";

  const getEditRestriction = (targetUser: ManagedUser): string | null => {
    if (!isDev && targetUser.role === "dev") {
      return "Protected: Administrators cannot modify Dev accounts";
    }
    return null;
  };

  const getDeleteRestriction = (targetUser: ManagedUser): string | null => {
    if (targetUser.id === currentUser?.id) {
      return "Cannot delete your own active account";
    }
    if (!isDev && targetUser.role === "dev") {
      return "Protected: Administrators cannot delete Dev accounts";
    }
    return null;
  };

  return (
    <AppShell>
      <section className="grid gap-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[30px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Users &amp; Auth Identities
            </h1>
            <p className="text-[14px] text-[var(--rl-text-muted)]">
              Assign staff Google OAuth allowlist accounts and separate Outlook OTP delivery emails.
            </p>
          </div>
          <Button variant="secondary" icon={<ArrowsClockwise size={16} weight="bold" />} onClick={() => void load()}>
            Refresh
          </Button>
        </div>
        <SettingsNav />

        {error ? (
          <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2.5 text-[13px] font-semibold text-[var(--rl-red)]">
            {error}
          </div>
        ) : null}

        <Card>
          <form className="grid gap-4 p-5" onSubmit={createUser}>
            <h2 className="text-lg font-bold text-[var(--rl-text-strong)]">Add Approved Staff Identity</h2>
            <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
              <div className="grid gap-1.5">
                <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Staff Name</label>
                <Input placeholder="e.g. Nina" value={name} onChange={(e) => setName(e.target.value)} />
              </div>
              <div className="grid gap-1.5">
                <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Account Email (ID)</label>
                <Input type="email" placeholder="nina@risklocker.com" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
              <div className="grid gap-1.5">
                <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Google Login Email</label>
                <Input type="email" placeholder="nina.rl@gmail.com" value={googleEmail} onChange={(e) => setGoogleEmail(e.target.value)} />
              </div>
              <div className="grid gap-1.5">
                <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Outlook OTP Email</label>
                <Input type="email" placeholder="nina@risklocker.com" value={otpEmail} onChange={(e) => setOtpEmail(e.target.value)} />
              </div>
              <div className="grid gap-1.5">
                <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Password (Optional)</label>
                <Input
                  type="password"
                  placeholder="Transition only"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  minLength={8}
                />
              </div>
              <div className="grid gap-1.5">
                <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Platform Role</label>
                <Select
                  value={role}
                  onChange={(e) => {
                    const next = e.target.value;
                    setRole(next);
                    const def: PortalRole = next === "dev" || next === "admin" ? "admin" : "staff";
                    setMotorAccess(def);
                    setNonMotorAccess(def);
                  }}
                >
                  <option value="staff">Staff</option>
                  <option value="admin">Admin</option>
                  {isDev && <option value="dev">Dev</option>}
                </Select>
              </div>
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="grid gap-1.5">
                <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Motor Portal</label>
                <Select value={motorAccess} onChange={(e) => setMotorAccess(e.target.value as PortalRole)}>
                  <option value="staff">Staff</option>
                  <option value="admin">Admin</option>
                  <option value="none">Hidden (No Access)</option>
                </Select>
              </div>
              <div className="grid gap-1.5">
                <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Non-Motor Portal</label>
                <Select value={nonMotorAccess} onChange={(e) => setNonMotorAccess(e.target.value as PortalRole)}>
                  <option value="staff">Staff</option>
                  <option value="admin">Admin</option>
                  <option value="none">Hidden (No Access)</option>
                </Select>
              </div>
            </div>
            <div>
              <Button type="submit" loading={creating} icon={<Plus size={16} weight="bold" />}>
                Add Staff Identity
              </Button>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[920px]">
                <thead>
                  <tr>
                    <th className="px-4 py-2.5 text-left text-[12px] font-semibold text-[var(--rl-text-muted)] uppercase tracking-wider">Staff</th>
                    <th className="px-4 py-2.5 text-left text-[12px] font-semibold text-[var(--rl-text-muted)] uppercase tracking-wider">Dual-Email Auth</th>
                    <th className="px-4 py-2.5 text-left text-[12px] font-semibold text-[var(--rl-text-muted)] uppercase tracking-wider">Role &amp; Portals</th>
                    <th className="px-4 py-2.5 text-left text-[12px] font-semibold text-[var(--rl-text-muted)] uppercase tracking-wider">Status &amp; Pin</th>
                    <th className="px-4 py-2.5 text-left text-[12px] font-semibold text-[var(--rl-text-muted)] uppercase tracking-wider">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => {
                    const restriction = getDeleteRestriction(u);
                    const canDelete = !restriction;
                    return (
                      <tr key={u.id} className="border-t border-[var(--rl-border)] align-top">
                        <td className="px-4 py-3 text-[13.5px]">
                          <div className="font-semibold text-[var(--rl-text-strong)]">
                            {u.name || <span className="text-[var(--rl-text-muted)] font-normal italic">No name</span>}
                          </div>
                          <div className="text-[12px] text-[var(--rl-text-muted)]">{u.email}</div>
                        </td>
                        <td className="px-4 py-3 text-[12.5px] space-y-1">
                          <div className="flex items-center gap-1.5 text-[var(--rl-text-strong)]">
                            <GoogleLogo size={13} weight="bold" className="text-[var(--rl-red)] shrink-0" />
                            <span>{u.google_email || <span className="text-[var(--rl-text-muted)] italic">Not set</span>}</span>
                          </div>
                          <div className="flex items-center gap-1.5 text-[var(--rl-text-muted)]">
                            <EnvelopeSimple size={13} weight="bold" className="shrink-0" />
                            <span>{u.otp_email || <span className="italic">Not set</span>}</span>
                          </div>
                        </td>
                        <td className="px-4 py-3 text-[13.5px]">
                          <div className="flex flex-col items-start gap-1.5">
                            <Badge variant={roleVariant(u.role)}>{u.role}</Badge>
                            <div className="flex flex-wrap gap-1">
                              {(() => {
                                const fallback: PortalRole =
                                  u.role === "dev" || u.role === "admin" ? "admin" : "staff";
                                const mRole = u.portal_roles?.motor ?? fallback;
                                const nmRole = u.portal_roles?.non_motor ?? fallback;
                                return (
                                  <>
                                    <span
                                      className={`rounded-[var(--rl-radius-sm)] px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                                        mRole === "none"
                                          ? "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] line-through"
                                          : "bg-[var(--rl-black)] text-white"
                                      }`}
                                    >
                                      Motor: {mRole === "none" ? "Hidden" : mRole}
                                    </span>
                                    <span
                                      className={`rounded-[var(--rl-radius-sm)] px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                                        nmRole === "none"
                                          ? "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] line-through"
                                          : "bg-[var(--rl-red)] text-white"
                                      }`}
                                    >
                                      Non-Motor: {nmRole === "none" ? "Hidden" : nmRole}
                                    </span>
                                  </>
                                );
                              })()}
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-3 text-[13px]">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant={u.status === "active" ? "success" : "default"}>{u.status}</Badge>
                            {u.google_sub_linked ? (
                              <Badge variant="info">OIDC Pinned</Badge>
                            ) : (
                              <Badge variant="warning">Unlinked</Badge>
                            )}
                            {u.is_online && (
                              <span className="flex items-center gap-1 text-[12px] font-medium text-[var(--rl-green)]">
                                <span className="w-2 h-2 rounded-full bg-[var(--rl-green)] animate-pulse" />
                                Online
                              </span>
                            )}
                          </div>
                          {u.auth_notified_at ? (
                            <p className="mt-1 text-[11px] text-[var(--rl-text-muted)]">
                              Notified {formatMalaysiaDate(u.auth_notified_at)}
                            </p>
                          ) : null}
                        </td>
                        <td className="px-4 py-3 text-[13px]">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {!getEditRestriction(u) ? (
                              <Button
                                type="button"
                                variant="secondary"
                                size="sm"
                                icon={<PencilSimple size={14} weight="bold" />}
                                onClick={() => setTargetUserToEdit(u)}
                              >
                                Edit
                              </Button>
                            ) : (
                              <Tooltip content={getEditRestriction(u)!}>
                                <span>
                                  <Button type="button" variant="ghost" size="sm" disabled icon={<PencilSimple size={14} weight="bold" />} className="opacity-40 cursor-not-allowed">
                                    Edit
                                  </Button>
                                </span>
                              </Tooltip>
                            )}
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              loading={notifyingId === u.id}
                              disabled={!u.google_email || !u.otp_email || Boolean(getEditRestriction(u))}
                              icon={<PaperPlaneTilt size={14} weight="bold" />}
                              onClick={() => void sendOnboarding(u)}
                            >
                              Notify
                            </Button>
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              icon={<ArrowCounterClockwise size={14} weight="bold" />}
                              onClick={() => void revokeSessions(u.id)}
                            >
                              Revoke
                            </Button>
                            {canDelete ? (
                              u.status === "active" ? (
                                <Button
                                  type="button"
                                  variant="secondary"
                                  size="sm"
                                  loading={togglingStatusId === u.id}
                                  icon={<Prohibit size={14} weight="bold" />}
                                  onClick={() => setTargetUserToDisable(u)}
                                >
                                  Disable
                                </Button>
                              ) : (
                                <Button
                                  type="button"
                                  variant="secondary"
                                  size="sm"
                                  loading={togglingStatusId === u.id}
                                  icon={<CheckCircle size={14} weight="bold" />}
                                  onClick={() => void handleToggleUserStatus(u, "active")}
                                >
                                  Enable
                                </Button>
                              )
                            ) : null}
                            {canDelete ? (
                              <Button
                                type="button"
                                variant="danger"
                                size="sm"
                                icon={<Trash size={14} weight="bold" />}
                                onClick={() => setTargetUserToDelete(u)}
                              >
                                Remove
                              </Button>
                            ) : (
                              <Tooltip content={restriction || "Protected"}>
                                <span>
                                  <Button type="button" variant="ghost" size="sm" disabled icon={<Trash size={14} weight="bold" />} className="opacity-40 cursor-not-allowed">
                                    Remove
                                  </Button>
                                </span>
                              </Tooltip>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </form>
        </Card>
      </section>

      <ConfirmDialog
        open={Boolean(targetUserToDisable)}
        onOpenChange={(open) => !open && setTargetUserToDisable(null)}
        title="Disable Staff Access"
        message={`Disable ${targetUserToDisable?.name || targetUserToDisable?.email}? This immediately blocks Google login, Outlook OTP, and active sessions while keeping historical quotations intact.`}
        confirmLabel="Disable User"
        loading={Boolean(togglingStatusId)}
        onConfirm={() => {
          if (targetUserToDisable) {
            void handleToggleUserStatus(targetUserToDisable, "inactive");
          }
        }}
      />

      <ConfirmDialog
        open={Boolean(targetUserToDelete)}
        onOpenChange={(open) => !open && setTargetUserToDelete(null)}
        title="Remove User"
        message={`Are you sure you want to remove ${targetUserToDelete?.email}? This will revoke active sessions and permanently delete the user.`}
        confirmLabel="Remove User"
        loading={deleting}
        onConfirm={handleDeleteUser}
      />

      <EditUserIdentityDialog
        user={targetUserToEdit}
        open={Boolean(targetUserToEdit)}
        onOpenChange={(open) => !open && setTargetUserToEdit(null)}
        onSave={load}
        isDev={isDev}
      />
    </AppShell>
  );
}
