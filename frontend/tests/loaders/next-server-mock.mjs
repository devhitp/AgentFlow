// Minimal mock of `next/server` for unit-testing the Next.js middleware under
// plain `node --test`. Provides NextRequest/NextResponse surface the middleware
// actually uses: nextUrl, method, headers, cookies.get (request), and
// NextResponse.json (static), headers / status / cookies.set / async json() (response).

class NextRequest extends Request {
  constructor(input, init = {}) {
    super(input, init);
    const url = input instanceof URL ? input.href : String(input);
    this.nextUrl = new URL(url);
    const cookieHeader = this.headers.get("cookie") || "";
    this._cookies = Object.fromEntries(
      cookieHeader.split(";").map((part) => part.trim()).filter(Boolean).map((part) => {
        const [name, ...rest] = part.split("=");
        return [name, rest.join("=")];
      }),
    );
  }
  get cookies() {
    return {
      get: (name) => ({ value: this._cookies[name] ?? undefined }),
    };
  }
}

function cookies() {
  return {
    get: () => ({ value: undefined }),
    set: () => {},
    delete: () => {},
    has: () => false,
    keys: () => [],
    values: () => [],
    entries: () => [],
  };
}

class NextResponse {
  constructor(body, init = {}) {
    this.status = init.status ?? 200;
    this.headers = new Headers(init.headers);
    this._body = body ?? null;
    this._cookies = {};
  }
  static next(init = {}) {
    return new NextResponse(null, init);
  }
  static json(body, init = {}) {
    const res = new NextResponse(JSON.stringify(body), init);
    res.headers.set("content-type", "application/json");
    return res;
  }
  async json() {
    return JSON.parse(this._body ?? "null");
  }
  get cookies() {
    return {
      set: (opts) => {
        this._cookies[opts.name] = opts;
        const parts = [`${opts.name}=${opts.value}`, `path=${opts.path ?? "/"}`];
        if (opts.httpOnly) parts.push("HttpOnly");
        if (opts.sameSite) parts.push(`SameSite=${opts.sameSite}`);
        if (opts.secure) parts.push("Secure");
        if (opts.maxAge !== undefined) parts.push(`Max-Age=${opts.maxAge}`);
        this.headers.append("set-cookie", parts.join("; "));
      },
    };
  }
}

export { NextRequest, NextResponse, cookies };
