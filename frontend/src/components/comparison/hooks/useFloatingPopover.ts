"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

interface FloatingPosition {
  top: number;
  left: number;
}

/**
 * Shared floating-popover positioning & outside-click hook for portal-rendered
 * inline editors inside horizontally scrollable bento containers.
 */
export function useFloatingPopover(open: boolean, onClose: () => void, widthPx = 288) {
  const triggerRef = useRef<HTMLDivElement>(null);
  const portalRef = useRef<HTMLDivElement>(null);
  const [coords, setCoords] = useState<FloatingPosition>({ top: 0, left: 0 });

  const updatePosition = useCallback(() => {
    const el = triggerRef.current;
    if (!el || typeof window === "undefined") return;
    const rect = el.getBoundingClientRect();
    const popH = portalRef.current?.offsetHeight || 260;
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    let left = rect.right - widthPx;
    if (left < 12) left = Math.max(12, rect.left);
    if (left + widthPx > vw - 12) left = Math.max(12, vw - widthPx - 12);

    let top = rect.bottom + 6;
    if (top + popH > vh - 12 && rect.top - popH - 6 > 12) {
      top = rect.top - popH - 6;
    } else if (top + popH > vh - 12) {
      top = Math.max(12, vh - popH - 12);
    }

    setCoords({ top, left });
  }, [widthPx]);

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
    const raf = requestAnimationFrame(updatePosition);
    return () => cancelAnimationFrame(raf);
  }, [open, updatePosition]);

  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      const inTrigger = triggerRef.current?.contains(target);
      const inPortal = portalRef.current?.contains(target);
      if (!inTrigger && !inPortal) {
        onClose();
      }
    };
    const handleReposition = () => updatePosition();
    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("scroll", handleReposition, true);
    window.addEventListener("resize", handleReposition);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("scroll", handleReposition, true);
      window.removeEventListener("resize", handleReposition);
    };
  }, [open, onClose, updatePosition]);

  return { triggerRef, portalRef, coords };
}
