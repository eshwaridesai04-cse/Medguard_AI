import {
  AuthenticatedMeResponse,
  AuthTokenResponse,
  DatabaseDiagnosticsResponse,
  ExtractedMeasurementDTO,
  HealthAssistantChatResponse,
  HealthConversationDetailResponse,
  HealthConversationSummaryDTO,
  LanguageCode,
  LongitudinalHealthHistoryResponse,
  LongitudinalHealthSummaryResponse,
  LongitudinalTrendsResponse,
  MeasurementCorrectionItem,
  MedicalKnowledgeListResponse,
  MedicalKnowledgeParameterDTO,
  ModelEvaluationItem,
  ModelStatusListResponse,
  PatientFriendlyGuideResponse,
  PatientGuideConditionOption,
  PrivacyAccessHistoryResponse,
  PrivacyConsentDetailDTO,
  PrivacyConsentListResponse,
  PrivacyDashboardResponse,
  PrivacySecurityEventsResponse,
  ReminderDTO,
  ReminderStatus,
  ReminderType,
  ReportExplanationResponse,
  ReportFollowUpSummaryResponse,
  ReportExtractionDetail,
  ReportListResponse,
  ReportProcessResponse,
  ReportSecureItem,
  SystemHealthResponse,
  VerificationEvidenceItem,
  VerificationResultResponse,
  VoiceSummaryResponse,
} from '../types/api';

const TOKEN_KEY = 'medguard_jwt_token';

let unauthorizedHandler: (() => void) | null = null;

export function registerUnauthorizedHandler(cb: (() => void) | null): void {
  unauthorizedHandler = cb;
}

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem(TOKEN_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_KEY);
    }
  } catch {
    // Ignore storage unavailability
  }
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  let res: Response;
  try {
    res = await fetch(path, { ...options, headers });
  } catch {
    throw new ApiError('Unable to reach MedGuard AI backend server. Ensure FastAPI is running on port 8000.', 0);
  }

  if (!res.ok) {
    let detail = '';
    try {
      const errBody = await res.json();
      if (typeof errBody?.detail === 'string') {
        detail = errBody.detail;
      } else if (Array.isArray(errBody?.detail)) {
        detail = errBody.detail
          .map((d: { msg?: string }) => (d?.msg ? d.msg.replace(/^Value error,\s*/i, '') : JSON.stringify(d)))
          .join('; ');
      }
    } catch {
      // Non-JSON or empty body (e.g., proxy unreachable error)
    }
    if (!detail) {
      if (res.status === 502 || res.status === 503 || res.status === 504) {
        detail = 'Unable to reach MedGuard AI backend server. Ensure FastAPI is running on port 8000.';
      } else if (res.status >= 500) {
        detail = 'Unexpected server error occurred (HTTP 500). Ensure FastAPI and PostgreSQL are running and try again.';
      } else {
        detail = `Request failed (${res.status})`;
      }
    }
    if (res.status === 401 && unauthorizedHandler && token) {
      unauthorizedHandler();
    }
    throw new ApiError(detail, res.status);
  }

  return res.json() as Promise<T>;
}

