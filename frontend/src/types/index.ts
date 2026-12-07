export type UserRole = 'patient' | 'doctor' | 'admin';

export interface PatientProfile {
  date_of_birth: string;
  gender: string;
  blood_group: string;
  allergies: string;
  emergency_contact: string;
  address: string;
  medical_notes: string;
}

export interface DoctorProfile {
  department: string;
  specialization: string;
  license_number: string;
  experience_years: number;
  consultation_fee: number;
  available_days: string[];
  slot_start: string;
  slot_end: string;
  slot_duration_minutes: number;
  bio: string;
}

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  phone: string;
  is_active: boolean;
  created_at?: string;
  patient_profile?: PatientProfile;
  doctor_profile?: DoctorProfile;
}

export interface MedicalReport {
  id: number;
  title: string;
  report_type: string;
  file_name: string;
  rag_indexed: boolean;
  chroma_chunk_count: number;
  ai_summary: string;
  ai_key_findings: string[];
  uploaded_at: string;
}

export interface SymptomAssessment {
  id: number;
  patient_id?: number;
  patient_name?: string;
  symptoms: string;
  severity: string;
  duration: string;
  suggested_department: string;
  confirmed_department?: string | null;
  confidence_score: number;
  rationale: string;
  staff_confirmation_status: string;
  available_doctors?: Array<{
    doctor_id: number;
    doctor_name: string;
    department: string;
    specialization: string;
    hours: string;
  }>;
  created_at: string;
}

export interface Appointment {
  id: number;
  patient_id?: number;
  patient_name: string;
  patient_email?: string;
  doctor_id?: number;
  doctor_name: string;
  department: string;
  appointment_date: string;
  time_slot: string;
  reason: string;
  status: string;
  reminder_sent: boolean;
  follow_up_sent?: boolean;
  notes?: string;
}

export interface PrescriptionItem {
  medicine: string;
  dosage: string;
  frequency: string;
  duration: string;
  instructions?: string;
}

export interface ConsultationRecord {
  id: number;
  appointment_id?: number | null;
  doctor_name: string;
  clinical_notes: string;
  prescription_items: PrescriptionItem[];
  follow_up_instructions: string;
  follow_up_date?: string | null;
  follow_up_email_sent?: boolean;
  created_at: string;
}

export interface Bill {
  id: number;
  patient_id?: number;
  patient_name?: string;
  description: string;
  items: Array<{ label: string; amount: number }>;
  total_amount: number;
  status: string;
  issued_at: string;
  paid_at?: string | null;
}

export interface AgentRun {
  id: number;
  workflow_name: string;
  trigger_type: string;
  status: string;
  llm_mode: string;
  plan_steps: string[];
  delegation_trace: Array<{ from: string; to: string; task: string; status: string }>;
  tool_calls: Array<Record<string, unknown>>;
  reflection_notes: string;
  final_output: string;
  hitl_required: boolean;
  duration_ms: number;
  created_at: string;
}

export interface HITLApproval {
  id: number;
  agent_run_id?: number | null;
  action_type: string;
  entity_type: string;
  entity_id?: number | null;
  title: string;
  summary: string;
  proposed_payload: Record<string, unknown>;
  risk_level: string;
  status: string;
  review_notes: string;
  created_at: string;
  reviewed_at?: string | null;
}

export interface AgentMemory {
  id: number;
  agent_name: string;
  memory_key: string;
  scope: string;
  patient_id?: number | null;
  content: string;
  importance: number;
  updated_at?: string | null;
}
