export interface NmCopilotThread {
  id: string;
  user_id: string;
  user_email?: string | null;
  title: string;
  linked_session_id?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface NmCopilotToolStep {
  step_id: string;
  status: "running" | "done" | "error";
  tool: string;
  label: string;
  elapsed_ms?: number;
}

export interface NmCopilotVerifiedLink {
  kind: string;
  label: string;
  href: string;
  download_href?: string;
  slot?: string;
  session_id?: string;
}

export interface NmCopilotArtifact {
  id: string;
  thread_id: string;
  message_id?: string | null;
  kind: string;
  filename: string;
  mime_type: string;
  row_count: number;
  size_bytes: number;
  download_url: string;
  preview_url: string;
  preview?: {
    columns?: string[];
    rows?: Array<Record<string, unknown>>;
    text_preview?: string;
    truncated?: boolean;
    paragraphs?: string[];
    entries?: Array<{ name: string; size: number }>;
    preview_url?: string;
  };
  created_at?: string | null;
}

export interface NmCopilotMessage {
  id: string;
  thread_id: string;
  role: "user" | "assistant";
  content_markdown: string;
  tool_trace?: NmCopilotToolStep[];
  verified_links?: NmCopilotVerifiedLink[];
  artifacts?: NmCopilotArtifact[];
  model_used?: string | null;
  total_tokens?: number;
  created_at?: string | null;
  isStreaming?: boolean;
}

export interface NmCopilotStatus {
  ai_ready: boolean;
  dedicated_non_motor_keys_count: number;
  active_lanes_count: number;
  total_rpd_remaining: number;
  barrels: Array<{
    lane_id: string;
    model: string;
    account_label: string;
    scope: string;
    rpm_remaining: number;
    rpm_limit: number;
    rpd_remaining: number;
    rpd_limit: number;
  }>;
}

export interface NmCopilotPageContext {
  pathname: string;
  session_id?: string | null;
  policy_no?: string | null;
}

export interface NmCopilotMemory {
  id: string;
  scope: string;
  category: string;
  title: string;
  content: string;
  updated_at?: string | null;
}

export interface NmCopilotSkill {
  id: string;
  slug: string;
  name: string;
  description: string;
  instructions_markdown: string;
  scope: string;
  updated_at?: string | null;
}
