export type HostedProvider = "groq" | "gemini";
export type ModelProvider = HostedProvider | "ollama";
export type ApplicationStatus = "saved" | "applied" | "interview" | "offer" | "rejected" | "withdrawn";
export type OfferStatus = "evaluated" | "failed" | "skipped" | "insufficient_description";
export type DescriptionQuality = "full" | "partial" | "missing";
export type Eligibility = "verified" | "incompatible" | "unknown";
export type Modality = "remote" | "hybrid" | "on_site";
export type Experience = "entry_level" | "junior" | "mid_level" | "senior" | "director";
export type Filter = "keywords" | "alternative_titles" | "country" | "region" | "city" | "modality" | "experience" | "max_age_days";

export interface Health {
  status: "ok";
}

export interface CvExtraction {
  filename: string;
  page_count: number;
  character_count: number;
  extracted_text: string;
}

export interface JobSource {
  provider: "adzuna" | "jobicy";
  provider_id: string;
  attribution: string;
  attribution_url: string;
  source_url: string;
  application_url: string | null;
  country: string | null;
  remote_eligibility: string | null;
  geographic_eligibility: Eligibility;
}

export interface Job extends JobSource {
  title: string;
  company: string | null;
  location: string | null;
  modality: Modality | null;
  experience: Experience | null;
  published_at: string | null;
  unverified_filters: Filter[];
  sources: JobSource[];
}

export interface SearchPreferences {
  keywords: string[];
  countries: string[];
  city: string | null;
  modalities: Modality[];
  experience: Experience | null;
  max_age_days: number | null;
  regions: ("europe" | "eu" | "emea" | "worldwide")[];
  alternative_titles: string[];
}

export interface ProviderReport {
  provider: JobSource["provider"];
  scope: "ES" | "FR" | "remote";
  status: "ok" | "timeout" | "rate_limited" | "unavailable" | "invalid_response" | "not_configured";
  applied_filters: Filter[];
  unverified_filters: Filter[];
}

export interface SearchCounts {
  retrieved: number;
  duplicates_removed: number;
  filtered_out: number;
  invalid_records: number;
  geographic_rejections: number;
  returned: number;
}

export interface JobSearchResponse extends SearchCounts {
  preferences: SearchPreferences;
  providers: ProviderReport[];
  jobs: Job[];
  partial_failure: boolean;
  next_cursor: string | null;
  source_updates: Job[];
}

export interface Requirement {
  requirement: string;
  category: "technical_skills" | "professional_experience" | "education" | "languages" | "other_requirements";
  priority: "required" | "preferred" | null;
  status: "met" | "not_met" | "unknown";
  origin: "explicit" | "inferred";
  job_evidence: string;
  cv_evidence: string;
}

export interface CompatibilityReport {
  requirements: Requirement[];
  strengths: string[];
  recommendations: string[];
  summary: string;
  compatibility_score: number;
  evidence_coverage_score: number;
  unmet_required_requirements: Requirement[];
  provider: ModelProvider;
  model: string;
  execution_time_ms: number;
}

export interface CompatibilityRequest {
  cv_text: string;
  job_description: string;
  consent_to_share_with?: HostedProvider;
}

export interface JobHuntRequest {
  cv_text: string;
  query: string;
  max_offers?: number;
  consent_to_share_with?: HostedProvider;
}

export interface WorkflowOffer {
  job: Job;
  status: OfferStatus;
  description_quality: DescriptionQuality;
  warnings: "partial_description"[];
  reason: string | null;
  assessment_reason: string | null;
  provider_error: {
    kind: string;
    exception_type: string;
    upstream_status: number | null;
    upstream_code: string;
  } | null;
  compatibility: CompatibilityReport | null;
  rank: number | null;
}

export interface JobHuntResponse extends SearchCounts {
  preferences: SearchPreferences;
  providers: ProviderReport[];
  offers: WorkflowOffer[];
  metadata: {
    provider: ModelProvider;
    model: string;
    max_offers: number;
    concurrency: number;
    model_calls: number;
    model_call_limit: number;
    remaining_model_calls: number;
    job_provider_request_limit: number;
    elapsed_ms: number;
    evaluated: number;
    failed: number;
    skipped: number;
    insufficient_description: number;
    partial_failure: boolean;
    stop_reason: string | null;
  };
}

export interface Page<T> {
  items: T[];
  limit: number;
  offset: number;
  total: number;
}

export interface SavedAssessment {
  run_id: number;
  job_id: number;
  status: "evaluated" | "failed";
  compatibility_score: number | null;
  evidence_coverage_score: number | null;
  unmet_required_count: number | null;
  scoring_algorithm_version: string;
  diagnostics: Record<string, string | number> | null;
  cv_evidence: { requirement: string; excerpt: string }[] | null;
  created_at: string;
}

export interface SavedJob {
  id: number;
  job: Job;
  created_at: string;
  updated_at: string;
}

export interface SavedJobDetail extends SavedJob {
  assessments: SavedAssessment[];
}

export interface Application {
  id: number;
  job_id: number;
  status: ApplicationStatus;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface ApplicationDetail extends Application {
  status_history: { status: ApplicationStatus; changed_at: string }[];
}

export interface SearchRun {
  id: number;
  preferences: SearchPreferences;
  providers: ProviderReport[];
  metrics: Record<string, string | number | boolean | null>;
  includes_cv_evidence: boolean;
  created_at: string;
}

export interface SearchRunDetail extends SearchRun {
  offers: {
    job: SavedJob;
    position: number;
    status: OfferStatus;
    rank: number | null;
    description_quality: DescriptionQuality;
    reason: string | null;
    assessment: SavedAssessment | null;
  }[];
}
