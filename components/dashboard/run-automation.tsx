"use client";
import { useRouter } from "next/navigation";
import { Play } from "lucide-react";
import { useFleet } from "@/components/agents/fleet-provider";
import { HERO_PRIMARY } from "@/components/dashboard/mission-control";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";

/** The dashboard's main action: run Scout (which hands matches to Writer) and show the Agent Fleet. Nothing is sent
 *  anywhere: drafts wait for the person's approval, and the fleet's guardrails still apply. */
export function RunAutomation({ base }: { base: "/dashboard" | "/freelancer" }) {
  const { fleet, ready, live, startRun } = useFleet();
  const { toast } = useToast();
  const router = useRouter();
  const scout = fleet.agents.find((a) => a.kind === "scout");
  return (
    <Button className={HERO_PRIMARY} disabled={!ready} onClick={() => {
      if (scout && !live[scout.id]) {
        // Against the server this resolves later; the toast still shows on the Agent Fleet page.
        void Promise.resolve(startRun(scout.id)).then((result) => {
          if ("blocked" in result) toast({ title: "Automation didn't start", description: result.blocked });
        });
      }
      router.push(`${base}/agents`);
    }}>
      <Play className="size-5" /> Run Automation
    </Button>
  );
}
