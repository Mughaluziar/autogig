"use client";
import * as React from "react";
import Link from "next/link";
import { Save, Bot, Cpu, Sliders, Bell, User, KeyRound, Loader2, RefreshCw } from "lucide-react";
import { DisclosureSettings } from "@/components/account/disclosure-settings";
import { PageHeader } from "@/components/shared/page-header";
import { Notice } from "@/components/shared/kit";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/lib/auth";
import { apiCall, apiGet, apiPost } from "@/lib/api";
import { useToast } from "@/components/ui/toast";

const NOTIF_KEYS = ["newJob", "proposalReply", "payment", "weeklyReport", "marketing"] as const;
const DIGESTS = ["realtime", "daily", "weekly", "off"];
type Saved = Record<string, unknown>;
/** A saved number as the text in its field; anything else (null from an old invalid save) as an empty field. */
const numText = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? String(v) : "");

export default function SettingsPage() {
  const { user, demoMode } = useAuth();
  const { toast } = useToast();
  // Saving stays off until the saved values are on screen, so the defaults below never overwrite them.
  const [status, setStatus] = React.useState<"loading" | "ready" | "error">(demoMode ? "ready" : "loading");
  const ready = status === "ready";

  // Agents
  const [matchThreshold, setMatchThreshold] = React.useState("80");
  const [budgetFloor, setBudgetFloor] = React.useState("500");
  const [appsPerDay, setAppsPerDay] = React.useState("10");
  const [autoBid, setAutoBid] = React.useState(true);
  const [selfHeal, setSelfHeal] = React.useState(true);

  // Notifications
  const [notif, setNotif] = React.useState({ newJob: true, proposalReply: true, payment: true, weeklyReport: false, marketing: false });
  const [digest, setDigest] = React.useState("daily");
  const [salesWebhook, setSalesWebhook] = React.useState("");
  const [pinging, setPinging] = React.useState(false);

  // Only the newest load may fill the form: an older one that ends late would show stale values.
  const loadId = React.useRef(0);
  const load = React.useCallback(async () => {
    const id = ++loadId.current;
    if (demoMode) { setStatus("ready"); return; }
    setStatus("loading");
    const saved = await apiGet<Saved>("/api/settings");
    if (id !== loadId.current) return;
    if (!saved) { setStatus("error"); return; }
    setMatchThreshold(numText(saved.matchThreshold));
    setBudgetFloor(numText(saved.budgetFloor));
    setAppsPerDay(numText(saved.appsPerDay));
    if (typeof saved.autoBid === "boolean") setAutoBid(saved.autoBid);
    if (typeof saved.selfHeal === "boolean") setSelfHeal(saved.selfHeal);
    const n = saved.notifications && typeof saved.notifications === "object" ? (saved.notifications as Saved) : {};
    setNotif((cur) => ({ ...cur, ...Object.fromEntries(NOTIF_KEYS.filter((k) => typeof n[k] === "boolean").map((k) => [k, n[k]])) }));
    if (typeof n.digest === "string" && DIGESTS.includes(n.digest)) setDigest(n.digest);
    setSalesWebhook(typeof saved.salesWebhook === "string" ? saved.salesWebhook : "");
    setStatus("ready");
  }, [demoMode]);
  React.useEffect(() => {
    const loads = loadId;
    void load();
    return () => { loads.current++; }; // a load still running when the page closes is ignored
  }, [load]);

  /** PATCH settings; false (with a toast saying why) when the server refused. */
  async function patchSettings(body: Record<string, unknown>): Promise<boolean> {
    const res = await apiCall<{ detail?: string }>("/api/settings", body, "PATCH");
    if (res ? res.status < 400 : demoMode) return true;
    toast({ title: "Settings not saved", description: res?.data?.detail ?? "Can't reach the server — try again." });
    return false;
  }

  async function saveAll() {
    if (!ready) return;
    const fields = [matchThreshold, budgetFloor, appsPerDay];
    const [threshold, floor, perDay] = fields.map((v) => Number(v));
    if (fields.some((v) => v.trim() === "") || [threshold, floor, perDay].some((v) => !Number.isFinite(v) || v < 0) || threshold > 100) {
      toast({ title: "Settings not saved", description: "Enter a match threshold from 0 to 100, and a budget and daily limit of 0 or more." });
      return;
    }
    const ok = await patchSettings({
      matchThreshold: threshold,
      budgetFloor: floor,
      appsPerDay: perDay,
      autoBid, selfHeal,
      notifications: { ...notif, digest },
      salesWebhook,
    });
    if (ok) toast({ title: "Settings saved", variant: "success" });
  }

  async function testSalesPing() {
    if (!ready) return;
    setPinging(true);
    try {
      if (!(await patchSettings({ salesWebhook }))) return;
      const res: any = await apiPost("/api/sales/alert", { event: "test", label: "Test ping from Settings" });
      toast(res?.delivered
        ? { title: "Ping delivered", description: "Your webhook received the test event.", variant: "success" }
        : { title: "Ping not delivered", description: res?.reason ?? "Check the webhook URL." });
    } finally {
      setPinging(false);
    }
  }

  const notifRows = [
    { key: "newJob", label: "New matching jobs", desc: "Job Radar finds roles above your threshold" },
    { key: "proposalReply", label: "Proposal replies", desc: "A client responds to a bid or message" },
    { key: "payment", label: "Payments", desc: "Invoice paid, payout released, credit changes" },
    { key: "weeklyReport", label: "Weekly performance report", desc: "Earnings, win rate and pipeline summary" },
    { key: "marketing", label: "Product updates", desc: "New features and tips" },
  ] as const;

  return (
    <>
      <PageHeader
        title="Settings"
        description="Agents, notifications, account and API — everything tunable in one place."
        actions={<Button variant="gradient" onClick={saveAll} disabled={!ready} data-testid="settings-save">
          {status === "loading" ? <Loader2 className="size-4 animate-spin" /> : <Save className="size-4" />} Save changes
        </Button>}
      />

      {status === "loading" && <p className="mb-4 flex items-center gap-2 text-sm text-muted-foreground" role="status"><Loader2 className="size-4 animate-spin" /> Loading your saved settings…</p>}
      {status === "error" && (
        <Notice kind="error" className="mb-4" testId="settings-load-error" title="Your saved settings couldn't be loaded"
          action={<Button size="sm" variant="outline" onClick={() => void load()}><RefreshCw className="size-4" /> Try again</Button>}>
          Saving is off until they load, so nothing you saved is overwritten.
        </Notice>
      )}

      <Tabs defaultValue="agents">
        <TabsList>
          <TabsTrigger value="agents"><Bot className="mr-1.5 size-3.5" /> Agents</TabsTrigger>
          <TabsTrigger value="notifications"><Bell className="mr-1.5 size-3.5" /> Notifications</TabsTrigger>
          <TabsTrigger value="account"><User className="mr-1.5 size-3.5" /> Account</TabsTrigger>
          <TabsTrigger value="api"><KeyRound className="mr-1.5 size-3.5" /> API</TabsTrigger>
        </TabsList>

        {/* Agents */}
        <TabsContent value="agents" className="mt-6 grid gap-6 lg:grid-cols-2">
          <DisclosureSettings />

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><Sliders className="size-5" /> Agent Thresholds</CardTitle>
              <CardDescription>Tuning knobs for matching, bidding, and rate limits.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5"><Label htmlFor="set-match">JD match threshold (%)</Label><Input id="set-match" inputMode="numeric" value={matchThreshold} onChange={(e) => setMatchThreshold(e.target.value)} /></div>
              <div className="space-y-1.5"><Label htmlFor="set-budget">Minimum client budget ($)</Label><Input id="set-budget" inputMode="numeric" value={budgetFloor} onChange={(e) => setBudgetFloor(e.target.value)} /></div>
              <div className="space-y-1.5"><Label htmlFor="set-perday">Max applications per day</Label><Input id="set-perday" inputMode="numeric" value={appsPerDay} onChange={(e) => setAppsPerDay(e.target.value)} /></div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><Cpu className="size-5" /> LLM Routing</CardTitle>
              <CardDescription>Which model drafts your proposals and gig copy.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-sm text-muted-foreground">
              <p>Drafting uses the AI provider configured on the server (Groq). Choosing a different model per task isn&apos;t available yet.</p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><Bot className="size-5" /> Feature Flags</CardTitle>
              <CardDescription>Toggle autonomous behaviors on or off.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {[
                { label: "Auto-draft qualifying jobs", desc: "Prepare a personalized proposal for review; submission still needs explicit approval", v: autoBid, set: setAutoBid },
              ].map((f: any) => (
                <div key={f.label} className="flex items-center justify-between rounded-lg border p-4">
                  <div><p className="font-medium">{f.label}</p><p className="text-xs text-muted-foreground">{f.desc}</p></div>
                  <Switch checked={f.v} onCheckedChange={f.set} />
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Notifications */}
        <TabsContent value="notifications" className="mt-6 max-w-2xl">
          <Card>
            <CardHeader><CardTitle>Email &amp; in-app notifications</CardTitle><CardDescription>Choose what you want to hear about.</CardDescription></CardHeader>
            <CardContent className="space-y-3">
              {notifRows.map((n: any) => (
                <div key={n.key} className="flex items-center justify-between rounded-lg border p-4">
                  <div><p className="font-medium">{n.label}</p><p className="text-xs text-muted-foreground">{n.desc}</p></div>
                  <Switch checked={notif[n.key as keyof typeof notif]} onCheckedChange={(v) => setNotif((s) => ({ ...s, [n.key]: v }))} />
                </div>
              ))}
              <div className="flex items-center justify-between rounded-lg border p-4">
                <div><p className="font-medium">Job digest frequency</p><p className="text-xs text-muted-foreground">How often we email new matches</p></div>
                <Select value={digest} onChange={(e) => setDigest(e.target.value)} className="w-36">
                  <option value="realtime">Real-time</option>
                  <option value="daily">Daily</option>
                  <option value="weekly">Weekly</option>
                  <option value="off">Off</option>
                </Select>
              </div>
            </CardContent>
          </Card>

          <Card className="mt-6">
            <CardHeader>
              <CardTitle>Sales alerts to your phone</CardTitle>
              <CardDescription>Every purchase fires a webhook — point it at Telegram, Slack, Zapier or n8n and get instant sale notifications on your phone.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="set-webhook">Webhook URL</Label>
                <Input
                  id="set-webhook"
                  placeholder="https://hooks.zapier.com/… or your n8n webhook"
                  value={salesWebhook}
                  onChange={(e) => setSalesWebhook(e.target.value)}
                />
                <p className="text-xs text-muted-foreground">
                  Works with Zapier, n8n, Make, Telegram bots and Slack incoming webhooks — paste the URL, save, done.
                </p>
              </div>
              <div className="flex gap-2">
                <Button variant="outline" onClick={testSalesPing} disabled={!ready || pinging || !salesWebhook}>
                  <Bell className="size-4" /> {pinging ? "Pinging…" : "Send test ping"}
                </Button>
                <Button variant="gradient" onClick={saveAll} disabled={!ready || !salesWebhook}>Save webhook</Button>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Account */}
        <TabsContent value="account" className="mt-6 max-w-2xl space-y-6">
          <Card>
            <CardHeader><CardTitle>Account</CardTitle><CardDescription>Login details for your account.</CardDescription></CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5"><Label>Full name</Label><Input value={user?.name ?? ""} readOnly /></div>
              <div className="space-y-1.5"><Label>Email</Label><Input type="email" value={user?.email ?? ""} readOnly /></div>
              <p className="text-sm text-muted-foreground">Change your name or sign-in email on the Account &amp; data page. To change your password, use Security.</p>
              <div className="flex flex-wrap gap-2">
                <Button asChild variant="outline"><Link href="/dashboard/security/password"><KeyRound className="size-4" /> Change password</Link></Button>
                <Button asChild variant="outline"><Link href="/dashboard/your-data">Name, email, download or delete data</Link></Button>
              </div>
            </CardContent>
          </Card>

        </TabsContent>

        {/* API */}
        <TabsContent value="api" className="mt-6 max-w-2xl space-y-6">
          <Card>
            <CardHeader><CardTitle>API access</CardTitle><CardDescription>Programmatic access to your workspace.</CardDescription></CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-muted-foreground">
                Personal API keys are created, scoped (read-only or read-write) and revoked on the API keys page. A key is
                shown once, when you create it, and is never displayed again.
              </p>
              <Button variant="outline" asChild>
                <a href="/dashboard/security/api-keys"><KeyRound className="size-4" /> Manage API keys</a>
              </Button>
              <p className="text-xs text-muted-foreground">Full credential vault — platform keys, rotation &amp; scopes — lives in <a href="/dashboard/security" className="text-primary underline">Security &amp; API</a>.</p>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </>
  );
}
