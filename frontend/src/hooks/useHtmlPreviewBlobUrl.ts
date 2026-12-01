"use client";

import { useEffect, useState } from "react";

/**
 * Converts a generated HTML string into a transient same-browser Blob URL and
 * automatically revokes stale object URLs on change or unmount.
 */
export function useHtmlPreviewBlobUrl(html: string | null | undefined): string {
  const [blobUrl, setBlobUrl] = useState<string>("");

  useEffect(() => {
    if (!html) {
      setBlobUrl("");
      return;
    }
    const blob = new Blob([html], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    setBlobUrl(url);
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [html]);

  return blobUrl;
}
