"use client";
import * as React from "react";
import { Store } from "lucide-react";
import { SectionHero } from "@/components/shared/section-hero";
import { BidScoreboard, GigsNav } from "./gigs-market";

/** Header for the Gigs sub-pages: the shared section hero with the bid scoreboard as its pulse. */
export function GigsSubpage({ title, sub, children }: { title: string; sub: string; children: React.ReactNode }) {
  return (
    <div className="space-y-5">
      <SectionHero eyebrow="Gigs" icon={Store} title={title} description={sub}>
        <BidScoreboard />
      </SectionHero>
      <GigsNav />
      {children}
    </div>
  );
}
