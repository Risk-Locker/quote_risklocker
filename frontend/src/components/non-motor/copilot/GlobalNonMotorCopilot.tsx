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

  if (!user || !hasPortalAccess(user, "non_motor") || pathname === "/non-motor/copilot") {
    return null;
  }

  const effectiveWidth = activeArtifact || drawerMode === "wide" ? Math.max(drawerWidth, 920) : drawerWidth;

  return (
    <>
      {!isOpen && (
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          className="group fixed bottom-6 right-6 z-40 flex items-center h-14 w-14 hover:w-44 rounded-full bg-[var(--rl-red)] text-white shadow-2xl transition-all duration-300 ease-out border border-white/15 overflow-hidden cursor-pointer justify-center hover:justify-start hover:px-3.5"
          aria-label="Open Non-Motor AI Copilot"
          title="Open Non-Motor AI Copilot"
        >
          <div className="w-8 h-8 rounded-full bg-white/15 flex items-center justify-center shrink-0">
            <Robot size={20} weight="fill" />
          </div>
          <span className="max-w-0 overflow-hidden group-hover:max-w-xs transition-all duration-300 whitespace-nowrap text-xs font-bold pl-0 group-hover:pl-2.5 opacity-0 group-hover:opacity-100">
            Non-Motor AI
          </span>
        </button>
      )}

      {isOpen && drawerMode === "modal" && (
        <div
          className="fixed inset-0 z-50 bg-black/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) setDrawerMode("compact");
          }}
        >
          <aside className="w-[92vw] max-w-[1400px] h-[90vh] rounded-2xl bg-white shadow-2xl border border-[var(--rl-border)] overflow-hidden">
            <NonMotorCopilotWorkspace variant="sidecar" onCloseDrawer={() => setIsOpen(false)} />
          </aside>
        </div>
      )}

      {isOpen && drawerMode !== "modal" && (
        <aside
          style={{ width: `min(94vw, ${effectiveWidth}px)` }}
          className="fixed top-0 right-0 z-50 h-screen bg-white shadow-2xl border-l border-[var(--rl-border)] flex flex-col"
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
