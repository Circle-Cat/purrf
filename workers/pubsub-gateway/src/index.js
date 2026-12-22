/**
 * The public front door for Pub/Sub push.
 *
 * Pub/Sub cannot carry a Cloudflare Access service token -- PushConfig only
 * supports the `x-goog-version` attribute -- so the backend cannot be reached
 * directly without punching a hole in Access. This Worker is that missing
 * credential holder: it verifies Google's OIDC token itself and only then
 * forwards, carrying the service token Pub/Sub could not.
 *
 * It is a door, not a handler. It never parses the notification payload.
 *
 * A door with a fixed list of rooms: ROUTES is the only place that says which
 * backend endpoints are reachable through it. A caller holding a valid token
 * still cannot reach anything that is not named here, so adding a caller and
 * widening what callers can touch stay separate decisions.
 */

/** Public path -> backend path. Anything absent is not reachable from outside. */
const ROUTES = new Map([
  // Pub/Sub push. The paths differ because this one predates the table.
  ["/notify", "/api/notifications/deliver"],
  // The matcher job, reporting that a run finished.
  ["/mentorship/match-runs/complete", "/api/mentorship/match-runs/complete"],
  // Gmail users.watch changes for the mailbox, via its push subscription.
  ["/email/gmail/push", "/api/email/gmail/push"],
  // Google Chat, Microsoft Teams and Gerrit events, via their push subscriptions.
  ["/pubsub/push/google-chat", "/api/pubsub/push/google-chat"],
  ["/pubsub/push/microsoft-chat", "/api/pubsub/push/microsoft-chat"],
  ["/pubsub/push/gerrit", "/api/pubsub/push/gerrit"],
]);

const JWKS_CACHE_TTL_SECONDS = 3600;
const GOOGLE_ISSUERS = new Set([
  "https://accounts.google.com",
  "accounts.google.com",
]);

/** Decodes one base64url segment of a JWT into text. */
function decodeSegment(segment) {
  const padded = segment.replace(/-/g, "+").replace(/_/g, "/");
  return atob(
    padded.padEnd(padded.length + ((4 - (padded.length % 4)) % 4), "="),
  );
}

/**
 * Fetches the signing keys, reusing the Cache API so a burst of pushes does
 * not become a burst of requests to Google. Only a successful answer is kept:
 * a failed one would reject every caller until it expired.
 *
 * @param {string} jwksUrl Where the issuer publishes its public keys.
 * @returns {Promise<object[]>} The JWKS `keys` array, empty when the issuer
 *   answered with an error.
 */
async function loadKeys(jwksUrl) {
  const cache = caches.default;
  const cacheKey = new Request(jwksUrl);
  let response = await cache.match(cacheKey);

  if (!response) {
    response = await fetch(jwksUrl);
    if (!response.ok) {
      console.error(
        `pubsub-gateway: fetching the signing keys answered ${response.status}`,
      );
      return [];
    }
    const cacheable = new Response(response.clone().body, response);
    cacheable.headers.set("cache-control", `max-age=${JWKS_CACHE_TTL_SECONDS}`);
    await cache.put(cacheKey, cacheable.clone());
    response = cacheable;
  }

  const { keys } = await response.json();
  return keys ?? [];
}

/**
 * Verifies a Google-signed OIDC token against the expected audience and the
 * allowed service accounts.
 *
 * Asserting `sub` and not only `aud` is deliberate: the audience is an app
 * label, not a secret, so any Google service account anywhere can mint a
 * token for it.
 *
 * @param {string} token The raw JWT.
 * @param {object} env Worker environment bindings.
 * @returns {Promise<boolean>} True when the caller is one of ours.
 */
