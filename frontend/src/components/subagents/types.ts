export type SubagentMode = "unassigned" | "subagent" | "individual" | "corporate";
export type SubagentScope = "company" | "vehicle" | "tenure" | "unassigned";

export interface SubagentItem {
  id: string;
  name: string;
  whatsapp_number: string | null;
  phone: string | null;
  email: string | null;
  agency_group: string | null;
  commission_rate: number;
  notes: string | null;
  is_active?: boolean;
  vehicles_count?: number;
  companies_count?: number;
  tenures_count?: number;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface SubagentAssignmentState {
  mode: SubagentMode;
  subagent_id: string | null;
  subagent_name: string | null;
  whatsapp_number?: string | null;
  scope?: SubagentScope;
  is_business_account?: boolean;
  company_id?: string | null;
  company_name?: string | null;
  company_vehicles_count?: number;
  company_subagent_mode?: SubagentMode;
  company_subagent_id?: string | null;
  company_subagent_name?: string | null;
  company_subagent_whatsapp?: string | null;
}

export interface CompanyFleetVehicle {
  id: string;
  vehicle_no: string;
  car_brand: string | null;
  car_model: string | null;
  vehicle_type: string | null;
  engine_cc: string | null;
  manufacture_year: number | null;
  is_commercial: boolean;
  latest_tenure_id: string | null;
  latest_expiry_month: string | null;
  latest_stage: string | null;
  subagent_mode: SubagentMode;
  subagent_id: string | null;
  subagent_name: string | null;
  subagent_whatsapp: string | null;
  has_term_override: boolean;
}

export interface CompanyFleetItem {
  id: string;
  name: string;
  id_number: string | null;
  phone: string | null;
  email: string | null;
  subagent_mode: SubagentMode;
  subagent_id: string | null;
  subagent_name: string | null;
  subagent_whatsapp: string | null;
  vehicles_count: number;
  commercial_vehicles_count: number;
  vehicles: CompanyFleetVehicle[];
}

export interface UnlinkedCommercialVehicle {
  id: string;
  vehicle_no: string;
  car_brand: string | null;
  car_model: string | null;
  vehicle_type: string | null;
  engine_cc: string | null;
  manufacture_year: number | null;
  current_customer_id: string | null;
  current_customer_name: string | null;
  latest_tenure_id: string | null;
  latest_expiry_month: string | null;
  subagent_mode: SubagentMode;
  subagent_id: string | null;
  subagent_name: string | null;
}

export function normalizeWhatsAppHref(raw?: string | null): string | null {
  const digits = (raw || "").replace(/[^0-9]/g, "");
  if (!digits) return null;
  return `https://wa.me/${digits}`;
}
