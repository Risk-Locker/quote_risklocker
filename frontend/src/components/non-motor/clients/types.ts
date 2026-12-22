export interface NonMotorClientSummary {
  id: string;
  display_name: string;
  brn_or_nric: string | null;
  primary_contact_name: string | null;
  primary_contact_email: string | null;
  primary_contact_phone: string | null;
  notes: string;
  program_count: number;
  active_cycle_count: number;
  archived_cycle_count: number;
  total_active_sum_insured: string;
  total_active_due: string;
  earliest_active_expiry: string | null;
  classes: string[];
  insurers: string[];
  updated_at: string | null;
}

export interface NonMotorCycleSummary {
  id: string;
  title: string;
  policy_class: string | null;
  policy_no: string | null;
  existing_policy_no: string | null;
  renewal_quote_no: string | null;
  renewal_policy_no: string | null;
  insurer_name: string | null;
  risk_location_short: string | null;
  cycle_year: number | null;
  period_from: string | null;
  period_to: string | null;
  sum_insured: string | null;
  total_due: string | null;
  workflow_stage: string;
  status: string;
  is_historical_archive: boolean;
  archive_reason: string | null;
  final_locked: boolean;
  previous_session_id: string | null;
  mismatch_count: number;
  open_warnings_count: number;
  days_until_expiry: number | null;
  urgency: string;
  urgency_label: string;
}

export interface NonMotorPolicyProgram {
  id: string;
  program_name: string;
  class_slug: string | null;
  master_policy_no_norm: string | null;
  insurer_name: string | null;
  risk_location_short: string | null;
  is_active: boolean;
  cycles: NonMotorCycleSummary[];
}

export interface NonMotorClientPortfolio {
  client: NonMotorClientSummary;
  programs: NonMotorPolicyProgram[];
}
