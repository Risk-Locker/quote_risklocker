import { NextRequest, NextResponse } from "next/server";

const SESSION_COOKIE = process.env.SESSION_COOKIE_NAME || "risklocker_session";

function hasSessionCookie(request: NextRequest): boolean {
  return Boolean(
    request.cookies.get(`__Host-${SESSION_COOKIE}`)?.value ||
    request.cookies.get(SESSION_COOKIE)?.value
  );
}

export function middleware(request: NextRequest) {
  const { pathname, search, searchParams } = request.nextUrl;
  if (!hasSessionCookie(request)) {
    const host = request.headers.get("x-forwarded-host") || request.headers.get("host");
    const proto = request.headers.get("x-forwarded-proto") || (request.url.startsWith("https") ? "https" : "http");
    const origin = host ? `${proto}://${host}` : request.nextUrl.origin;
    const loginUrl = new URL(`/login?redirect=${encodeURIComponent(pathname + search)}`, origin);
    return NextResponse.redirect(loginUrl);
  }

  // Instant redirects for template builder sub-tabs
  if (pathname === "/builder" || pathname === "/builder/") {
    return NextResponse.redirect(new URL("/builder/templates/quotation-templates", request.url));
  }
  if (pathname === "/builder/templates" || pathname === "/builder/templates/") {
    const target = searchParams.get("tab") === "benefits"
      ? "/builder/templates/benefit-templates"
      : "/builder/templates/quotation-templates";
    return NextResponse.redirect(new URL(target, request.url));
  }
  if (pathname === "/builder/templates/benefits" || pathname === "/builder/templates/benefits/") {
    return NextResponse.redirect(new URL("/builder/templates/benefit-templates", request.url));
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    "/upload/:path*",
    "/sessions/:path*",
    "/builder/:path*",
    "/extraction/:path*",
    "/settings/:path*",
    "/admin/:path*",
    "/trash/:path*",
    "/clients/:path*",
    "/client-records/:path*",
    "/subagents/:path*",
    "/companies/:path*",
    "/inbox/:path*",
    "/comparison/:path*",
    "/ledger/:path*",
    "/insights/:path*",
    "/verification/:path*",
    "/ai-context/:path*",
    "/copilot/:path*",
    "/hub/:path*",
    "/non-motor/:path*",
  ],
};
