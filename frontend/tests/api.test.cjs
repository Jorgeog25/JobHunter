const assert = require("node:assert/strict");
const { test } = require("node:test");
const { ApiError, createApiClient } = require("../.next/test-build/lib/api/client.js");
const { backendOrigin, forwardBackend } = require("../.next/test-build/lib/api/proxy.js");

const local = "http://127.0.0.1:3000";
const bridge = `${local}/api/backend`;
const unexpectedFetch = () => assert.fail("This request should not reach the backend.");

test("the backend configuration accepts only literal HTTP loopback origins", () => {
  assert.equal(backendOrigin("http://127.0.0.1:8000").origin, "http://127.0.0.1:8000");
  assert.equal(backendOrigin("http://[::1]:8000").origin, "http://[::1]:8000");
  for (const address of [
    "https://127.0.0.1:8000", "http://localhost:8000", "http://2130706433:8000", "http://example.test",
    "http://127.0.0.1:8000/api", "http://user:pass@127.0.0.1:8000",
    "http://127.0.0.1:8000/?x=1", "http://127.0.0.1:8000/#fragment",
  ]) {
    assert.throws(() => backendOrigin(address));
  }
});

test("the health proxy forwards to the fixed FastAPI endpoint", async () => {
  const result = await forwardBackend(new Request(`${bridge}/health`), ["health"], (url, init) => {
    assert.equal(url.href, "http://127.0.0.1:8000/health");
    assert.equal(init.redirect, "manual");
    assert.equal(init.cache, "no-store");
    return Response.json({ status: "ok" });
  });
  assert.equal(result.status, 200);
  assert.equal(result.headers.get("cache-control"), "no-store");
  assert.deepEqual(await result.json(), { status: "ok" });
});

test("unlisted paths, invalid record IDs and unlisted methods never reach FastAPI", async () => {
  for (const segments of [["openapi.json"], ["jobs", "0"], ["jobs", "9999999999999999999"], ["health", "extra"]]) {
    assert.equal((await forwardBackend(new Request(bridge), segments, unexpectedFetch)).status, 404);
  }
  for (const method of ["HEAD", "OPTIONS", "POST"]) {
    const response = await forwardBackend(new Request(`${bridge}/health`, { method }), ["health"], unexpectedFetch);
    assert.equal(response.status, 405);
    assert.equal(response.headers.get("allow"), "GET");
  }
});

test("proxy requests reject foreign origins and foreign Host headers", async () => {
  for (const headers of [{}, { origin: "http://example.test" }, { origin: "null" }]) {
    const request = new Request(`${bridge}/jobs/1`, { method: "DELETE", headers });
    assert.equal((await forwardBackend(request, ["jobs", "1"], unexpectedFetch)).status, 403);
  }
  const rebinding = new Request(`${bridge}/health`, { headers: { host: "example.test:3000" } });
  assert.equal((await forwardBackend(rebinding, ["health"], unexpectedFetch)).status, 403);
});

test("only documented query parameters are forwarded", async () => {
  for (const query of ["limit=101", "limit=2&limit=3", "url=https://example.test", "offset=-1", "status=unknown"]) {
    const request = new Request(`${bridge}/applications?${query}`);
    assert.equal((await forwardBackend(request, ["applications"], unexpectedFetch)).status, 400);
  }
  const request = new Request(`${bridge}/applications?limit=20&offset=0&status=interview`);
  const result = await forwardBackend(request, ["applications"], (url) => {
    assert.equal(url.href, "http://127.0.0.1:8000/api/applications?limit=20&offset=0&status=interview");
    return Response.json({ items: [], total: 0 });
  });
  assert.equal(result.status, 200);
});

test("the proxy does not follow upstream redirects or forward upstream cookies", async () => {
  const result = await forwardBackend(new Request(`${bridge}/health`), ["health"], () =>
    new Response(null, { status: 307, headers: { Location: "https://example.test/" } }));
  assert.equal(result.status, 502);
  assert.equal(result.headers.get("location"), null);
  const json = await forwardBackend(new Request(`${bridge}/health`), ["health"], () =>
    Response.json({ status: "ok" }, { headers: { "Set-Cookie": "synthetic=value" } }));
  assert.equal(json.headers.get("set-cookie"), null);
});

test("the proxy preserves multipart bytes while withholding unrelated request headers", async () => {
  const formType = "multipart/form-data; boundary=example";
  const bytes = "--example\r\ncontent\r\n--example--";
  const request = new Request(`${bridge}/cv/extract`, {
    method: "POST",
    body: bytes,
    headers: { origin: local, "content-type": formType, authorization: "synthetic", cookie: "synthetic=1" },
  });
  const result = await forwardBackend(request, ["cv", "extract"], (url, init) => {
    assert.equal(url.pathname, "/api/cv/extract");
    assert.equal(init.headers.get("content-type"), formType);
    assert.equal(init.headers.get("authorization"), null);
    assert.equal(init.headers.get("cookie"), null);
    assert.equal(Buffer.from(init.body).toString(), bytes);
    return Response.json({ extracted_text: "Synthetic only" });
  });
  assert.equal(result.status, 200);
});

test("unsupported content types and oversized payloads are rejected locally", async () => {
  const wrongType = new Request(`${bridge}/cv/extract`, {
    method: "POST", headers: { origin: local, "content-type": "application/json" }, body: "{}",
  });
  assert.equal((await forwardBackend(wrongType, ["cv", "extract"], unexpectedFetch)).status, 415);
  const oversized = new Request(`${bridge}/jobs`, {
    method: "POST",
    headers: { origin: local, "content-type": "application/json" },
    body: "x".repeat(2 * 1024 * 1024 + 1),
  });
  assert.equal((await forwardBackend(oversized, ["jobs"], unexpectedFetch)).status, 413);
});

test("the client preserves an empty 204 response", async () => {
  const api = createApiClient(async (url, init) => {
    assert.equal(url, "/api/backend/jobs/123");
    assert.equal(init.method, "DELETE");
    return new Response(null, { status: 204 });
  });
  assert.equal(await api.deleteJob(123), undefined);
  assert.throws(() => api.deleteJob(0), RangeError);
});

test("API failures expose HTTP status and structured detail", async () => {
  const api = createApiClient(async () => Response.json(
    { detail: { message: "Synthetic rate limit", model_calls: 1 } }, { status: 429 },
  ));
  await assert.rejects(api.health(), (error) =>
    error instanceof ApiError && error.status === 429 && error.detail.model_calls === 1);
});

test("the client treats malformed health data separately from a network error", async () => {
  const malformed = createApiClient(async () => Response.json({ status: "unknown" }));
  const offline = createApiClient(async () => { throw new TypeError("Synthetic network error."); });
  await assert.rejects(malformed.health(), { status: 502 });
  await assert.rejects(offline.health(), { status: 0 });
});

test("the client constructs a multipart upload with the expected file field", async () => {
  const { File } = require("node:buffer");
  const file = new File(["synthetic"], "synthetic.pdf", { type: "application/pdf" });
  const api = createApiClient(async (url, init) => {
    assert.equal(url, "/api/backend/cv/extract");
    assert.equal(init.body.get("file").name, "synthetic.pdf");
    assert.equal(init.headers, undefined);
    return Response.json({ filename: file.name, page_count: 1, character_count: 0, extracted_text: "" });
  });
  assert.equal((await api.extractCv(file)).filename, file.name);
});
