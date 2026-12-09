import type { Route } from "next";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { RestrictedGateView } from "@/components/auth/RestrictedGateView";

export default async function Home() {
  const cookieStore = await cookies();
  const baseName = process.env.SESSION_COOKIE_NAME || "risklocker_session";
  const hasSession = Boolean(
    cookieStore.get(`__Host-${baseName}`)?.value || cookieStore.get(baseName)?.value,
  );
  if (hasSession) {
    redirect("/hub" as Route);
  }
  return <RestrictedGateView />;
}
