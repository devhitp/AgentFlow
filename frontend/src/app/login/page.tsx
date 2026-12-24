import { AuthPanel } from "@/components/auth/auth-panel";
import { AppShell } from "@/components/layout/app-shell";

export default function LoginPage() {
  return (
    <AppShell pageTitle="Account">
      <div className="py-6">
        <AuthPanel />
      </div>
    </AppShell>
  );
}
