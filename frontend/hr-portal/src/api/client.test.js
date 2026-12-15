import { afterEach, describe, expect, it, vi } from "vitest";

import {
  SESSION_EXPIRED_MESSAGE,
  fetchBlob,
  fetchJson,
  setApiToken,
  setUnauthorizedHandler,
} from "./client";

function respondWith(status, body) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  })));
}

afterEach(() => {
  vi.unstubAllGlobals();
  setApiToken(null);
  setUnauthorizedHandler(null);
});

describe("rejected sign-in", () => {
  it("signs the student out when the server rejects their saved token", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    setApiToken("stale-token");
    respondWith(401, { detail: "Could not validate credentials" });

    await expect(fetchJson("/sessions/analyze", { method: "POST" })).rejects.toThrow(SESSION_EXPIRED_MESSAGE);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("keeps the server's message for a wrong password (no token sent)", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    respondWith(401, { detail: "Incorrect email or password" });

    await expect(fetchJson("/auth/login", { method: "POST" })).rejects.toThrow("Incorrect email or password");
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("also signs out when a file download is rejected", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    setApiToken("stale-token");
    respondWith(401, { detail: "Could not validate credentials" });

    await expect(fetchBlob("/interview/sessions/1/speak")).rejects.toThrow(SESSION_EXPIRED_MESSAGE);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });
});
