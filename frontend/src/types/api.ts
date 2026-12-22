export type LanguageCode = 'en' | 'kn' | 'hi';

export type PageRoute =
  | 'landing'
  | 'login'
  | 'register'
  | 'dashboard'
  | 'reports'
  | 'upload'
  | 'verification'
  | 'explanation'
  | 'tracking'
  | 'privacy'
  | 'assistant'
  | 'profile';

export interface SystemHealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  database: {
    configured: boolean;
    connected: boolean;
    status: string;
    detail: string;
  };
  disclaimer: string;
}

export interface DatabaseDiagnosticsResponse {
  connection_status: string;
  dialect: string | null;
  database_name: string | null;
  runtime_role: string | null;
  bypass_rls: boolean | null;
  migration_version: string | null;
  table_count: number;
  tables: string[];
  operation_status: string;
  error: string | null;
}

export interface UserPublic {
  id: string;
  email: string;
  role: string;
  account_status: string;
  created_at: string;
}

export interface PatientProfile {
  id: string;
  user_id: string;
  full_name: string;
  date_of_birth: string | null;
  gender: string | null;
  preferred_language: LanguageCode;
  created_at: string;
  updated_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  user: UserPublic;
  profile: PatientProfile | null;
}

export interface AuthenticatedMeResponse {
  user: UserPublic;
  profile: PatientProfile;
}

export interface ReportSecureItem {
  id: string;
  patient_id: string;
  original_filename: string;
  file_checksum: string;
  mime_type: string;
  file_size: number;
  encryption_algorithm: string;
  processing_status: string;
  verification_status: string;
  report_category?: string;
  report_subtype?: string;
  classification_confidence?: number | null;
  classification_method?: string | null;
  classification_confirmed?: boolean;
  report_date_text?: string | null;
  uploaded_at: string;
  access_type: 'owner' | 'shared_consent';
}

export interface ReportListResponse {
  reports: ReportSecureItem[];
  shared_reports: ReportSecureItem[];
}

export interface ExtractedPagePreview {
  page_number: number;
  source_mode: string;
  text: string;
  confidence: number | null;
  low_quality_image: boolean;
  orientation_rotated_deg?: number;
  perspective_corrected?: boolean;
}

export interface ReportClassificationDTO {
  category: string;
  subtype: string;
  category_label: string;
  subtype_label: string;
  confidence: number;
  classification_method: string;
  needs_user_confirmation: boolean;
  ambiguity_reason?: string | null;
  evidence?: string[];
  alternatives?: Array<{ category: string; subtype: string; score: number; confidence: number; evidence?: string[] }>;
  ml_classifier_status?: string;
  patient_confirmed?: boolean;
}

export interface ExtractedMeasurementDTO {
  id: string;
  patient_id: string;
  report_id: string;
  test_name: string;
  numerical_value: number | null;
  original_value_text: string;
  unit: string | null;
  reference_min: number | null;
  reference_max: number | null;
  reference_range_text: string | null;
  measured_at: string | null;
  page_number: number | null;
  extraction_confidence: number | null;
  needs_manual_confirmation: boolean;
  patient_confirmed: boolean;
  confirmation_notes: string | null;
  created_at: string;
}

export interface ReportExtractionDetail {
  id: string;
  report_id: string;
  extraction_status: string;
  ocr_engine: string | null;
  page_count: number;
  average_confidence: number | null;
  error_message: string | null;
  extraction_timestamp: string;
  warnings: string[];
  pages: ExtractedPagePreview[];
  measurements_count: number;
  classification?: ReportClassificationDTO | null;
  structured_document?: {
    category: string;
    subtype: string;
    report_date_text?: string | null;
    facility_or_doctor?: string | null;
    sections: Record<string, unknown>;
    uncertain_fields?: string[];
    warnings?: string[];
    source_pages?: number[];
  } | null;
}

export interface ReportProcessResponse {
  report_id: string;
  processing_status: string;
  extraction: ReportExtractionDetail;
  measurements: ExtractedMeasurementDTO[];
}

export interface MeasurementCorrectionItem {
  measurement_id: string;
  test_name?: string;
  numerical_value?: number | null;
  original_value_text?: string;
  unit?: string;
  reference_min?: number | null;
  reference_max?: number | null;
  reference_range_text?: string;
  measured_at?: string | null;
  patient_confirmed: boolean;
  confirmation_notes?: string;
}

