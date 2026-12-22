import { beforeAll, describe, expect, it, vi } from "vitest";
import worker from "./index.js";

let keyPair;
let jwks;

beforeAll(async () => {
  keyPair = await crypto.subtle.generateKey(
    {
      name: "RSASSA-PKCS1-v1_5",
      modulusLength: 2048,
      publicExponent: new Uint8Array([1, 0, 1]),
      hash: "SHA-256",
    },
    true,
    ["sign", "verify"],
  );
  const jwk = await crypto.subtle.exportKey("jwk", keyPair.publicKey);
  jwks = { keys: [{ ...jwk, kid: "test-key", alg: "RS256", use: "sig" }] };
});

/** Signs a Google-shaped OIDC token with the test key. */
async function makeToken(overrides = {}) {
  const header = { alg: "RS256", kid: "test-key", typ: "JWT" };
  const claims = {
    iss: "https://accounts.google.com",
    aud: "purrf",
    sub: "111476081826269898524",
    exp: Math.floor(Date.now() / 1000) + 600,
    ...overrides,
  };
  const encode = (value) =>
    btoa(JSON.stringify(value))
      .replace(/\+/g, "-")
      .replace(/\//g, "_")
      .replace(/=+$/, "");
  const signingInput = `${encode(header)}.${encode(claims)}`;
  const signature = await crypto.subtle.sign(
    "RSASSA-PKCS1-v1_5",
    keyPair.privateKey,
    new TextEncoder().encode(signingInput),
  );
  const encodedSignature = btoa(
    String.fromCharCode(...new Uint8Array(signature)),
  )
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `${signingInput}.${encodedSignature}`;
}

function environment() {
  return {
    ORIGIN_BASE: "https://api.purrf.io",
    ALLOWED_SUBS: "111476081826269898524",
    EXPECTED_AUDIENCE: "purrf",
    CF_ACCESS_CLIENT_ID: "client-id",
    CF_ACCESS_CLIENT_SECRET: "client-secret",
    JWKS_URL: "https://jwks.test/certs",
  };
}

function request(token, path = "/notify") {
  return new Request(`https://hook.purrf.io${path}`, {
    method: "POST",
    headers: token ? { authorization: `Bearer ${token}` } : {},
    body: JSON.stringify({ message: { data: "e30=" } }),
  });
}

function stubFetch(originResponse) {
  return vi.fn(async (input) => {
    const url = typeof input === "string" ? input : input.url;
    if (url === "https://jwks.test/certs") {
      return new Response(JSON.stringify(jwks), {
        headers: { "content-type": "application/json" },
      });
    }
    return originResponse;
  });
}

describe("pubsub gateway", () => {
  it("forwards a valid token with the Access service token attached", async () => {
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const response = await worker.fetch(
      request(await makeToken()),
      environment(),
    );

    expect(response.status).toBe(200);
    const forwarded = fetchMock.mock.calls.find(([input]) =>
      (typeof input === "string" ? input : input.url).includes("api.purrf.io"),
    );
    expect(forwarded[1].headers["CF-Access-Client-Id"]).toBe("client-id");
    expect(forwarded[1].headers["CF-Access-Client-Secret"]).toBe(
      "client-secret",
    );
  });

  it("forwards the verified token so the origin can assert the caller too", async () => {
    const token = await makeToken();
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await worker.fetch(request(token), environment());

    const forwarded = fetchMock.mock.calls.find(([input]) =>
      (typeof input === "string" ? input : input.url).includes("api.purrf.io"),
    );
    expect(forwarded[1].headers.authorization).toBe(`Bearer ${token}`);
  });

  it("sends the push to the endpoint the path is mapped to", async () => {
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await worker.fetch(request(await makeToken()), environment());

    const forwarded = fetchMock.mock.calls.find(([input]) =>
      (typeof input === "string" ? input : input.url).includes("api.purrf.io"),
    );
    // The path Pub/Sub is configured with, and the backend route behind it.
    expect(forwarded[0]).toBe("https://api.purrf.io/api/notifications/deliver");
  });

  it("carries the matcher's completion callback to its own endpoint", async () => {
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await worker.fetch(
      request(await makeToken(), "/mentorship/match-runs/complete"),
      environment(),
    );

    const forwarded = fetchMock.mock.calls.find(([input]) =>
      (typeof input === "string" ? input : input.url).includes("api.purrf.io"),
    );
    expect(forwarded[0]).toBe(
      "https://api.purrf.io/api/mentorship/match-runs/complete",
    );
  });

  it("carries a Gmail change push to the email sync endpoint", async () => {
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await worker.fetch(
      request(await makeToken(), "/email/gmail/push"),
      environment(),
    );

    const forwarded = fetchMock.mock.calls.find(([input]) =>
      (typeof input === "string" ? input : input.url).includes("api.purrf.io"),
    );
    expect(forwarded[0]).toBe("https://api.purrf.io/api/email/gmail/push");
  });

  it.each([
    [
      "/pubsub/push/google-chat",
      "https://api.purrf.io/api/pubsub/push/google-chat",
    ],
    [
      "/pubsub/push/microsoft-chat",
      "https://api.purrf.io/api/pubsub/push/microsoft-chat",
    ],
    ["/pubsub/push/gerrit", "https://api.purrf.io/api/pubsub/push/gerrit"],
  ])(
    "carries an event push on %s to its consumer endpoint",
    async (path, origin) => {
      const fetchMock = stubFetch(new Response("ok", { status: 200 }));
      vi.stubGlobal("fetch", fetchMock);

      await worker.fetch(request(await makeToken(), path), environment());

      const forwarded = fetchMock.mock.calls.find(([input]) =>
        (typeof input === "string" ? input : input.url).includes(
          "api.purrf.io",
        ),
      );
      expect(forwarded[0]).toBe(origin);
    },
  );

  it("answers 404 for a path no route names, without touching the origin", async () => {
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const response = await worker.fetch(
      request(await makeToken(), "/whatever"),
      environment(),
    );

    expect(response.status).toBe(404);
    expect(
      fetchMock.mock.calls.some(([input]) =>
        (typeof input === "string" ? input : input.url).includes(
          "api.purrf.io",
        ),
      ),
    ).toBe(false);
  });

  it("gives an untrusted caller 403 whatever path it asks for", async () => {
    // Otherwise a 404 here and a 403 there would map which endpoints exist.
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const response = await worker.fetch(
      request(undefined, "/whatever"),
      environment(),
    );

    expect(response.status).toBe(403);
  });

  it("passes the origin status straight back so Pub/Sub sees the truth", async () => {
    vi.stubGlobal("fetch", stubFetch(new Response("", { status: 503 })));
    const response = await worker.fetch(
      request(await makeToken()),
      environment(),
    );
    expect(response.status).toBe(503);
  });

  it("answers 502 when the origin redirects rather than following it", async () => {
    // What Access does to a path its service-token application does not
    // cover: following it would hand the caller the login page's 200.
    const fetchMock = stubFetch(
      new Response(null, {
        status: 302,
        headers: { location: "https://circlecat.cloudflareaccess.com/login" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const response = await worker.fetch(
      request(await makeToken(), "/mentorship/match-runs/complete"),
      environment(),
    );

    expect(response.status).toBe(502);
    const forwarded = fetchMock.mock.calls.find(([input]) =>
      (typeof input === "string" ? input : input.url).includes("api.purrf.io"),
    );
    expect(forwarded[1].redirect).toBe("manual");
  });

  it.each([
    ["a missing token", undefined],
    ["the wrong audience", { aud: "somebody-else" }],
    ["an unlisted subject", { sub: "999" }],
    ["an expired token", { exp: Math.floor(Date.now() / 1000) - 60 }],
    ["a foreign issuer", { iss: "https://evil.example" }],
  ])("rejects %s without touching the origin", async (_label, overrides) => {
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const token =
      overrides === undefined ? undefined : await makeToken(overrides);
    const response = await worker.fetch(request(token), environment());

    expect(response.status).toBe(403);
    const reachedOrigin = fetchMock.mock.calls.some(([input]) =>
      (typeof input === "string" ? input : input.url).includes("api.purrf.io"),
    );
    expect(reachedOrigin).toBe(false);
  });

  it("rejects every caller when ALLOWED_SUBS is missing, without touching the origin", async () => {
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const env = { ...environment(), ALLOWED_SUBS: undefined };

    const response = await worker.fetch(request(await makeToken()), env);

    expect(response.status).toBe(403);
    const reachedOrigin = fetchMock.mock.calls.some(([input]) =>
      (typeof input === "string" ? input : input.url).includes("api.purrf.io"),
    );
    expect(reachedOrigin).toBe(false);
  });

  it("fetches the JWKS once and reuses it for a second verification", async () => {
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const token = await makeToken();

    const first = await worker.fetch(request(token), environment());
    const second = await worker.fetch(request(token), environment());

    expect(first.status).toBe(200);
    expect(second.status).toBe(200);
    const jwksCalls = fetchMock.mock.calls.filter(
      ([input]) =>
        (typeof input === "string" ? input : input.url) ===
        "https://jwks.test/certs",
    );
    expect(jwksCalls.length).toBe(1);
  });

  it.each([
    ["a JSON error", '{"error":{"code":500}}', 500],
    ["an HTML error page", "<html></html>", 503],
  ])(
    "asks for the JWKS again after %s, and reuses the good answer",
    async (_, body, status) => {
      const fetchMock = stubFetch(new Response(null, { status: 200 }));
      fetchMock.mockImplementationOnce(
        async () => new Response(body, { status }),
      );
      vi.stubGlobal("fetch", fetchMock);
      const token = await makeToken();

      const statuses = [];
      for (let push = 0; push < 3; push += 1) {
        const response = await worker.fetch(request(token), environment());
        statuses.push(response.status);
      }

      expect(statuses).toEqual([403, 200, 200]);
      const jwksCalls = fetchMock.mock.calls.filter(
        ([input]) => input === "https://jwks.test/certs",
      );
      expect(jwksCalls.length).toBe(2);
    },
  );

  it("rejects a token whose signature does not match the JWKS", async () => {
    const token = await makeToken();
    const tampered = `${token.slice(0, -4)}AAAA`;
    const fetchMock = stubFetch(new Response("ok", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const response = await worker.fetch(request(tampered), environment());
    expect(response.status).toBe(403);
  });
});
