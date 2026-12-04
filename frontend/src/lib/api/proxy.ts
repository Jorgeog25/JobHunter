const PDF_LIMIT = 5_016_384;
const JSON_LIMIT = 2 * 1024 * 1024;
const STATUSES = ["saved", "applied", "interview", "offer", "rejected", "withdrawn"];

function isRecordId(value: string) {
  return /^[1-9]\d{0,18}$/.test(value) && BigInt(value) <= 9223372036854775807n;
}

const routes = {
  health: ["GET"],
  "cv/extract": ["POST"],
  "analysis/compatibility": ["POST"],
  "workflows/job-hunt": ["POST"],
  "jobs/search": ["POST"],
  jobs: ["GET", "POST"],
  "jobs/:id": ["GET", "DELETE"],
  applications: ["GET", "POST"],
  "applications/:id": ["GET", "PATCH", "DELETE"],
  "search-runs": ["GET", "POST"],
  "search-runs/:id": ["GET", "DELETE"],
} as const satisfies Record<string, readonly string[]>;

const noStore = { "Cache-Control": "no-store" };

function problem(status: number, detail: string, extra?: HeadersInit): Response {
  return Response.json({ detail }, { status, headers: { ...noStore, ...extra } });
}

export function backendOrigin(configured = process.env.FASTAPI_BASE_URL): URL {
  const address = configured ?? "http://127.0.0.1:8000";
  if (!/^http:\/\/(?:127\.0\.0\.1|\[::1\])(?::\d{1,5})?\/?$/.test(address)) {
    throw new Error("The backend address must be an HTTP loopback origin.");
  }
  return new URL(address);
}

function validOrigin(request: Request, incoming: URL): boolean {
  const host = request.headers.get("host") ?? incoming.host;
  if (!/^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?$/.test(host)) return false;
  const origin = request.headers.get("origin");
  if (origin === null) return request.method === "GET";
  return origin === `http://${host}`;
}

function validQuery(route: string, params: URLSearchParams, method: string) {
  const paginated = method === "GET" && ["jobs", "applications", "search-runs"].includes(route);
  const seen = new Set<string>();
  for (const [key, value] of params) {
    if (!paginated || seen.has(key)) return false;
    seen.add(key);
    if (key === "limit" && /^\d{1,3}$/.test(value) && Number(value) >= 1 && Number(value) <= 100) continue;
    if (key === "offset" && /^\d{1,10}$/.test(value) && Number(value) <= 2147483647) continue;
    if (key === "status" && route === "applications" && STATUSES.includes(value)) continue;
    return false;
  }
  return true;
}

class BodyTooLarge extends Error {}

async function boundedBody(request: Request, limit: number): Promise<ArrayBuffer> {
  const declared = request.headers.get("content-length");
  if (declared !== null && (!/^\d+$/.test(declared) || Number(declared) > limit)) {
    throw new BodyTooLarge();
  }
  const reader = request.body?.getReader();
  const chunks: Uint8Array[] = [];
  let length = 0;
  if (reader) {
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        length += value.byteLength;
        if (length > limit) {
          void reader.cancel().catch(() => undefined);
          throw new BodyTooLarge();
        }
        chunks.push(value);
      }
    } finally {
      reader.releaseLock();
    }
  }
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return bytes.buffer;
}

export async function forwardBackend(
  request: Request,
  segments: string[],
  send: typeof fetch = fetch,
): Promise<Response> {
  const incoming = new URL(request.url);
  const path = segments.join("/");
  const [resource, id] = segments;
  const route = id && segments.length === 2 && isRecordId(id) ? `${resource}/:id` : path;
  const methods: readonly string[] | undefined = segments.every((part) => /^[a-z0-9-]+$/.test(part))
    && Object.hasOwn(routes, route) ? routes[route as keyof typeof routes] : undefined;
  if (!methods) return problem(404, "Backend route not found.");
  if (!methods.includes(request.method)) return problem(405, "Method not allowed.", { Allow: methods.join(", ") });
  if (!validOrigin(request, incoming)) return problem(403, "Use the local application origin.");
  if (!validQuery(route, incoming.searchParams, request.method)) {
    return problem(400, "Unsupported query parameters.");
  }

  let target: URL;
  try {
    target = backendOrigin();
  } catch {
    return problem(503, "The local backend address is invalid.");
  }
  target.pathname = path === "health" ? "/health" : `/api/${path}`;
  target.search = incoming.search;
  const headers = new Headers({ Accept: "application/json" });
  let body: ArrayBuffer | undefined;
  if (request.method === "POST" || request.method === "PATCH") {
    const type = request.headers.get("content-type") ?? "";
    const mime = type.split(";")[0].trim().toLowerCase();
    const isPdf = path === "cv/extract";
    if (mime !== (isPdf ? "multipart/form-data" : "application/json")) {
      return problem(415, "Unsupported content type.");
    }
    headers.set("Content-Type", type);
    try {
      body = await boundedBody(request, isPdf ? PDF_LIMIT : JSON_LIMIT);
    } catch (error) {
      return error instanceof BodyTooLarge
        ? problem(413, "Request body is too large.")
        : problem(400, "Unable to read the request body.");
    }
  }

  const timeoutMs = path === "workflows/job-hunt" ? 135_000
    : path === "analysis/compatibility" || path === "jobs/search" ? 70_000
    : path === "health" ? 4_000 : 20_000;
  const timeout = AbortSignal.timeout(timeoutMs);
  try {
    const upstream = await send(target, {
      method: request.method, headers, body, cache: "no-store", redirect: "manual",
      signal: AbortSignal.any([request.signal, timeout]),
    });
    if (upstream.status >= 300 && upstream.status < 400) {
      await upstream.body?.cancel();
      return problem(502, "The local backend returned an unexpected redirect.");
    }
    if (upstream.status === 204) return new Response(null, { status: 204, headers: noStore });
    if (upstream.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
      await upstream.body?.cancel();
      return problem(502, "The local backend did not return JSON.");
    }
    return new Response(upstream.body, {
      status: upstream.status,
      headers: { ...noStore, "Content-Type": "application/json", "X-Content-Type-Options": "nosniff" },
    });
  } catch {
    return timeout.aborted ? problem(504, "The local backend timed out.")
      : problem(503, "The local backend is unavailable.");
  }
}
