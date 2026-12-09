export type AppRole = "dev" | "admin" | "staff";

export function normalizeRole(role?: string | null): string {
  return String(role ?? "").trim().toLowerCase();
}

export function isDevRole(role?: string | null): boolean {
  return normalizeRole(role) === "dev";
}

export function isAdminOrDev(role?: string | null): boolean {
  const norm = normalizeRole(role);
  return norm === "dev" || norm === "admin";
}

export function formatRoleLabel(role?: string | null): string {
  const norm = normalizeRole(role);
  if (norm === "dev") return "Dev";
  if (norm === "admin") return "Admin";
  return "Staff";
}
