// Test-only loader: redirect specifiers that plain `node --test` cannot resolve
// (Next.js deep subpaths and the `@/` project alias) to local files so
// middleware and server modules can be tested without the Next.js dev server.
export async function resolve(specifier, context, nextResolve) {
  if (specifier === "next/server" || specifier === "next/headers") {
    return {
      url: new URL("./next-server-mock.mjs", import.meta.url).href,
      format: "module",
      shortCircuit: true,
    };
  }
  if (specifier.startsWith("@/")) {
    // Mock @/lib/server/backend-url so Node's ESM pipeline does not parse
    // backend-url.ts; tests only need a resolvable base URL.
    if (specifier === "@/lib/server/backend-url") {
      return {
        url: "data:text/javascript,export function resolveBackendBaseUrl(env) { return env?.BACKEND_API_URL ? String(env.BACKEND_API_URL).replace(/\\/+$/, '') : 'http://127.0.0.1:8000'; }",
        format: "module",
        shortCircuit: true,
      };
    }
    // `@/lib/...` -> `<frontend-root>/src/lib/...`
    // loader is at frontend/tests/loaders/; go up two levels to frontend/.
    const frontendRoot = new URL("../../", new URL("./", import.meta.url).href).href;
    const base = specifier.replace("@/", "src/");
    const url = new URL(base.includes(".") ? base : `${base}.ts`, frontendRoot).href;
    // Do NOT shortCircuit: let Node load the .ts file through its normal
    // pipeline so type annotations are stripped (Node 24 supports this).
    return { url, format: "module", shortCircuit: true };
  }
  return nextResolve(specifier, context);
}
