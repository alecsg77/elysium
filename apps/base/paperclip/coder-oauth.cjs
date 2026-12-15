const fs = require("node:fs");
const path = require("node:path");

const refreshMarginMs = 5 * 60 * 1000;

async function accessToken(credentials, state, settings, request = fetch) {
  const read = (dir, key) => fs.readFileSync(path.join(dir, key), "utf8").trim();
  const cachePath = path.join(state, "tokens.json");
  const cached = fs.existsSync(cachePath) ? JSON.parse(fs.readFileSync(cachePath, "utf8")) : null;
  if (cached?.accessToken && cached.expiresAt > Date.now() + refreshMarginMs) {
    return cached.accessToken;
  }

  const tokenUrl = new URL("/oauth2/tokens", read(settings, "url"));
  if (tokenUrl.protocol !== "https:") throw new Error("Coder OAuth requires HTTPS");

  const refreshToken = cached?.refreshToken ?? read(credentials, "refresh-token");
  const response = await request(tokenUrl, {
    method: "POST",
    body: new URLSearchParams({
      grant_type: "refresh_token",
      client_id: read(settings, "client-id"),
      client_secret: read(credentials, "client-secret"),
      refresh_token: refreshToken,
    }),
    redirect: "error",
    signal: AbortSignal.timeout(6000),
  });
  if (!response.ok) throw new Error(`Coder OAuth refresh failed (HTTP ${response.status})`);

  const grant = await response.json();
  if (!grant.access_token || !grant.refresh_token || !(grant.expires_in > 0)) {
    throw new Error("Coder OAuth returned an invalid token response");
  }
  const next = {
    accessToken: grant.access_token,
    refreshToken: grant.refresh_token,
    expiresAt: Date.now() + grant.expires_in * 1000,
    generation: (cached?.generation ?? 0) + 1,
  };
  const temporary = `${cachePath}.${process.pid}.tmp`;
  fs.writeFileSync(temporary, JSON.stringify(next), { mode: 0o600, flag: "wx", flush: true });
  fs.renameSync(temporary, cachePath);
  return next.accessToken;
}

if (require.main === module) {
  accessToken(process.argv[2], process.argv[3], process.argv[4])
    .then((token) => process.stdout.write(token))
    .catch((error) => {
      console.error("Coder SSH authorization failed:", error.message);
      process.exitCode = 1;
    });
}

module.exports = { accessToken };
