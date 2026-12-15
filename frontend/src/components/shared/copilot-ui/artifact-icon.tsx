"use client";

import {
  Code,
  FileArchive,
  FileDoc,
  FilePdf,
  FilePpt,
  FileText,
  FileXls,
  Image as ImageIcon,
  PresentationChart,
} from "@phosphor-icons/react";

export function artifactIcon(kind: string, size = 16) {
  switch ((kind || "").toLowerCase()) {
    case "xlsx":
    case "csv":
      return <FileXls size={size} weight="fill" />;
    case "docx":
      return <FileDoc size={size} weight="fill" />;
    case "pptx":
      return <FilePpt size={size} weight="fill" />;
    case "pdf":
      return <FilePdf size={size} weight="fill" />;
    case "zip":
      return <FileArchive size={size} weight="fill" />;
    case "png":
    case "svg":
      return <ImageIcon size={size} weight="fill" />;
    case "html":
      return <PresentationChart size={size} weight="fill" />;
    case "json":
      return <Code size={size} weight="bold" />;
    default:
      return <FileText size={size} weight="fill" />;
  }
}
