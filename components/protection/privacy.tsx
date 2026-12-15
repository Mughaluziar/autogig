"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { apiUrl } from "@/lib/api";
import { BASE, consentLabel, day, type Consent } from "@/lib/protection";
import { BusyButton, ErrorText, Note, Panel, useAct, useCenter } from "./common";

/** Privacy & consents: what the member agreed to, withdrawing it, the disclosures, and a copy of their records. */
export function PrivacySection() {
  const { consents, disclosures } = useCenter();
  const live = consents.filter((c) => c.live);
  const past = consents.filter((c) => !c.live).sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  return (
    <div className="space-y-5">
      <Panel title="What you have agreed to"
        description="Withdrawing a permission stops new requests to that partner straight away. Requests already sent are not recalled.">
        {live.length === 0 ? <p className="text-sm text-muted-foreground">Nothing yet. You are asked each time a request needs it.</p> : (
          <ul className="divide-y">{live.map((c) => <ConsentRow key={c.id} consent={c} label={consentLabel(c.kind, disclosures)} />)}</ul>
        )}
        {past.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-muted-foreground">Withdrawn or replaced ({past.length})</summary>
            <ul className="mt-2 space-y-1">
              {past.map((c) => (
                <li key={c.id} className="flex flex-wrap justify-between gap-2">
                  <span>{consentLabel(c.kind, disclosures)}</span>
                  <span className="text-muted-foreground">{c.superseded ? "Replaced by a newer version" : `Withdrawn ${day(c.revokedAt)}`}</span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </Panel>
      <Panel title="Disclosures" description="The documents you are shown before each kind of request.">
        <ul className="space-y-2">
          {disclosures.map((d) => (
            <li key={d.id}>
              <details className="rounded-lg border px-3 py-2 text-sm">
                <summary className="flex cursor-pointer flex-wrap items-center justify-between gap-2">
                  <span className="font-medium">{d.title}</span>
                  {d.id !== "data_sharing" && <Badge variant={d.accepted ? "success" : "secondary"}>{d.accepted ? "Accepted" : "Not accepted"}</Badge>}
                </summary>
                <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{d.text}</p>
                <p className="mt-1 text-[11px] text-muted-foreground">Version {d.version}</p>
              </details>
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title="Your records">
        <Note>Download everything the Protection & Benefits Center holds about you, as a JSON file. Uploaded documents are listed, not included.</Note>
        <Button variant="outline" size="sm" asChild><a href={apiUrl(`${BASE}/export`)} download="protection-records.json">Download my records</a></Button>
      </Panel>
    </div>
  );
}

function ConsentRow({ consent: c, label }: { consent: Consent; label: string }) {
  const { run, busy, error } = useAct();
  const [confirming, setConfirming] = React.useState(false);
  return (
    <li className="space-y-1 py-2.5 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-medium">{label}</p>
          <p className="text-xs text-muted-foreground">Agreed {day(c.grantedAt)} · version {c.docVersion}</p>
        </div>
        {confirming ? (
          <span className="flex flex-wrap items-center gap-2" role="group" aria-label={`Confirm withdrawing: ${label}`}>
            <BusyButton size="sm" variant="destructive" busy={busy}
              onClick={async () => { const r = await run(`${BASE}/consents/${encodeURIComponent(c.kind)}`, undefined, "DELETE"); if (r.ok) setConfirming(false); }}>
              Withdraw
            </BusyButton>
            <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>Keep</Button>
          </span>
        ) : <Button size="sm" variant="ghost" onClick={() => setConfirming(true)}>Withdraw…</Button>}
      </div>
      <ErrorText>{error}</ErrorText>
    </li>
  );
}