export interface VerificationEvidenceItem {
  id: string;
  verification_id: string;
  check_id: string;
  check_type: string;
  finding: string;
  supporting_evidence: string | null;
  severity: 'info' | 'warning' | 'high' | string;
  confidence: number | null;
  recommended_action: string | null;
  created_at: string;
}

export interface VerificationResultResponse {
  id: string;
  report_id: string;
  rule_version_id: string | null;
  verification_status:
    | 'NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS'
    | 'POSSIBLE_INCONSISTENCY'
    | 'DUPLICATE_DETECTED'
    | 'NEEDS_MANUAL_REVIEW'
    | 'VERIFIED_AGAINST_TRUSTED_SOURCE'
    | string;
  duplicate_detected: boolean;
  inconsistency_detected: boolean;
  modification_indicators: Record<string, unknown> | null;
  explanation: string | null;
  confidence: number | null;
  manual_review_status: string;
  manual_review_notes: string | null;
  reviewed_by_user_id: string | null;
  reviewed_at: string | null;
  created_at: string;
  evidence_items: VerificationEvidenceItem[];
}

export interface ModelStatusItem {
  model_name: string;
  model_type: string;
  model_version: string;
  dataset_version: string;
  dataset_source: string;
  dataset_license: string;
  status: string;
  status_reason: string | null;
  is_active: boolean;
  created_at: string;
}

export interface ModelStatusListResponse {
  sklearn_runtime_available: boolean;
  dataset_available: boolean;
  dataset_status_reason: string;
  models: ModelStatusItem[];
}

export interface ModelEvaluationItem {
  id: string;
  model_registry_id: string;
  evaluation_dataset_version: string;
  split_strategy: string;
  metrics_json: Record<string, unknown>;
  notes: string | null;
  evaluated_at: string;
}

export interface ParameterExplanationDTO {
  measurement_id: string;
  standard_name: string;
  english_name: string;
  localized_name: string;
  recorded_value_text: string;
  recorded_unit: string | null;
  printed_reference_range: string | null;
  test_date: string | null;
  range_status: string;
  is_uncertain_ocr: boolean;
  patient_confirmed: boolean;
  what_it_measures: string;
  parameter_meaning: string;
  recorded_value_explanation: string;
  reference_range_explanation: string;
  range_status_explanation: string;
  general_significance: string;
  single_abnormal_precaution: string;
  consultation_guidance: string;
  historical_context: string | null;
  translation_fallback_used: boolean;
}

export interface ReportExplanationResponse {
  explanation_record_id: string | null;
  report_id: string;
  patient_id: string;
  language: LanguageCode;
  explanation_version: string;
  knowledge_base_version: string;
  knowledge_base_sources: string[];
  generated_at: string;
  source_measurement_ids: string[];
  disclaimer: string;
  overall_overview: string;
  important_measurements: string[];
  values_outside_reference_range: string[];
  terminology_explanations: ParameterExplanationDTO[];
  possible_general_significance: string[];
  historical_changes_summary: string[];
  suggested_next_steps: string[];
  doctor_consultation_guidance: string;
  urgent_care_notice: string | null;
  translation_provider_used: string;
  translation_fallback_used: boolean;
  safety_check_passed: boolean;
  report_category?: string;
  report_subtype?: string;
  report_category_label?: string | null;
  report_subtype_label?: string | null;
  report_date_text?: string | null;
  structured_document?: {
    category: string;
    subtype: string;
    report_date_text?: string | null;
    facility_or_doctor?: string | null;
    sections: Record<string, unknown>;
    uncertain_fields?: string[];
    warnings?: string[];
  } | null;
  radiology_summary?: {
    report_type_label: string;
    investigation_name: string;
    report_date?: string | null;
    patient_name?: string | null;
    patient_id?: string | null;
    referring_clinician?: string | null;
    reporting_clinician?: string | null;
    clinical_indication?: string | null;
    technique?: string | null;
    findings_original?: string | null;
    findings_simple: string;
    impression_original?: string | null;
    impression_simple: string;
    important_observations: string[];
    recommendations?: string | null;
    follow_up_instruction?: string | null;
    follow_up_date?: string | null;
    terminology_glossary: Array<{ term: string; plain_meaning: string }>;
    overview: string;
    suggested_next_steps: string[];
  } | null;
  full_explanation?: {
    report_heading: string;
    report_date?: string | null;
    is_laboratory: boolean;
    section_titles: Record<string, string>;
    section_1_summary: string;
    section_2_symptoms_findings: {
      summary: string;
      items: Array<{ symptom: string; explanation: string }>;
    };
    section_3_lab_results: Array<{
      test_name: string;
      value: string;
      unit: string;
      reference_range: string;
      status: string;
      status_key: string;
      explanation: string;
    }>;
    section_3_not_mentioned: string;
    section_4_written_findings: {
      findings_simple: string;
      impression_simple: string;
      important_observations: string[];
      terminology_glossary: Array<{ term: string; plain_meaning: string }>;
    };
    section_5_treatment_recommendations: {
      treatment: string;
      lifestyle: string;
      recommendations: string;
      note: string;
    };
    section_6_followup: {
      instruction: string;
      explicit_date?: string | null;
      is_confirmed_appointment: boolean;
    };
    section_7_conclusion: string;
    simple_takeaway?: string;
  } | null;
  is_supported_medical_report?: boolean;
  document_status?: string;
  rejection_message?: string | null;
}

