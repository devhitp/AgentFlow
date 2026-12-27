export function resolveBackendBaseUrl(env: NodeJS.ProcessEnv = process.env): string {
  const raw =
    env.BACKEND_API_URL?.trim() ||
    env.NEXT_PUBLIC_API_BASE_URL?.trim() ||
    "http://127.0.0.1:8000";
  return raw.replace(/\/+$/, "");
}
