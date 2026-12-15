import { afterEach, describe, expect, it, vi } from "vitest";

import { SESSION_EXPIRED_MESSAGE, setUnauthorizedHandler } from "../api/client";
import { connectErrorMessage } from "./connectErrors";

afterEach(() => setUnauthorizedHandler(null));

const reply = (status, body) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("connectErrorMessage", () => {
  it("signs out and explains when joining is rejected for an expired sign-in", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    const message = await connectErrorMessage(reply(401, { detail: "Could not validate credentials" }));
    expect(message).toBe(SESSION_EXPIRED_MESSAGE);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("shows the server's reason for other refusals", async () => {
    const message = await connectErrorMessage(reply(409, { detail: "This interview is already open in another tab." }));
    expect(message).toBe("This interview is already open in another tab.");
  });
});
