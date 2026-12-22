"use client";

import React, { useEffect, useRef } from "react";
import { usePathname } from "next/navigation";
import { ArrowsOutSimple, Robot } from "@phosphor-icons/react";
import { hasPortalAccess, useAuth } from "@/lib/auth";
import { useNonMotorCopilot } from "./NonMotorCopilotProvider";
import { NonMotorCopilotWorkspace } from "./NonMotorCopilotWorkspace";

export function GlobalNonMotorCopilot() {
  const pathname = usePathname() || "/";
  const { user } = useAuth();
  const {
    isOpen,
    setIsOpen,
    drawerMode,
    setDrawerMode,
    drawerWidth,
    setDrawerWidth,
    activeArtifact,
  } = useNonMotorCopilot();

  const draggingRef = useRef(false);

  useEffect(() => {
    function onMove(e: MouseEvent) {
      if (!draggingRef.current) return;
      setDrawerWidth(Math.max(380, Math.min(window.innerWidth - 80, window.innerWidth - e.clientX)));
    }
    function onUp() {
      if (draggingRef.current) {
        draggingRef.current = false;
        document.body.style.cursor = "";
      }
    }
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [setDrawerWidth]);

  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setIsOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, setIsOpen]);

  if (!user || !hasPortalAccess(user, "non_motor") || pathname === "/non-motor/copilot") {
    return null;
  }

  const hideSessionFab = pathname.startsWith("/non-motor/sessions/");
  const effectiveWidth = activeArtifact || drawerMode === "wide" ? Math.max(drawerWidth, 920) : drawerWidth;

  return (
    <>
      {!isOpen && !hideSessionFab && (
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          className="fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 h-11 px-3.5 rounded-[var(--rl-radius)] bg-[var(--rl-red)] text-white shadow-[var(--rl-shadow-lift)] hover:bg-[var(--rl-red-hover)] transition-colors border border-white/15 cursor-pointer"
          aria-label="Open Non-Motor AI Copilot"
          title="Open Non-Motor AI Copilot"
        >
          <Robot size={18} weight="fill" />
          <span className="text-xs font-bold whitespace-nowrap">Non-Motor AI</span>
        </button>
      )}

      {isOpen && drawerMode === "modal" && (
        <div
          className="fixed inset-0 z-50 bg-black/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) setDrawerMode("compact");
          }}
        >
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="Non-Motor AI Copilot"
            className="w-[92vw] max-w-[1400px] h-[90dvh] rounded-2xl bg-white shadow-2xl border border-[var(--rl-border)] overflow-hidden overscroll-contain"
          >
            <NonMotorCopilotWorkspace variant="sidecar" onCloseDrawer={() => setIsOpen(false)} />
          </aside>
        </div>
      )}

      {isOpen && drawerMode !== "modal" && (
        <aside
          role="dialog"
          aria-modal="true"
          aria-label="Non-Motor AI Copilot"
          style={{ width: `min(94vw, ${effectiveWidth}px)` }}
          className="fixed top-0 right-0 z-50 h-dvh bg-white shadow-2xl border-l border-[var(--rl-border)] flex flex-col overscroll-contain"
        >
          <div
            onMouseDown={() => {
              draggingRef.current = true;
              document.body.style.cursor = "col-resize";
            }}
            className="absolute left-0 top-0 bottom-0 w-1.5 cursor-col-resize bg-[#52525b]/70 hover:bg-black transition-colors z-20"
            title="Drag to resize"
          />
          <div className="absolute right-11 top-2.5 z-10">
            <button
              type="button"
              onClick={() => setDrawerMode("modal")}
              aria-label="Expand to full modal"
              title="Expand to full modal"
              className="p-1.5 rounded hover:bg-neutral-200 text-[var(--rl-text-muted)] cursor-pointer"
            >
              <ArrowsOutSimple size={14} weight="bold" />
            </button>
          </div>
          <NonMotorCopilotWorkspace variant="sidecar" onCloseDrawer={() => setIsOpen(false)} />
        </aside>
      )}
    </>
  );
}
