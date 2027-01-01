/**
 * Same-origin proxy to the RepoPilot API. The API URL and key stay on the server, so the
 * browser never sees credentials. Responses (including SSE streams) are piped through.
 */
import type { NextRequest } from "next/server";

const API_URL = (process.env.REPOPILOT_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const API_KEY = process.env.REPOPILOT_API_KEY;
const FORWARDED_REQUEST_HEADERS = ["content-type", "accept", "last-event-id", "x-request-id"];
const FORWARDED_RESPONSE_HEADERS = ["content-type", "cache-control", "x-request-id"];
const SAFE_SEGMENT = /^[A-Za-z0-9._~-]+$/;

async function proxy(request: NextRequest, ctx: RouteContext<"/api/rp/[...path]">) {
  const { path } = await ctx.params;
  if (!path.every((segment) => SAFE_SEGMENT.test(segment) && segment !== "..")) {
    return Response.json({ error: { code: "bad_path", message: "Invalid path" } }, { status: 400 });
  }
  const target = `${API_URL}/api/v1/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;

  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (API_KEY) headers.set("authorization", `Bearer ${API_KEY}`);

  const hasBody = !["GET", "HEAD"].includes(request.method);
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
      signal: request.signal,
    });
  } catch {
    return Response.json(
      { error: { code: "api_unreachable", message: `RepoPilot API is not reachable at ${API_URL}` } },
      { status: 502 },
    );
  }

  const responseHeaders = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  if (upstream.headers.get("content-type")?.includes("text/event-stream")) {
    responseHeaders.set("cache-control", "no-cache, no-transform");
    responseHeaders.set("x-accel-buffering", "no");
  }
  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export { proxy as DELETE, proxy as GET, proxy as POST, proxy as PUT };
