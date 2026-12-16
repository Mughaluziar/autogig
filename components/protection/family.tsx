"use client";
import * as React from "react";
import { BASE, FAMILY_CATEGORIES, useProtectionGet, type ProductsResponse, type SponsoredProgram } from "@/lib/protection";
import { Loadable, Note, Panel, StepLink, useCenter } from "./common";
import { ProductCatalog } from "./insurance-catalog";
import { SponsoredCard } from "./overview";

/** Family benefits: the family-relevant insurance categories and sponsored cover. No separate API. */
export function FamilySection() {
  const { version } = useCenter();
  const products = useProtectionGet<ProductsResponse>(`${BASE}/insurance/products`, version);
  const sponsored = useProtectionGet<SponsoredProgram[]>(`${BASE}/sponsored`, version);
  return (
    <div className="space-y-5">
      <Note>
        Health, dental, vision, life, dependent cover and paid family leave, where they are offered. You enroll with the insurer
        yourself, and cover starts only when the insurer confirms it. After a death in the family, you can also{" "}
        <StepLink href="#emergency">ask for bereavement assistance</StepLink> (a grant, not repaid).
      </Note>
      <Loadable resource={products} what="family plans">
        {(data) => (
          <Panel title="Plans for you and your family" description="Your protection profile (on the Insurance tab) decides which plans are offered where you live.">
            {data.needsProfile
              ? <p className="text-sm">Add your country and region to your protection profile first. <StepLink href="#insurance">Open your profile</StepLink></p>
              : <ProductCatalog data={data} only={FAMILY_CATEGORIES} idPrefix="fam" />}
          </Panel>
        )}
      </Loadable>
      {sponsored.data && sponsored.data.length > 0 && (
        <Panel title="Coverage AutoGig may pay for"
          description="Sponsored plans are limited to accident, liability, cyber and equipment cover. Health-type cover is never platform-sponsored.">
          <div className="grid gap-3 md:grid-cols-2">{sponsored.data.map((p) => <SponsoredCard key={p.id} program={p} />)}</div>
        </Panel>
      )}
    </div>
  );
}