export interface MedicalKnowledgeParameterDTO {
  standard_name: string;
  abbreviations: string[];
  category: string;
  language: LanguageCode;
  localized_name: string;
  what_it_measures: string;
  meaning: string;
  general_interpretation: Record<string, string>;
  single_abnormal_note: string;
  precautions_and_consultation: string;
}

export interface MedicalKnowledgeListResponse {
  knowledge_base_version: string;
  last_reviewed: string;
  sources: string[];
  language: LanguageCode;
  disclaimer: string;
  parameters: MedicalKnowledgeParameterDTO[];
}

export interface LongitudinalPointDTO {
  measurement_id: string;
  report_id: string;
  report_filename: string;
  measured_at: string;
  date_label: string;
  date_source: string;
  canonical_parameter: string;
  original_test_name: string;
  value: number | null;
  unit: string | null;
  original_value: number | null;
  original_value_text: string;
  original_unit: string | null;
  reference_min: number | null;
  reference_max: number | null;
  reference_range_text: string | null;
  original_reference_min: number | null;
  original_reference_max: number | null;
  is_outside_reference_range: boolean | null;
  reference_status: string;
  patient_confirmed: boolean;
  needs_manual_confirmation: boolean;
  extraction_confidence: number | null;
  comparable: boolean;
  unit_compatibility_status: string;
  compatibility_note: string | null;
  included_in_trend: boolean;
  exclusion_reason: string | null;
  condition_key: string | null;
  condition_label: string | null;
  is_confirmed?: boolean;
  verification_status?: string;
}

export interface LongitudinalAlertDTO {
  alert_id: string;
  parameter: string;
  alert_type: string;
  severity: string;
  title: string;
  explanation: string;
  guidance: string;
  report_id: string | null;
  measured_at: string | null;
}

export interface ParameterLongitudinalSeriesDTO {
  parameter: string;
  canonical_unit: string | null;
  confirmed_readings_count: number;
  comparable_readings_count: number;
  excluded_unconfirmed_count: number;
  incompatible_readings_count: number;
  missing_historical_measurements: boolean;
  previous_value: number | null;
  previous_unit: string | null;
  previous_date: string | null;
  latest_confirmed_value: number | null;
  latest_unit: string | null;
  latest_date: string | null;
  absolute_change: number | null;
  percentage_change: number | null;
  direction: string;
  latest_reference_status: string;
  is_latest_outside_reference_range: boolean | null;
  latest_reference_min: number | null;
  latest_reference_max: number | null;
  latest_reference_range_text: string | null;
  min_value: number | null;
  max_value: number | null;
  mean_value: number | null;
  span_days: number | null;
  trend_note: string;
  clinical_change_assessment?: string;
  change_insight_text?: string;
  consultation_recommended?: boolean;
  consultation_urgency?: string;
  consultation_reason?: string | null;
  data_points: LongitudinalPointDTO[];
  excluded_unconfirmed_points: LongitudinalPointDTO[];
  alerts: LongitudinalAlertDTO[];
}

export interface ReportTimelineItemDTO {
  report_id: string;
  report_filename: string;
  report_category: string;
  report_subtype: string;
  condition_key: string | null;
  condition_label: string | null;
  date_label: string;
  date_source: string;
  measurements_count: number;
  confirmed_measurements_count: number;
  pending_measurements_count: number;
  findings_summary: string | null;
  recorded_parameters: string[];
}

