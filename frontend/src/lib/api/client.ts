import type {
  Application, ApplicationDetail, ApplicationStatus, CompatibilityReport, CompatibilityRequest,
  CvExtraction, Health, HostedProvider, Job, JobHuntRequest, JobHuntResponse, JobSearchResponse,
  Page, SavedJob, SavedJobDetail, SearchRun, SearchRunDetail,
} from "./types";

const basePath = "/api/backend";
type Pagination = { limit?: number; offset?: number };

export class ApiError extends Error {
  constructor(public readonly status: number, public readonly detail?: unknown) {
    super(status === 0 ? "Could not reach the local backend." : `The local API returned HTTP ${status}.`);
    this.name = "ApiError";
  }
}

function listPath(path: string, filters: Pagination & { status?: ApplicationStatus } = {}): string {
  const query = new URLSearchParams();
  if (filters.limit !== undefined) query.set("limit", String(filters.limit));
  if (filters.offset !== undefined) query.set("offset", String(filters.offset));
  if (filters.status !== undefined) query.set("status", filters.status);
  return query.size ? `${path}?${query}` : path;
}

function recordPath(path: string, id: number): string {
  if (!Number.isSafeInteger(id) || id < 1) throw new RangeError("Invalid record ID.");
  return `${path}/${id}`;
}

function jsonBody(method: "POST" | "PATCH", body: object): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export function createApiClient(send: typeof fetch = fetch) {
  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response;
    try {
      response = await send(`${basePath}/${path}`, { ...init, cache: "no-store" });
    } catch (error) {
      if (init?.signal?.aborted) throw error;
      throw new ApiError(0);
    }
    if (response.status === 204) return undefined as T;
    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      throw new ApiError(response.ok ? 502 : response.status);
    }
    if (!response.ok) {
      const detail = payload && typeof payload === "object" && "detail" in payload ? payload.detail : undefined;
      throw new ApiError(response.status, detail);
    }
    return payload as T;
  }

  return {
    async health(signal?: AbortSignal): Promise<Health> {
      const result = await request<Health>("health", { signal });
      if (result?.status !== "ok") throw new ApiError(502);
      return result;
    },
    extractCv(file: File, signal?: AbortSignal) {
      const body = new FormData();
      body.append("file", file);
      return request<CvExtraction>("cv/extract", { method: "POST", body, signal });
    },
    searchJobs(input: { query: string; consent_to_share_with?: HostedProvider } | { cursor: string }, signal?: AbortSignal) {
      return request<JobSearchResponse>("jobs/search", { ...jsonBody("POST", input), signal });
    },
    analyzeCompatibility(input: CompatibilityRequest, signal?: AbortSignal) {
      return request<CompatibilityReport>("analysis/compatibility", { ...jsonBody("POST", input), signal });
    },
    jobHunt(input: JobHuntRequest, signal?: AbortSignal) {
      return request<JobHuntResponse>("workflows/job-hunt", { ...jsonBody("POST", input), signal });
    },
    listSavedJobs(filters?: Pagination) {
      return request<Page<SavedJob>>(listPath("jobs", filters));
    },
    getSavedJob(id: number) {
      return request<SavedJobDetail>(recordPath("jobs", id));
    },
    saveJob(job: Job) {
      return request<SavedJob>("jobs", jsonBody("POST", job));
    },
    deleteJob(id: number) {
      return request<void>(recordPath("jobs", id), { method: "DELETE" });
    },
    listApplications(filters?: Pagination & { status?: ApplicationStatus }) {
      return request<Page<Application>>(listPath("applications", filters));
    },
    getApplication(id: number) {
      return request<ApplicationDetail>(recordPath("applications", id));
    },
    createApplication(input: { job_id: number; status?: ApplicationStatus; notes?: string }) {
      return request<ApplicationDetail>("applications", jsonBody("POST", input));
    },
    updateApplication(id: number, input: { status?: ApplicationStatus; notes?: string }) {
      return request<ApplicationDetail>(recordPath("applications", id), jsonBody("PATCH", input));
    },
    deleteApplication(id: number) {
      return request<void>(recordPath("applications", id), { method: "DELETE" });
    },
    listSearchRuns(filters?: Pagination) {
      return request<Page<SearchRun>>(listPath("search-runs", filters));
    },
    getSearchRun(id: number) {
      return request<SearchRunDetail>(recordPath("search-runs", id));
    },
    saveSearchRun(input: { result: JobHuntResponse; persist: true; include_cv_evidence?: boolean }) {
      return request<SearchRunDetail>("search-runs", jsonBody("POST", input));
    },
    deleteSearchRun(id: number) {
      return request<void>(recordPath("search-runs", id), { method: "DELETE" });
    },
  };
}

export const api = createApiClient();