export const api = {
  // System & DB Diagnostics
  getHealth: () => request<SystemHealthResponse>('/health'),
  getDbDiagnostics: () => request<DatabaseDiagnosticsResponse>('/api/db/health'),

  // Authentication & Patient Profile
  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    date_of_birth?: string | null;
    preferred_language: LanguageCode;
  }) =>
    request<AuthTokenResponse>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<AuthTokenResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  me: () => request<AuthenticatedMeResponse>('/api/auth/me'),

  updateMe: (payload: {
    full_name?: string;
    date_of_birth?: string | null;
    gender?: string | null;
    preferred_language?: LanguageCode;
  }) =>
    request<AuthenticatedMeResponse>('/api/auth/me', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  logout: () => request<{ logged_out: boolean; detail: string }>('/api/auth/logout', { method: 'POST' }),

  // Encrypted Medical Reports
  listReports: () => request<ReportListResponse>('/api/reports/'),

  getReport: (reportId: string) => request<ReportSecureItem>(`/api/reports/${reportId}`),

  uploadReportWithProgress: (file: File, onProgress?: (pct: number) => void): Promise<ReportSecureItem> => {
    return new Promise((resolve, reject) => {
      const token = getStoredToken();
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/reports/upload');
      if (token) {
        xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      }
      xhr.upload.onprogress = (evt) => {
        if (evt.lengthComputable && onProgress) {
          onProgress(Math.round((evt.loaded / evt.total) * 100));
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText) as ReportSecureItem);
          } catch {
            reject(new ApiError('Invalid JSON response from upload endpoint.', xhr.status));
          }
        } else {
          let detail = `Upload failed (${xhr.status})`;
          try {
            const parsed = JSON.parse(xhr.responseText);
            if (typeof parsed?.detail === 'string') detail = parsed.detail;
          } catch {
            // ignore
          }
          reject(new ApiError(detail, xhr.status));
        }
      };
      xhr.onerror = () => reject(new ApiError('Network error during encrypted report upload.', 0));
      const form = new FormData();
      form.append('file', file);
      xhr.send(form);
    });
  },

  downloadReportBlob: async (reportId: string): Promise<{ blob: Blob; contentType: string }> => {
    const token = getStoredToken();
    const res = await fetch(`/api/reports/${reportId}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      let detail = `Download failed (${res.status})`;
      try {
        const j = await res.json();
        if (j?.detail) detail = String(j.detail);
      } catch {
        // ignore
      }
      throw new ApiError(detail, res.status);
    }
    return {
      blob: await res.blob(),
      contentType: res.headers.get('content-type') || 'application/octet-stream',
    };
  },

  deleteReport: (reportId: string) =>
    request<{ deleted: boolean; report_id: string; detail: string }>(`/api/reports/${reportId}`, {
      method: 'DELETE',
    }),

  // OCR & Structured Medical Parameter Extraction
  processReportOcr: (reportId: string) =>
    request<ReportProcessResponse>(`/api/reports/${reportId}/process`, { method: 'POST' }),

  getReportExtraction: (reportId: string) =>
    request<ReportExtractionDetail>(`/api/reports/${reportId}/extraction`),

  updateReportClassification: (reportId: string, payload: { category: string; subtype?: string | null }) =>
    request<ReportExtractionDetail>(`/api/reports/${reportId}/classification`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getReportMeasurements: (reportId: string) =>
    request<ExtractedMeasurementDTO[]>(`/api/reports/${reportId}/measurements`),

  confirmExtractions: (reportId: string, confirmations: MeasurementCorrectionItem[]) =>
    request<{ report_id: string; updated_count: number; measurements: ExtractedMeasurementDTO[] }>(
      `/api/reports/${reportId}/confirm-extractions`,
      {
        method: 'POST',
        body: JSON.stringify({ confirmations }),
      },
    ),

  // Report Verification & ML Transparency
  verifyReport: (
    reportId: string,
    payload?: { trusted_reference_checksum?: string | null; trusted_source_name?: string | null },
  ) =>
    request<VerificationResultResponse>(`/api/reports/${reportId}/verify`, {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    }),

  getReportVerification: (reportId: string) =>
    request<VerificationResultResponse>(`/api/reports/${reportId}/verification`),

  getVerificationEvidence: (reportId: string) =>
    request<VerificationEvidenceItem[]>(`/api/reports/${reportId}/verification/evidence`),

  submitManualReview: (
    reportId: string,
    payload: { review_decision: 'confirmed_valid' | 'flagged_issue' | 'needs_reupload'; notes: string },
  ) =>
    request<VerificationResultResponse>(`/api/reports/${reportId}/verification/manual-review`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getModelsStatus: () => request<ModelStatusListResponse>('/api/models/status'),

  getModelsEvaluation: () =>
    request<{ evaluations: ModelEvaluationItem[] }>('/api/models/evaluation'),

  // Multilingual Report Explanations & Knowledge Base
  generateExplanation: (reportId: string, language: LanguageCode) =>
    request<ReportExplanationResponse>(`/api/reports/${reportId}/explanation`, {
      method: 'POST',
      body: JSON.stringify({ language }),
    }),

  getExplanation: (reportId: string, language: LanguageCode) =>
    request<ReportExplanationResponse>(`/api/reports/${reportId}/explanation?language=${language}`),

  listMedicalKnowledge: (language: LanguageCode) =>
    request<MedicalKnowledgeListResponse>(`/api/medical-knowledge/parameters?language=${language}`),

  getMedicalKnowledgeParameter: (parameter: string, language: LanguageCode) =>
    request<MedicalKnowledgeParameterDTO>(
      `/api/medical-knowledge/parameters/${encodeURIComponent(parameter)}?language=${language}`,
    ),

  // Longitudinal Health Tracking
  getHealthHistory: (params?: {
    start_date?: string;
    end_date?: string;
    parameters?: string[];
    include_unconfirmed?: boolean;
    confirmed_only?: boolean;
    patient_id?: string;
    condition_key?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    if (params?.include_unconfirmed !== undefined) qs.set('include_unconfirmed', String(params.include_unconfirmed));
    if (params?.confirmed_only) qs.set('confirmed_only', 'true');
    if (params?.patient_id) qs.set('patient_id', params.patient_id);
    if (params?.condition_key) qs.set('condition_key', params.condition_key);
    if (params?.parameters) {
      params.parameters.forEach((p) => qs.append('parameters', p));
    }
    const s = qs.toString();
    return request<LongitudinalHealthHistoryResponse>(`/api/patients/me/health-history${s ? `?${s}` : ''}`);
  },

  getHealthSummary: (params?: {
    start_date?: string;
    end_date?: string;
    parameters?: string[];
    confirmed_only?: boolean;
    patient_id?: string;
    condition_key?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    if (params?.confirmed_only) qs.set('confirmed_only', 'true');
    if (params?.patient_id) qs.set('patient_id', params.patient_id);
    if (params?.condition_key) qs.set('condition_key', params.condition_key);
    if (params?.parameters) {
      params.parameters.forEach((p) => qs.append('parameters', p));
    }
    const s = qs.toString();
    return request<LongitudinalHealthSummaryResponse>(`/api/patients/me/health-summary${s ? `?${s}` : ''}`);
  },

  getHealthTrends: (params?: {
    start_date?: string;
    end_date?: string;
    parameters?: string[];
    confirmed_only?: boolean;
    patient_id?: string;
    condition_key?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.start_date) qs.set('start_date', params.start_date);
    if (params?.end_date) qs.set('end_date', params.end_date);
    if (params?.confirmed_only) qs.set('confirmed_only', 'true');
    if (params?.patient_id) qs.set('patient_id', params.patient_id);
    if (params?.condition_key) qs.set('condition_key', params.condition_key);
    if (params?.parameters) {
      params.parameters.forEach((p) => qs.append('parameters', p));
    }
    const s = qs.toString();
    return request<LongitudinalTrendsResponse>(`/api/patients/me/health-trends${s ? `?${s}` : ''}`);
  },

  // Privacy Dashboard & Consent Controls
  getPrivacyDashboard: () => request<PrivacyDashboardResponse>('/api/privacy/dashboard'),

  getPrivacyAccessHistory: (limit = 50, onlyExternal = false) =>
    request<PrivacyAccessHistoryResponse>(
      `/api/privacy/access-history?limit=${limit}&only_external=${onlyExternal}`,
    ),

  getPrivacyActiveConsents: () => request<PrivacyConsentListResponse>('/api/privacy/active-consents'),

  getPrivacyConsents: () => request<PrivacyConsentListResponse>('/api/privacy/consents'),

  getPrivacySecurityEvents: (limit = 50) =>
    request<PrivacySecurityEventsResponse>(`/api/privacy/security-events?limit=${limit}`),

  grantPrivacyConsent: (payload: {
    authorized_user_email: string;
    access_scope: 'read_reports' | 'read_measurements' | 'full';
    permitted_actions: 'read';
    purpose?: string;
    relationship_label?: string;
    target_report_id?: string | null;
    expires_in_hours?: number;
  }) =>
    request<PrivacyConsentDetailDTO>('/api/privacy/consents', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  revokePrivacyConsent: (consentId: string) =>
    request<{ revoked: boolean; consent_id: string; revoked_at: string }>(
      `/api/privacy/consents/${consentId}/revoke`,
      { method: 'POST' },
    ),

  listPrivacyOwnedReports: () => request<ReportSecureItem[]>('/api/privacy/reports'),

  listPrivacyOwnedMeasurements: (reportId?: string) =>
    request<ExtractedMeasurementDTO[]>(
      `/api/privacy/measurements${reportId ? `?report_id=${encodeURIComponent(reportId)}` : ''}`,
    ),

  privacyDeleteReport: (reportId: string) =>
    request<{ deleted: boolean; report_id: string; detail: string }>(
      `/api/privacy/reports/${reportId}`,
      { method: 'DELETE' },
    ),

  // Phase 10 AI-Based Basic Health Assistant
  chatWithHealthAssistant: (payload: {
    message: string;
    conversation_id?: string | null;
    language: LanguageCode;
    use_personal_context: boolean;
  }) =>
    request<HealthAssistantChatResponse>('/api/health-assistant/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listHealthConversations: () =>
    request<HealthConversationSummaryDTO[]>('/api/health-assistant/conversations'),

  getHealthConversation: (conversationId: string) =>
    request<HealthConversationDetailResponse>(`/api/health-assistant/conversations/${conversationId}`),

  deleteHealthConversation: (conversationId: string) =>
    request<{ deleted: boolean; conversation_id: string; detail: string }>(
      `/api/health-assistant/conversations/${conversationId}`,
      { method: 'DELETE' },
    ),

  // Phase 11 Follow-Up & Appointment Reminders
  getReminders: (status?: ReminderStatus) =>
    request<ReminderDTO[]>(`/api/reminders/${status ? `?status=${status}` : ''}`),

  createReminder: (payload: {
    title: string;
    description?: string | null;
    reminder_type: ReminderType;
    scheduled_at: string;
  }) =>
    request<ReminderDTO>('/api/reminders/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateReminder: (
    reminderId: string,
    payload: {
      title?: string;
      description?: string | null;
      reminder_type?: ReminderType;
      scheduled_at?: string;
      status?: ReminderStatus;
    },
  ) =>
    request<ReminderDTO>(`/api/reminders/${reminderId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  completeReminder: (reminderId: string) =>
    request<ReminderDTO>(`/api/reminders/${reminderId}/complete`, { method: 'POST' }),

  deleteReminder: (reminderId: string) =>
    request<{ deleted: boolean; reminder_id: string }>(`/api/reminders/${reminderId}`, {
      method: 'DELETE',
    }),

  // Phase 12 Voice Assistant & Automatic Follow-Up Reminders
  getReportVoiceSummary: (reportId: string, language: LanguageCode) =>
    request<VoiceSummaryResponse>(
      `/api/reports/${reportId}/voice-summary?language=${encodeURIComponent(language)}`,
    ),

  getReportFollowUpInstructions: (reportId: string) =>
    request<ReportFollowUpSummaryResponse>(
      `/api/reports/${reportId}/follow-up-instructions`,
    ),

  extractReportFollowUps: (reportId: string) =>
    request<ReportFollowUpSummaryResponse>(
      `/api/reports/${reportId}/extract-follow-ups`,
      { method: 'POST' },
    ),

  downloadReminderIcs: async (reminderId: string): Promise<void> => {
    const token = getStoredToken();
    const res = await fetch(`/api/reminders/${reminderId}/calendar.ics`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      throw new ApiError(`Could not generate calendar file (${res.status})`, res.status);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `medguard-followup-${reminderId}.ics`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  // Patient-Friendly 8-Section Medical Report Guide (Isolated Module)
  listPatientGuideConditions: () =>
    request<{
      knowledge_base_version: string;
      sources: string[];
      conditions: PatientGuideConditionOption[];
    }>('/api/patient-guide/conditions'),

  getPatientGuideForReport: (reportId: string, condition?: string) =>
    request<PatientFriendlyGuideResponse>(
      `/api/patient-guide/report/${reportId}${condition ? `?condition=${encodeURIComponent(condition)}` : ''}`,
    ),

  analyzeManualPatientGuide: (payload: {
    condition?: string | null;
    symptoms: string[];
    tests: Array<{
      test_name: string;
      value?: number | null;
      unit?: string | null;
      reference_range_text?: string | null;
    }>;
  }) =>
    request<PatientFriendlyGuideResponse>('/api/patient-guide/analyze-values', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};