export interface LongitudinalHealthHistoryResponse {
  patient_id: string;
  access_mode: string;
  disclaimer: string;
  total_reports_considered: number;
  confirmed_measurements_count: number;
  excluded_unconfirmed_count: number;
  filters?: {
    start_date: string | null;
    end_date: string | null;
    requested_parameters: string[] | null;
    include_unconfirmed: boolean;
    condition_key: string | null;
  };
  parameters: ParameterLongitudinalSeriesDTO[];
  alerts: LongitudinalAlertDTO[];
  report_timeline?: ReportTimelineItemDTO[];
}

export interface ParameterSummarySnapshotDTO {
  parameter: string;
  canonical_unit: string | null;
  confirmed_readings_count: number;
  excluded_unconfirmed_count: number;
  missing_historical_measurements: boolean;
  previous_value: number | null;
  latest_confirmed_value: number | null;
  absolute_change: number | null;
  percentage_change: number | null;
  direction: string;
  latest_date: string | null;
  latest_reference_status: string;
  is_latest_outside_reference_range: boolean | null;
  latest_reference_range_text: string | null;
  trend_note: string;
}

export interface LongitudinalHealthSummaryResponse {
  patient_id: string;
  access_mode: string;
  disclaimer: string;
  parameters_tracked_count: number;
  total_reports_considered: number;
  confirmed_measurements_count: number;
  excluded_unconfirmed_count: number;
  out_of_range_latest_count: number;
  alerts_count: number;
  snapshots: ParameterSummarySnapshotDTO[];
  alerts: LongitudinalAlertDTO[];
}

export interface RechartsTrendPointDTO {
  date: string;
  timestamp: string;
  value: number | null;
  unit: string | null;
  original_value: number | null;
  original_unit: string | null;
  reference_min: number | null;
  reference_max: number | null;
  reference_range_text: string | null;
  is_outside_reference_range: boolean | null;
  reference_status?: string;
  report_id: string;
  patient_confirmed: boolean;
  is_confirmed?: boolean;
  verification_status?: string;
  condition_key?: string | null;
  condition_label?: string | null;
}

export interface ParameterTrendGraphDTO {
  parameter: string;
  unit: string | null;
  confirmed_readings_count: number;
  excluded_unconfirmed_count: number;
  missing_historical_measurements: boolean;
  previous_value: number | null;
  latest_confirmed_value: number | null;
  absolute_change: number | null;
  percentage_change: number | null;
  direction: string;
  latest_reference_status: string;
  is_latest_outside_reference_range: boolean | null;
  trend_note: string;
  chart_points: RechartsTrendPointDTO[];
  alerts: LongitudinalAlertDTO[];
}

export interface LongitudinalTrendsResponse {
  patient_id: string;
  access_mode: string;
  disclaimer: string;
  total_reports_considered: number;
  confirmed_measurements_count: number;
  excluded_unconfirmed_count: number;
  trends: ParameterTrendGraphDTO[];
  alerts: LongitudinalAlertDTO[];
}

export interface PrivacyDashboardResponse {
  patient_id: string;
  generated_at: string;
  encryption_status: {
    algorithm: string;
    active_encrypted_reports_count: number;
    encrypted_extraction_blobs_count: number;
    encrypted_chat_messages_count: number;
    key_storage_policy: string;
    at_rest_storage_isolated: boolean;
  };
  rls_protection: {
    runtime_role: string | null;
    bypass_rls: boolean | null;
    rls_enforced: boolean;
    transaction_local_isolation: boolean;
  };
  storage_summary: {
    total_active_reports: number;
    soft_deleted_reports_count: number;
    total_measurements: number;
    confirmed_measurements_count: number;
    unconfirmed_measurements_count: number;
    verified_reports_count: number;
    active_health_conversations_count: number;
  };
  consent_summary: {
    active_granted_consents_count: number;
    revoked_or_expired_consents_count: number;
    shared_with_me_active_count: number;
    read_only_enforced: boolean;
  };
  audit_summary: {
    total_recorded_events: number;
    authorized_family_access_count: number;
    denied_security_events_count: number;
    last_login_at: string | null;
  };
  retention_and_deletion_policy: {
    report_deletion_behavior: string;
    audit_log_retention_note: string;
    limitations: string[];
  };
}

export interface PrivacyAuditEventDTO {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  outcome: string;
  timestamp: string;
  actor_relationship: 'self' | 'authorized_family' | 'external_or_unauthorized' | 'system_or_unknown' | string;
}

export interface PrivacyAccessHistoryResponse {
  patient_id: string;
  total_events: number;
  events: PrivacyAuditEventDTO[];
}

