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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/lib/auth";
import { apiCall, apiGet, apiPost } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { detailText } from "@/components/account/settings-shared";

type Saved = Record<string, unknown>;
/** The bid rules every AutoGig send checks (`/api/freelancer/bid-rules`); this page edits their daily cap. */
type BidRules = { minimumMatchScore: number; minimumBudget: number; dailyBidCap: number };
const BID_RULES = "/api/freelancer/bid-rules";
const isObject = (v: unknown): v is Saved => !!v && typeof v === "object" && !Array.isArray(v);
/** A saved number as the text in its field; anything else (null from an old invalid save) as an empty field. */
const numText = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? String(v) : "");

export default function SettingsPage() {
  const { user, demoMode } = useAuth();
  const { toast } = useToast();
  // Saving stays off until the saved values are on screen, so the defaults below never overwrite them.
  const [status, setStatus] = React.useState<"loading" | "ready" | "error">(demoMode ? "ready" : "loading");
  const ready = status === "ready";

  const [saving, setSaving] = React.useState(false);

  // Agents: the server uses these for Job Radar alerts (threshold, budget) and AutoGig sends (daily cap).
  const [matchThreshold, setMatchThreshold] = React.useState("80");
  const [budgetFloor, setBudgetFloor] = React.useState("500");
  const [dailyCap, setDailyCap] = React.useState("5");
  const savedCap = React.useRef<number | null>(null);

  // Notifications: the whole saved object, so values this page doesn't show are kept when it saves.
  const [notif, setNotif] = React.useState<Saved>({});
  const [salesWebhook, setSalesWebhook] = React.useState("");
  const [pinging, setPinging] = React.useState(false);

  // Only the newest load may fill the form: an older one that ends late would show stale values.
  const loadId = React.useRef(0);
  const load = React.useCallback(async () => {
    const id = ++loadId.current;
    if (demoMode) { setStatus("ready"); return; }
    setStatus("loading");
    const [saved, rules] = await Promise.all([apiGet<Saved>("/api/settings"), apiGet<BidRules>(BID_RULES)]);
    if (id !== loadId.current) return;
    if (!saved || !rules) { setStatus("error"); return; }
    setMatchThreshold(numText(saved.matchThreshold));
    setBudgetFloor(numText(saved.budgetFloor));
    setDailyCap(numText(rules.dailyBidCap));
    savedCap.current = rules.dailyBidCap;
    setNotif(isObject(saved.notifications) ? saved.notifications : {});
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

  /** Save the daily cap into the bid rules, keeping the other two rules as they are now. */
  async function saveDailyCap(cap: number): Promise<boolean> {
    if (demoMode) { savedCap.current = cap; return true; }
    const rules = await apiGet<BidRules>(BID_RULES);
    const res = rules ? await apiCall<BidRules & { detail?: unknown }>(BID_RULES, { ...rules, dailyBidCap: cap }, "PUT") : null;
    if (res && res.status < 400) { savedCap.current = res.data.dailyBidCap; return true; }
    toast({ title: "Daily limit not saved", description: res ? detailText(res.data?.detail) : "Can't reach the server — try again." });
    return false;
  }

  async function saveAll() {
    if (!ready || saving) return;
    const fields = [matchThreshold, budgetFloor, dailyCap];
    const [threshold, floor, cap] = fields.map((v) => Number(v));
    if (fields.some((v) => v.trim() === "") || !(threshold >= 0 && threshold <= 100) || !(floor >= 0 && floor <= 10_000_000)
      || !Number.isInteger(cap) || cap < 0 || cap > 100) {
      toast({ title: "Settings not saved", description: "Enter a match threshold from 0 to 100, a budget of 0 or more, and a daily limit from 0 to 100 in whole bids." });
      return;
    }
    setSaving(true);
    try {
      if (!(await patchSettings({ matchThreshold: threshold, budgetFloor: floor, notifications: notif, salesWebhook }))) return;
      if (cap !== savedCap.current && !(await saveDailyCap(cap))) return;
      toast({ title: "Settings saved", variant: "success" });
    } finally {
      setSaving(false);
    }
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
    { key: "newJob", label: "New matching jobs", desc: "Job Radar finds a new job at or above your match threshold and minimum budget" },
    { key: "proposalReply", label: "Client messages", desc: "A marketplace message, such as a reply to your proposal, reaches your AutoGig inbox" },
  ] as const;

  return (
    <>
      <PageHeader
        title="Settings"
        description="Agents, notifications, account and API — everything tunable in one place."
        actions={<Button variant="gradient" onClick={saveAll} disabled={!ready || saving} data-testid="settings-save">
          {status === "loading" || saving ? <Loader2 className="size-4 animate-spin" /> : <Save className="size-4" />} Save changes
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
              <CardDescription>What Job Radar alerts you about, and how many bids AutoGig may place in a day.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="set-match">JD match threshold (%)</Label>
                <Input id="set-match" inputMode="decimal" aria-describedby="set-match-hint" value={matchThreshold} onChange={(e) => setMatchThreshold(e.target.value)} />
                <p id="set-match-hint" className="text-xs text-muted-foreground">Job Radar alerts you about new jobs that match at least this much.</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="set-budget">Minimum client budget ($)</Label>
                <Input id="set-budget" inputMode="decimal" aria-describedby="set-budget-hint" value={budgetFloor} onChange={(e) => setBudgetFloor(e.target.value)} />
                <p id="set-budget-hint" className="text-xs text-muted-foreground">Alerts skip gigs priced in US dollars below this. Hourly rates, salaries and other currencies aren&apos;t compared.</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="set-perday">Max AutoGig bids per day</Label>
                <Input id="set-perday" inputMode="numeric" aria-describedby="set-perday-hint" value={dailyCap} onChange={(e) => setDailyCap(e.target.value)} />
                <p id="set-perday-hint" className="text-xs text-muted-foreground">Bids AutoGig places for you count toward it; bids you send yourself on a marketplace don&apos;t.</p>
              </div>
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
              <CardTitle className="flex items-center gap-2"><Bot className="size-5" /> Proposal drafting</CardTitle>
              <CardDescription>Drafts for qualifying jobs come from the Writer agent in Agent Fleet.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm text-muted-foreground">
              <p>Start, pause or tune the Writer there, including its schedule and the match it needs before it drafts.</p>
              <Button asChild variant="outline"><Link href="/dashboard/agents"><Bot className="size-4" /> Open Agent Fleet</Link></Button>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Notifications */}
        <TabsContent value="notifications" className="mt-6 max-w-2xl">
          <Card>
            <CardHeader><CardTitle>In-app notifications</CardTitle><CardDescription>Choose which alerts appear under the bell. Changes apply when you save.</CardDescription></CardHeader>
            <CardContent className="space-y-3">
              {notifRows.map((n) => (
                <div key={n.key} className="flex items-center justify-between gap-4 rounded-lg border p-4">
                  <div><p className="font-medium">{n.label}</p><p className="text-xs text-muted-foreground">{n.desc}</p></div>
                  <Switch id={`notif-${n.key}`} aria-label={n.label} checked={notif[n.key] !== false} onCheckedChange={(v) => setNotif((s) => ({ ...s, [n.key]: v }))} />
                </div>
              ))}
              <div className="rounded-lg border border-dashed p-4" data-testid="notif-always-on">
                <div className="flex items-center justify-between gap-4"><p className="font-medium">Payments and security</p><Badge variant="secondary">Always on</Badge></div>
                <p className="mt-1 text-xs text-muted-foreground">Payment, payout and sign-in alerts always appear, because they need your attention.</p>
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
                <Button variant="gradient" onClick={saveAll} disabled={!ready || saving || !salesWebhook}>Save webhook</Button>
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
