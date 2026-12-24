export const APP_CONFIG = {
  name: process.env.NEXT_PUBLIC_APP_NAME?.trim() || "AgentFlow",
  environment: process.env.NEXT_PUBLIC_APP_ENV?.trim() || "development",
  apiBaseUrl: process.env.NEXT_PUBLIC_API_BASE_URL?.trim() || "http://127.0.0.1:8000",
  sprintLabel: "Sprint 8",
  version: "0.8.0",
} as const;
