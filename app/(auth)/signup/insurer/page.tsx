import { SignupShell } from "@/components/auth/signup-shell";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export default function InsurerSignupPage() {
  return (
    <SignupShell role="insurer" title="Become an insurance partner" subtitle="Register your company. You add licence details and documents after signing in; nothing is published until staff verify them.">
      <div className="grid grid-cols-2 gap-4">
        <div className="min-w-0 space-y-1.5"><Label htmlFor="first">First name</Label><Input id="first" autoComplete="given-name" required /></div>
        <div className="min-w-0 space-y-1.5"><Label htmlFor="last">Last name</Label><Input id="last" autoComplete="family-name" required /></div>
      </div>
      <div className="space-y-1.5"><Label htmlFor="email">Work email</Label><Input id="email" type="email" autoComplete="email" required /></div>
      <div className="space-y-1.5"><Label htmlFor="company">Company name</Label><Input id="company" autoComplete="organization" required /></div>
      <div className="space-y-1.5"><Label htmlFor="password">Password</Label><Input id="password" type="password" autoComplete="new-password" required minLength={8} /></div>
    </SignupShell>
  );
}
