import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import { resolveBackendBaseUrl } from "../src/lib/server/backend-url.ts";

test("resolveBackendBaseUrl prioritizes BACKEND_API_URL and strips trailing slashes", () => {
  assert.equal(
    resolveBackendBaseUrl({
      BACKEND_API_URL: "http://api:8000/",
      NEXT_PUBLIC_API_BASE_URL: "http://ignored:8000",
    } as unknown as NodeJS.ProcessEnv),
    "http://api:8000"
  );
  assert.equal(
    resolveBackendBaseUrl({} as unknown as NodeJS.ProcessEnv),
    "http://127.0.0.1:8000"
  );
});

test("docker-compose.yml passes BACKEND_API_URL=http://api:8000 to frontend", () => {
  const composePath = path.resolve(process.cwd(), "..", "docker-compose.yml");
  const content = fs.readFileSync(composePath, "utf8");
  assert.match(content, /BACKEND_API_URL:\s*http:\/\/api:8000/);
  assert.doesNotMatch(content, /AGENTFLOW_API_BASE_URL:/);
});
