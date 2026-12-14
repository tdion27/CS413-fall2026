// TEST-ONLY stand-in for a browser's cookie handling. Node's fetch has no
// cookie jar and sends no Origin header; a real browser does both. This
// wrapper plays that role (jar per "browser", Origin = the app origin) so the
// REAL adapters can be exercised against the REAL server. It is not part of
// the shipped studio.

export function createBrowser(base) {
  const jar = new Map();
  const origin = new URL(base).origin;
  async function fetchImpl(url, options = {}) {
    const headers = { ...(options.headers || {}), Origin: origin };
    if (jar.size) headers.Cookie = [...jar].map(([k, v]) => `${k}=${v}`).join("; ");
    const response = await fetch(url.startsWith("/") ? base + url : url, { ...options, headers });
    for (const line of response.headers.getSetCookie()) {
      const [pair, ...attrs] = line.split(";").map((p) => p.trim());
      const eq = pair.indexOf("=");
      const name = pair.slice(0, eq);
      const value = pair.slice(eq + 1);
      const gone = attrs.some((a) => /^max-age=0$/i.test(a)) || value === "";
      if (gone) jar.delete(name); else jar.set(name, value);
    }
    return response;
  }
  return { fetch: fetchImpl, jar, cookieNames: () => [...jar.keys()] };
}