async function isTrusted(token, env) {
  const parts = token.split(".");
  if (parts.length !== 3) return false;

  let header;
  let claims;
  try {
    header = JSON.parse(decodeSegment(parts[0]));
    claims = JSON.parse(decodeSegment(parts[1]));
  } catch {
    return false;
  }

  if (!GOOGLE_ISSUERS.has(claims.iss)) return false;
  if (claims.aud !== env.EXPECTED_AUDIENCE) return false;

  // ALLOWED_SUBS is a Terraform-injected secret (never baked into
  // wrangler.jsonc) and so is absent until that secret is set. Missing or
  // empty must fail closed exactly like any other verification failure --
  // an empty allow-list trusts nobody -- rather than let the `.split` below
  // throw an uncaught TypeError and surface an opaque 500 to Pub/Sub instead
  // of a clean 403.
  const allowedSubs = (env.ALLOWED_SUBS ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  if (allowedSubs.length === 0) {
    console.error(
      "pubsub-gateway: ALLOWED_SUBS is missing or empty -- rejecting every caller until it is configured",
    );
    return false;
  }
  if (!allowedSubs.includes(claims.sub)) return false;
  if (
    typeof claims.exp !== "number" ||
    claims.exp <= Math.floor(Date.now() / 1000)
  ) {
    return false;
  }

  const jwk = (await loadKeys(env.JWKS_URL)).find(
    (key) => key.kid === header.kid,
  );
  if (!jwk) return false;

  const publicKey = await crypto.subtle.importKey(
    "jwk",
    jwk,
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["verify"],
  );
  const signature = Uint8Array.from(
    atob(parts[2].replace(/-/g, "+").replace(/_/g, "/")),
    (character) => character.charCodeAt(0),
  );
  return crypto.subtle.verify(
    "RSASSA-PKCS1-v1_5",
    publicKey,
    signature,
    new TextEncoder().encode(`${parts[0]}.${parts[1]}`),
  );
}

export default {
  /**
   * Verifies the caller, then forwards the body to the backend.
   *
   * The origin's status code is returned unchanged: Pub/Sub decides whether
   * to ack or redeliver from it alone, so swallowing an error here would
   * silently drop the message. A redirect is the one exception -- it never
   * comes from the backend, so it answers 502 rather than pass as delivered.
   *
   * The path is resolved after the caller is verified, not before: an
   * untrusted caller gets the same 403 whatever it asks for, so probing this
   * Worker cannot map which endpoints exist behind it.
   *
   * @param {Request} request Incoming push request.
   * @param {object} env Worker environment bindings.
   * @returns {Promise<Response>} 403, 404, 502, or whatever the origin answered.
   */
  async fetch(request, env) {
    const authorization = request.headers.get("authorization") ?? "";
    const token = authorization.startsWith("Bearer ")
      ? authorization.slice("Bearer ".length)
      : "";

    if (!token || !(await isTrusted(token, env))) {
      return new Response(null, { status: 403 });
    }

    const originPath = ROUTES.get(new URL(request.url).pathname);
    if (!originPath) {
      console.error(
        `pubsub-gateway: no route for ${new URL(request.url).pathname}`,
      );
      return new Response(null, { status: 404 });
    }

    const origin = await fetch(`${env.ORIGIN_BASE}${originPath}`, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "CF-Access-Client-Id": env.CF_ACCESS_CLIENT_ID,
        "CF-Access-Client-Secret": env.CF_ACCESS_CLIENT_SECRET,
        // Passed on, not consumed: the origin asserts the caller too, so a
        // request arriving some other way carries nothing it will accept.
        authorization,
      },
      body: await request.text(),
      // The backend never redirects. Access does, to a login page, for any
      // path its service-token application does not list -- and following
      // that would report the login page's 200 as a delivery.
      redirect: "manual",
    });

    if (origin.status >= 300 && origin.status < 400) {
      console.error(
        `pubsub-gateway: origin redirected ${originPath} to ${origin.headers.get("location")} -- is the path missing from the Access application?`,
      );
      return new Response(null, { status: 502 });
    }

    return new Response(origin.body, { status: origin.status });
  },
};