export interface PrivacySecurityEventsResponse {
  patient_id: string;
  total_security_events: number;
  denied_attempts_count: number;
  events: PrivacyAuditEventDTO[];
}

export interface PrivacyConsentDetailDTO {
  id: string;
  patient_id: string;
  authorized_user_id: string;
  authorized_user_email: string | null;
  purpose: string | null;
  relationship_label: string | null;
  access_scope: 'read_reports' | 'read_measurements' | 'full' | string;
  permitted_actions: string;
  target_report_id: string | null;
  granted_at: string;
  expires_at: string | null;
  revoked_at: string | null;
  family_access_status: string | null;
  is_active: boolean;
  status_label: 'active' | 'revoked' | 'expired' | string;
}

export interface PrivacyConsentListResponse {
  granted_by_me: PrivacyConsentDetailDTO[];
  shared_with_me: PrivacyConsentDetailDTO[];
}

export interface HealthAssistantMessageDTO {
  id: string;
  sender_role: 'user' | 'assistant' | string;
  content: string;
  language: LanguageCode;
  intent: string;
  detected_topic: string | null;
  is_emergency: boolean;
  used_personal_context: boolean;
  safety_check_passed: boolean;
  created_at: string;
}

export interface HealthAssistantChatResponse {
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
  language: LanguageCode;
  intent: string;
  detected_topic: string | null;
  is_emergency: boolean;
  safety_refusal: boolean;
  used_personal_context: boolean;
  personal_context_summary: string[];
  reply: string;
  disclaimer: string;
  kb_version: string;
  ai_provider_status: string;
  safety_check_passed: boolean;
}

export interface HealthConversationSummaryDTO {
  id: string;
  patient_id: string;
  language: LanguageCode;
  topic_label: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface HealthConversationDetailResponse {
  conversation: HealthConversationSummaryDTO;
  messages: HealthAssistantMessageDTO[];
}

export type ReminderType = 'doctor_follow_up' | 'appointment' | 'lab_recheck' | 'general_wellness';
export type ReminderStatus = 'scheduled' | 'needs_confirmation' | 'completed' | 'cancelled';

export interface ReminderDTO {
  id: string;
  patient_id: string;
  source_report_id?: string | null;
  title: string;
  description: string | null;
  reminder_type: ReminderType | string;
  scheduled_at: string;
  status: ReminderStatus | string;
  source_type?: 'manual' | 'ai_generated' | string;
  source_instruction?: string | null;
  related_test?: string | null;
  doctor_or_department?: string | null;
  extraction_confidence?: number | null;
  needs_confirmation?: boolean;
  display_status?: string;
}

export interface VoiceSentenceDTO {
  id: string;
  section: string;
  text: string;
}

export interface VoiceSummaryResponse {
  report_id: string;
  language: LanguageCode;
  speech_lang: string;
  disclaimer: string;
  summary_text: string;
  explanation_text: string;
  sentences: VoiceSentenceDTO[];
  explanation_sentences: VoiceSentenceDTO[];
  follow_up_reminders: ReminderDTO[];
  notification_message: string | null;
}

export interface ReportFollowUpSummaryResponse {
  report_id: string;
  notification_message: string | null;
  auto_reminders_created: number;
  auto_reminders_reconciled: number;
  reminders: ReminderDTO[];
}

export interface PatientGuideConditionOption {
  key: string;
  label: string;
  body_system: string;
  illustration_key: string;
}

export interface PatientGuideTestRow {
  test_name: string;
  patient_value: string;
  normal_range: string;
  status: 'normal' | 'borderline' | 'abnormal' | 'unknown' | string;
  status_label: string;
  explanation: string;
}

export interface PatientFriendlyGuideResponse {
  detected_condition_key: string | null;
  condition_label: string;
  is_confirmed_diagnosis: boolean;
  illustration_key: string;
  body_system: string;
  confidence_note: string;
  urgent_notice: string | null;
  disclaimer: string;
  section_1_condition: {
    title: string;
    body_system: string;
    simple_overview: string;
    how_it_affects_body: string;
    illustration_key: string;
  };
  section_2_symptoms: Array<{ symptom: string; explanation: string }>;
  section_3_test_results: PatientGuideTestRow[];
  section_4_treatment: string[];
  section_5_food_lifestyle: Array<{ category: string; tip: string }>;
  section_6_follow_up: string;
  section_7_outlook: string;
  section_8_final_message: string;
  knowledge_base_version: string;
  sources: string[];
}

