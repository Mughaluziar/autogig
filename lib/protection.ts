"use client";
/**
 * Protection & Benefits Center. SIMULATED: sandbox partners only; no policy is issued and no money moves.
 * Shapes mirror backend/app/routers/protection.py (camelCase keys, except inside id-keyed maps such as `rules`,
 * `pocketsCents`, `benefits`, `tiers`, `kinds`, `sources`, `limits` and `readiness`). Money is integer cents; rates are
 * basis points.
 *
 * Four kinds of value are kept apart everywhere (the backend never adds them up): insurance is cover (a count, not money);
 * savings are the member's money held by the bank partner; a Safety Net advance is money owed; an assistance grant is
 * money received and never repaid.
 */
import * as React from "react";
import { API_URL, apiFetch } from "@/lib/api";

export const BASE = "/api/protection";

// ------------------------------------------------------------------------------------------------- sections
export const SECTION_IDS = ["insurance", "emergency", "savings", "advances", "legal", "cyber", "retirement", "family", "career"] as const;
export type SectionId = (typeof SECTION_IDS)[number];
/** Tabs of the member center: the overview, the nine sections the backend links to (#insurance ...), and privacy. */
export type TabId = "overview" | SectionId | "privacy";
export const TABS: { id: TabId; label: string }[] = [
  { id: "overview", label: "Overview" }, { id: "insurance", label: "Insurance" }, { id: "emergency", label: "Emergency help" },
  { id: "savings", label: "Savings" }, { id: "advances", label: "Safety Net advances" }, { id: "legal", label: "Legal" },
  { id: "cyber", label: "Cyber safety" }, { id: "retirement", label: "Retirement" }, { id: "family", label: "Family" },
  { id: "career", label: "Career" }, { id: "privacy", label: "Privacy & consents" },
];
/** Hash links the backend sends that are not tab ids. */
const ALIASES: Record<string, TabId> = { assistance: "emergency", grants: "emergency", advance: "advances" };
export function tabFromHash(hash: string): TabId {
  const id = hash.replace(/^#/, "");
  if (TABS.some((t) => t.id === id)) return id as TabId;
  return ALIASES[id] ?? "overview";
}

// ------------------------------------------------------------------------------------------------- overview
export type Tone = "good" | "neutral" | "warn";
export type Plan = "free" | "plus" | "pro";
export const PLAN_LABEL: Record<Plan, string> = { free: "Basic", plus: "Plus", pro: "Pro" };
export type Membership = { plan: Plan; tier: string; benefits: Record<string, boolean> };
export type SectionStatus = { id: SectionId; title: string; status: string; tone: Tone };
export type WalletCard = {
  id: "coverage" | "savings" | "advance" | "grants" | string; label: string;
  kind: "coverage" | "member_money" | "debt" | "grant"; count?: number; cents?: number; note: string;
};
export type NextStep = { label: string; href: string };
export type ScoreComponent = { code: string; label: string; points: number; max: number; reason: string; next: NextStep | null };
export type SafetyScore = { score: number; components: ScoreComponent[]; usedFor: string; month: string };
export type ScoreHistory = { available: boolean; months: { month: string; score: number }[] };
export type Alert = {
  id: string; kind: string; severity: "low" | "medium" | "high"; title: string; body: string; read: boolean;
  source?: string; createdAt: string;
};
export type SponsoredProgram = {
  id: string; name: string; description: string; category: string; productName: string; qualifies: boolean;
  neededCents: number; verified90dCents: number; offeredWhereYouLive: boolean; enrollment: Enrollment | null; disclosure: string;
};
export type CatalogSection = { id: SectionId; title: string; summary: string; phase: number; partner: string };
export type Overview = {
  membership: Membership; sections: SectionStatus[]; wallet: WalletCard[]; walletNote: string; safetyScore: SafetyScore;
  advance: { eligible: boolean; limitCents: number; tier: string; reasons: string[] };
  alerts: Alert[]; sponsored: SponsoredProgram[]; settlement: "simulated"; notice: string; sectionsCatalog: CatalogSection[];
};
export type EntitlementRow = { key: string; label: string; tiers: Record<Plan, boolean>; perYear?: Record<Plan, number> };
export type Entitlements = {
  plan: Plan; tier: string; benefits: Record<string, boolean>; legalConsultsPerYear: number; table: EntitlementRow[];
};

// ------------------------------------------------------------------------------------------------- consents
export type Disclosure = { id: string; kind: string; version: string; title: string; text: string; hash: string; accepted: boolean };
export type Consent = {
  id: string; kind: string; docId: string; docVersion: string; hash: string; live: boolean; grantedAt: string;
  revokedAt?: string; superseded?: boolean; createdAt: string;
};
/** The disclosure document a consent kind refers to: `data_sharing:<partner>` uses the data_sharing document. */
export const docIdFor = (kind: string) => (kind.startsWith("data_sharing:") ? "data_sharing" : kind.replace(/^disclosure:/, ""));
/** "sandbox_bank" -> "Sandbox bank". The API names partners only on the records that use them. */
export const partnerLabel = (slug: string) => {
  const words = slug.replace(/[_-]+/g, " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : slug;
};
export function consentLabel(kind: string, disclosures: Disclosure[]): string {
  if (kind.startsWith("data_sharing:")) return `Share the details a request needs with ${partnerLabel(kind.slice(13))}`;
  return disclosures.find((d) => d.kind === kind)?.title ?? partnerLabel(kind.replace(/^disclosure:/, ""));
}

// ------------------------------------------------------------------------------------------------- profile
export type Profile = {
  country: string; region: string; occupation: string; ageBand: string; workSetting: string; workVehicle: boolean;
  dependents: number; monthlyExpensesCents: number; id?: string; updatedAt?: string;
};
export const OCCUPATIONS: Record<string, string> = {
  developer: "Software developer", designer: "Designer", writer: "Writer", marketer: "Marketer", consultant: "Consultant",
  video: "Video and audio", virtual_assistant: "Virtual assistant", other: "Other",
};
export const AGE_BANDS = ["18-29", "30-39", "40-49", "50-59", "60+"] as const;
export const WORK_SETTINGS: Record<string, string> = { remote: "Remote", onsite: "On site", mixed: "Mixed" };

// ------------------------------------------------------------------------------------------------- insurance
export type CoverageOption = { key: string; label: string; limitCents: number; basePremiumCents: number; deductibleCents: number };
export type Product = {
  id: string; code: string; category: string; categoryLabel: string; name: string; options: CoverageOption[]; manual: boolean;
  requires: Record<string, unknown>; jurisdictions: string[]; waitingDays: number; exclusions: string; partner: string;
  partnerName: string; commissionDisclosed: boolean; premiumCollection: "direct" | "agency_bill" | string; simulated: boolean;
  indicativePremiumCents: number;
};
export type Category = { id: string; label: string; protects: string; sponsorable: boolean; section: "insurance" | "family" | "cyber" | string };
export type ProductsResponse = {
  profile: Profile; recommended: string[]; categories: Category[]; products: Product[]; needsProfile: boolean;
  disclosure: { id: string; version: string; title: string; text: string };
};
export type Coverage = { option: string; label: string; limitCents: number; deductibleCents: number };
export type Quote = {
  id: string; productId: string; productName: string; category: string; partner: string; partnerName: string; option: string;
  coverage: Coverage; premiumCents: number; period: string; partnerQuoteRef: string; expiresAt: string;
  status: "received" | "used" | "expired"; waitingDays: number; createdAt: string;
};
export type CoverageState = { state: "active" | "scheduled" | "pending" | "not_covered"; label: string; covered: boolean };
export type EnrollmentStatus = "submitted" | "pending_provider" | "active" | "cancel_requested" | "cancelled" | "lapsed" | "expired" | "rejected";
export type Enrollment = {
  id: string; kind: "personal" | "sponsored"; productId: string; productName: string; category: string; partner: string;
  partnerName: string; quoteId: string | null; premiumCents: number; period: string; coverage: Coverage;
  premiumCollection: "direct" | "agency_bill" | "sponsored" | string; manual: boolean; status: EnrollmentStatus;
  open?: boolean; applicationRef: string | null; providerRef: string | null; effectiveDate: string | null; expiresOn: string | null;
  renewalDate: string | null; endsOn?: string | null; reason?: string; lastError: string; sponsoredProgramId?: string;
  history: { status: string; at: string; source: string }[]; createdAt: string; coverageState?: CoverageState;
};
export type ClaimStatus = "unavailable" | "submitted" | "under_review" | "decided" | "closed";
export type Claim = {
  id: string; enrollmentId: string; partner: string; partnerName: string; productName: string; kind: string; incidentDate: string;
  description: string; amountCents: number; status: ClaimStatus; partnerClaimRef: string | null;
  decision: "" | "approved" | "partially_approved" | "denied" | "not_accepted"; insurerPaidCents: number; note?: string; createdAt: string;
  /** How many supporting files are attached (stored encrypted, readable by the member and authorised staff). */
  documents?: number;
  /** The member's own attachments (label, size): downloadable at claimFileUrl(id). */
  files?: { id: string; label: string; mime: string; size: number }[];
};
/** A supporting file on a claim or an assistance request, without its body. */
export type SupportingDocument = {
  id: string; label: string; mime: string; ext: string; size: number; claimId?: string | null; applicationId?: string | null;
  encrypted: boolean; createdAt: string;
};
/** Claims share the assistance document rules: PDF, PNG or JPEG, 2 MB each (backend insurance.MAX_CLAIM_DOCS = 5). */
export const MAX_CLAIM_DOCS = 5;
/** Claims the member can still add files to: the insurer hasn't decided yet. */
export const claimOpenForDocuments = (c: Claim) => c.status === "unavailable" || c.status === "submitted" || c.status === "under_review";
export type InsuranceDocument = { id: string; enrollmentId: string; partner: string; name: string; kind: string; issuedAt: string; createdAt: string };
export type Premium = {
  id: string; enrollmentId: string; partner: string; period: string; amountCents: number;
  collectedBy: "autogig_agency_bill" | "partner_direct" | "platform_sponsored" | string; remitted: boolean; createdAt: string;
};
export type InsuranceRecords = { quotes: Quote[]; enrollments: Enrollment[]; claims: Claim[]; documents: InsuranceDocument[]; premiums: Premium[] };
export const CLAIM_KINDS: Record<string, string> = {
  injury: "Injury", illness: "Illness", liability: "A claim made against me", property: "Damage to or loss of property",
  cyber: "Cyber incident", other: "Something else",
};
export const CLAIM_STATUS: Record<ClaimStatus, string> = {
  unavailable: "Waiting to be sent to the insurer", submitted: "Sent to the insurer", under_review: "The insurer is reviewing it",
  decided: "The insurer decided", closed: "Closed",
};
export const CLAIM_DECISION: Record<string, string> = {
  approved: "Approved by the insurer", partially_approved: "Partly approved by the insurer", denied: "Denied by the insurer",
  not_accepted: "Not accepted by the insurer",
};
/** Personal plans carry the backend's coverageState. A sponsored enrollment listed under a program doesn't, so its label
 * never claims cover: the Insurance tab shows the insurer-confirmed state. */
export const PENDING_LABEL: Record<string, string> = {
  submitted: "Sending to the insurer", pending_provider: "Waiting for the insurer: not covered yet",
  rejected: "Not accepted by the insurer", cancelled: "Cancelled", lapsed: "Lapsed", expired: "Expired",
  cancel_requested: "Cancellation requested", active: "Insurer answered: see Insurance for dates",
};
export const claimFileUrl = (id: string) => `${BASE}/insurance/claim-files/${encodeURIComponent(id)}`;
export const documentUrl = (id: string) => `${BASE}/insurance/documents/${encodeURIComponent(id)}`;
export const FAMILY_CATEGORIES = ["health", "dental", "vision", "life", "dependent", "paid_family_leave"];

// ------------------------------------------------------------------------------------------------- advances
export type RankingComponent = { code: string; label: string; points: number; max: number; reason: string };
export type Signal = { code: string; label: string; severity: "low" | "medium" | "high" | "critical"; detail: string };
export type EarningsMonth = { month: string; platformOrders: number; cardPayments: number; poolPaid: number; total: number };
export type EarningsSummary = {
  total12Cents: number; avgMonthly12Cents: number; avgActiveMonthCents: number; monthsWithIncome12: number;
  monthsSinceLastIncome: number | null; lastIncomeMonth: string | null; firstIncomeMonth: string | null; items12: number;
  volatilityPermille: number; currentMonthCents: number; currentVsPriorAvgBps: number; poolCounterparties: number;
  topCounterpartyShareBps: number;
};
export type Excluded = { manualPayLinkCents: number; poolPendingCents: number; poolNewCounterpartyCents: number; poolRelatedCounterpartyCents: number };
export type Assessment = {
  product: "income_bridge"; eligible: boolean; reasons: string[];
  ranking: { tier: "A" | "B" | "C" | "D"; label: string; points: number; components: RankingComponent[] };
  signals: Signal[]; manualReview: boolean; limitCents: number;
  limitBasis: { byIncomeCents: number; byAffordabilityCents: number; productMaxCents: number; facilityCapCents: number; multiplierBps: number };
  feeBps: number; maxInstallments: number; deferralDays: number[];
  earnings: { months: EarningsMonth[]; sources: Record<string, string>; summary: EarningsSummary; excluded: Excluded; asOf: string };
  verificationLevel: number; repayment: { repaid: number; defaulted: number; lateNow: number; extended: number };
  settlement: "simulated"; notice: string; separateFromInsurance: string;
};
export type AdvanceQuote = {
  amountCents: number; feeBps: number; feeCents: number; totalCents: number; installments: number; installmentCents: number[];
  firstDueDays: number; everyDays: number; extensionDays: number; extensionsAllowed: number; lateFeeCents: number;
  earlyRepaymentCostCents: number; defaultAfterDays: number;
};
export type AdvanceQuoteResponse = { eligible: boolean; limitCents: number; quote: AdvanceQuote };
export type AdvanceOffer = {
  principalCents: number; feeBps: number; feeTotalCents: number; installments: number; totalRepayableCents: number;
  installmentDays: number; firstDueDays?: number; expiresAt: string; grade: string;
};
export type AdvanceAppStatus = "submitted" | "offered" | "declined" | "accepted" | "rejected" | "withdrawn" | "expired";
export type AdvanceApplication = {
  id: string; title: string; description: string; requestedCents: number; preferredInstallments: number; status: AdvanceAppStatus;
  offer: AdvanceOffer | null; decision: { by?: string; note?: string; at?: string } | null; createdAt: string;
  termsRequested?: AdvanceQuote; assessment?: { tier: string; points: number; limitCents: number; feeBps: number; signals: string[] };
};
export type ScheduleItem = { n: number; dueAt: string; principalCents: number; feeCents: number; principalPaidCents: number; feePaidCents: number };
export type AdvanceAgreement = {
  id: string; applicationId: string; title: string; grade: string; principalCents: number; feeBps: number; feeTotalCents: number;
  status: "active" | "late" | "repaid" | "defaulted" | "cancelled"; schedule: ScheduleItem[];
  repayments: { id: string; amountCents: number; principalCents: number; feeCents: number; at: string }[];
  disbursed: boolean; writtenOffCents: number; acceptedAt: string; extensions?: { at: string; days: number; reason: string | null }[];
};
export type AdvancesResponse = { assessment: Assessment; applications: AdvanceApplication[]; agreements: AdvanceAgreement[] };
export const installmentOpen = (i: ScheduleItem) => i.principalCents + i.feeCents - i.principalPaidCents - i.feePaidCents;
export const agreementOpen = (a: AdvanceAgreement) => a.schedule.reduce((s, i) => s + installmentOpen(i), 0);
type Variant = "success" | "warning" | "destructive" | "secondary" | "default";
export const ADVANCE_APP_LABELS: Record<AdvanceAppStatus, { label: string; variant: Variant }> = {
  submitted: { label: "In review", variant: "warning" }, offered: { label: "Offer ready", variant: "default" },
  declined: { label: "Not approved", variant: "destructive" }, accepted: { label: "Accepted", variant: "success" },
  rejected: { label: "You declined the offer", variant: "secondary" }, withdrawn: { label: "Withdrawn", variant: "secondary" },
  expired: { label: "Expired", variant: "secondary" },
};
export const EXCLUDED_LABELS: Record<keyof Excluded, { label: string; why: string }> = {
  manualPayLinkCents: { label: "Payments you marked paid by hand", why: "Self-reported, so not verified by a marketplace or card processor." },
  poolPendingCents: { label: "Pool milestones approved but not paid yet", why: "Only money actually paid counts." },
  poolNewCounterpartyCents: { label: "Pool income from newly created accounts", why: "New paying accounts are left out to prevent made-up income." },
  poolRelatedCounterpartyCents: { label: "Pool income from related accounts", why: "The paying account shares a private email domain with yours." },
};

// ------------------------------------------------------------------------------------------------- assistance
export type AssistanceStatus = "submitted" | "approved" | "paying" | "paid" | "payout_failed" | "declined" | "withdrawn" | "expired";
export type AssistanceRequest = {
  id: string; kind: string; kindLabel: string; amountCents: number; description: string; status: AssistanceStatus;
  documents: number; decisionNote?: string; createdAt: string; paidAt?: string;
};
export type AssistanceResponse = {
  eligibility: { eligible: boolean; reasons: string[]; kinds: Record<string, { label: string; maxCents: number }>; grantsPaid12m: number };
  requests: AssistanceRequest[];
};
export const ASSISTANCE_LABELS: Record<AssistanceStatus, { label: string; variant: Variant }> = {
  submitted: { label: "In review", variant: "warning" }, approved: { label: "Approved: payment being prepared", variant: "default" },
  paying: { label: "Being paid", variant: "default" }, paid: { label: "Paid", variant: "success" },
  payout_failed: { label: "Payment failed: retrying", variant: "warning" }, declined: { label: "Not approved", variant: "destructive" },
  withdrawn: { label: "Withdrawn", variant: "secondary" }, expired: { label: "Review window closed", variant: "secondary" },
};
export const MAX_GRANTS_12M = 2;
export const ASSISTANCE_MIN_CENTS = 5000;
export const MAX_DOCS = 3;
export const MAX_DOC_BYTES = 2 * 1024 * 1024;
export const DOC_ACCEPT = "application/pdf,image/png,image/jpeg";
export const DOC_TYPES = ["application/pdf", "image/png", "image/jpeg"];

// ------------------------------------------------------------------------------------------------- savings
export type Pocket = "emergency" | "long_term" | "tax";
export const POCKETS: Pocket[] = ["emergency", "long_term", "tax"];
export const POCKET_LABEL: Record<Pocket, string> = { emergency: "Emergency", long_term: "Long-term", tax: "Tax set-aside" };
export type SavingsTransfer = {
  id: string; source: string; pocket: Pocket; amountCents: number; direction: "in" | "out";
  /** `processing`: the bank accepted it and settles later; `returned`: the bank sent it back (nothing moved). */
  status: "pending" | "processing" | "settled" | "returned" | "failed" | "refused"; error?: string; createdAt: string; returnedAt?: string;
};
export const TRANSFER_STATUS: Record<SavingsTransfer["status"], { label: string; variant: Variant }> = {
  pending: { label: "In progress", variant: "secondary" }, processing: { label: "Processing at the bank", variant: "warning" },
  settled: { label: "Done", variant: "success" }, returned: { label: "Returned by the bank", variant: "destructive" },
  failed: { label: "Failed", variant: "destructive" }, refused: { label: "Refused by the bank", variant: "destructive" },
};
export type Savings = {
  linked: boolean; partner: string | null; paused: boolean; rules: Record<Pocket, number>; pocketsCents: Record<Pocket, number>;
  totalCents: number; transfers: SavingsTransfer[];
  /** Per pocket, deposits minus withdrawals the bank hasn't settled yet. Not part of pocketsCents until they settle. */
  processingCents?: Record<Pocket, number>; taxGuide: string; custody: string; settlement: "simulated"; notice: string;
};

// ------------------------------------------------------------------------------------------------- legal
export type LegalService = { id: string; label: string; minutes: number; listPriceCents: number };
export type LegalRequest = {
  id: string; service: string; serviceLabel: string; summary: string; reference: string;
  status: "scheduling" | "scheduled" | "completed" | "cancelled" | string; nextStep?: string | null; included: boolean;
  memberPriceCents: number; createdAt: string;
};
export type Legal = {
  partner: { slug: string; name: string }; services: LegalService[]; includedPerYear: number; usedThisYear: number;
  memberPricing: boolean; templates: { id: string; label: string }[]; notice: string; requests: LegalRequest[];
};
export type Templates = { templates: { id: string; label: string; body: string }[]; notice: string };
export const LEGAL_STATUS: Record<string, { label: string; variant: Variant }> = {
  scheduling: { label: "Being scheduled", variant: "warning" }, scheduled: { label: "Scheduled", variant: "default" },
  completed: { label: "Completed", variant: "success" }, cancelled: { label: "Cancelled", variant: "secondary" },
};

// ------------------------------------------------------------------------------------------------- cyber
export type Risk = "none" | "low" | "medium" | "high";
export type Finding = { code: string; severity: "low" | "medium" | "high"; label: string; why?: string };
export type LinkCheck = { host: string; registeredDomain?: string; risk: Risk; findings: Finding[]; notice: string };
export type MessageCheck = { risk: Risk; findings: Finding[]; links: LinkCheck[]; stored: boolean; notice: string };
export type ClientCheck = { risk: Risk; findings: Finding[]; notice: string; stored: boolean };
export type IncidentStep = { n: number; text: string; done: boolean };
export type Incident = {
  id: string; kind: string; kindLabel: string; description: string; lostCents: number; status: "open" | "resolved";
  steps: IncidentStep[]; assistanceSuggested: boolean; createdAt: string; resolvedAt?: string;
};
export type Cyber = {
  incidents: Incident[]; monitoring: { enrolled: boolean; partner: string | null; since: string | null; available: boolean };
  incidentKinds: { id: string; label: string }[];
};
export type RecoveryGuide = { id: string; label: string; steps: string[] }[];
export const RISK_LABEL: Record<Risk, { label: string; variant: Variant }> = {
  none: { label: "No common warning signs found", variant: "secondary" }, low: { label: "A few warning signs", variant: "default" },
  medium: { label: "Warning signs", variant: "warning" }, high: { label: "Strong warning signs", variant: "destructive" },
};

// ------------------------------------------------------------------------------------------------- retirement and career
export type RetirementLink = { id: string; partner: string; accountType: string; reference: string; status: string | null; createdAt: string };
export type Retirement = {
  provider: { slug: string; name: string }; accountTypes: { id: string; label: string; about: string }[]; links: RetirementLink[];
  avgMonthlyIncomeCents: number; plan: { rateBps: number; monthlyCents: number; yearlyCents: number }[]; notice: string; simulated: string;
};
export type Career = {
  stage: "steady" | "gap" | "long_gap" | "starting"; monthsSinceLastIncome: number | null; monthsWithIncome12: number; openSpecs: number;
  openSpecsNotBid: number; steps: { id: string; label: string; detail: string; href: string | null }[];
  support: { id: string; label: string; href: string }[];
};
export const CAREER_STAGE: Record<Career["stage"], { label: string; about: string }> = {
  steady: { label: "Income steady", about: "You had verified income this month. Keep your pipeline full." },
  gap: { label: "Income gap", about: "No verified income for a short while. These steps help you get work back." },
  long_gap: { label: "Long gap", about: "It has been a while since your last verified income. A reset of your offer can help." },
  starting: { label: "Getting started", about: "No verified income yet. These steps help you land the first projects." },
};

// ------------------------------------------------------------------------------------------------- staff
export type Readiness = Record<string, boolean | { done: boolean; reference?: string; by?: string; at?: string } | null>;
export type AdminPartner = {
  slug: string; name: string; kind: string; status: "sandbox" | "active" | "suspended" | string; capabilities: string[];
  adapter: string; commissionBps: number; premiumCollection: string | null; liveAllowed: boolean; liveBlockers: string[];
  readiness: Readiness; health: { calls: number; failed: number };
};
export const readinessDone = (v: Readiness[string]) => v === true || (typeof v === "object" && v !== null && v.done);
export type Allocation = {
  id: string; pool: string; program: string; principalCents: number;
  status: "pending_approval" | "deploying" | "deployed" | "returning" | "returned" | "rejected" | "failed" | string;
  note: string; requestedBy: { id: string; email: string }; createdAt: string; approvalId?: string; returnedCents?: number | null;
  deployedAt?: string; returnedAt?: string; reason?: string;
};
export type FacilityLimits = { max_nav_bps: number; cap_cents: number; pool_reserve_bps: number; member_cap_bps: number };
export type Liquidity = {
  settlement: "simulated"; liveTransfers: boolean; notice: string;
  facility: { id: string; pool: string; program: string; status: "active" | "paused"; limits: FacilityLimits };
  pool: { navCents: number; liquidCents: number; exposureBps: number; headroomCents: number };
  book: {
    cashCents: number; reservedCents: number; outstandingCents: number; feesCents: number; lossesCents: number; disbursedCents: number;
    repaymentsCents: number; agreements: Record<string, number>; ledgerCheck: boolean; drawnCents: number; reserveNeededCents: number;
    availableForOffersCents: number; memberCapCents: number; utilizationBps: number;
  };
  allocations: Allocation[]; alerts: string[];
  integrity: { facilityMatchesAllocations: boolean; allocationsMatchPool: boolean; bookMatchesRecords: boolean }; ok: boolean;
};
export type ProtectionApproval = {
  id: string; kind: string; status: string; summary: string; amountCents: number | null; required: number;
  decisions?: { decision: string; note: string; at: string }[]; createdAt: string; expiresAt?: string;
};
export type SponsoredProgramRow = {
  id: string; name: string; description: string; productId: string; productName: string; category: string; partner: string;
  option: string; rule: Record<string, number>; monthlyBudgetCents: number;
  status: "pending_approval" | "active" | "paused" | "rejected" | "ended" | string; createdAt: string;
};
export type AdminDashboard = {
  settlement: "simulated"; liveApproved: boolean; funds: Record<string, Record<string, number>>;
  fundCatalog: Record<string, { label: string; custody: string; note: string }>;
  ledger: { ok: boolean; entries: number; headSeq: number; problems: string[] };
  counts: Record<string, number>;
  commissions: { expectedCents: number; receivedCents: number; variance: number; outstanding: number;
    byPartner: { partner: string; expectedCents: number; receivedCents: number }[] };
  assistance: { cashCents: number; reservedCents: number; paidCents: number; fundedCents: number; monthlyBudgetCents: number;
    grantedThisMonthCents: number; month: string };
  sponsoredPrograms: SponsoredProgramRow[]; liquidity: Liquidity; partners: AdminPartner[]; approvals: ProtectionApproval[];
};
export type ReconcileIssue = {
  kind: string; subject: string; detail: string; severity: "low" | "medium" | "high" | "critical" | string;
  /** Issues from an imported partner statement carry the statement they came from. */
  source?: "partner_statement"; statement?: string; partner?: string; period?: string; line?: number | null;
};
export type Reconcile = { ok: boolean; issues: ReconcileIssue[]; checkedAt: string };

// ------------------------------------------------------------------------------------------------- staff console records
export const ENROLLMENT_STATUSES: EnrollmentStatus[] = ["submitted", "pending_provider", "active", "cancel_requested", "cancelled", "lapsed", "expired", "rejected"];
/** Statuses an override can only record with the insurer's policy reference and effective date (admin.override_enrollment). */
export const NEEDS_POLICY_REF: EnrollmentStatus[] = ["active", "cancel_requested"];
export const OVERRIDE_MIN_REASON = 15;
export type AdminEnrollment = Enrollment & { userId: string; overrideReason?: string; overrideBy?: string; updatedAt?: string };
export type AdminClaim = Omit<Claim, "description"> & { userId: string; description?: string; updatedAt?: string };
export type AdminClaimDetail = { claim: AdminClaim; documents: SupportingDocument[]; enrollment: AdminEnrollment | null };
export type AdminProduct = {
  id: string; productId: string; partner: string; code: string; category: string; name: string; description: string;
  options: CoverageOption[]; manual: boolean; jurisdictions: string[] | null; waitingDays: number; exclusions: string;
  status: "active" | "hidden"; source: "seed" | "staff"; version?: number; createdAt?: string; updatedAt?: string;
};
export const PRODUCT_CATEGORIES: Record<string, string> = {
  accident: "Accident insurance", health: "Health insurance", dental: "Dental insurance", vision: "Vision insurance",
  disability_short: "Short-term disability", disability_long: "Long-term disability", income_protection: "Income protection",
  life: "Life insurance", occupational_accident: "Occupational accident", professional_liability: "Professional liability (E&O)",
  general_liability: "General liability", cyber_liability: "Cyber liability", equipment: "Business equipment",
  commercial_auto: "Commercial auto",
};
export type StatementResult = "matched" | "mismatch" | "unmatched" | "unreadable";
export type StatementLine = {
  n: number; type: string; reference: string; amountCents: number | null; period: string; status: string; problem?: string;
  result?: StatementResult; recordId?: string;
};
export type StatementIssue = { kind: string; subject: string; detail: string; severity: string; line?: number | null };
export type StatementSummary = {
  lines: number; matched: number; mismatch: number; unmatched: number; unreadable: number; issues: number;
  totalsCents: Record<string, number>;
};
export type PartnerStatement = {
  id: string; partner: string; period: string; format: "csv" | "jsonl"; superseded: boolean; supersedes: string | null;
  supersededAt?: string; summary: StatementSummary; importedBy?: string; simulated?: boolean; createdAt: string;
  lines?: StatementLine[]; issues?: StatementIssue[]; duplicate?: boolean;
};
/** Statement files: CSV with a header row, or one JSON object per line (backend statements.MAX_BYTES). */
export const STATEMENT_MAX_BYTES = 2 * 1024 * 1024;
export const STATEMENT_RESULT: Record<StatementResult, { label: string; variant: Variant }> = {
  matched: { label: "Matched", variant: "success" }, mismatch: { label: "Differs", variant: "warning" },
  unmatched: { label: "Not in our records", variant: "destructive" }, unreadable: { label: "Unreadable", variant: "secondary" },
};
export type LedgerEntry = {
  seq: number; at: string; fund: string; kind: string; memo: string; lines: { account: string; amount: number }[];
  refs: Record<string, unknown>; idem: string | null; settlement: string; hash: string; prevHash: string;
};
export type PartnerCall = {
  id: string; partner: string; operation: string; status: "ok" | "refused" | "unavailable" | string; error: string;
  latencyMs: number; simulated: boolean; userId: string | null; createdAt: string;
};
/** The rules-based assessment a Safety Net advance application was made with (funding.assessment_for_reviewer). */
export type ReviewerAssessment = {
  id: string; userId: string; product: string; tier: string; points: number; components: RankingComponent[]; signals: Signal[];
  limitCents: number; limitBasis: Record<string, number>; feeBps: number; summary: Record<string, number | string | null>;
  excluded: Record<string, number>; verificationLevel: number; narrative?: { text: string; source: "model" | "template"; template?: string };
  createdAt: string;
};
export const adminDocumentUrl = (id: string) => `${BASE}/admin/assistance/documents/${encodeURIComponent(id)}`;
export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
export const APPROVAL_KIND_LABEL: Record<string, string> = {
  income_bridge: "Safety Net advance", assistance_grant: "Assistance grant", liquidity_allocation: "Liquidity draw",
  sponsored_program: "Sponsored program",
};
export const COUNT_LABELS: Record<string, string> = {
  enrollmentsActive: "Insurer-confirmed plans", enrollmentsPending: "Plans waiting for the insurer", claimsOpen: "Open claims",
  assistanceOpen: "Open assistance requests", legalRequests: "Legal requests", incidentsOpen: "Open security incidents",
  savingsAccounts: "Linked savings accounts", monitoring: "Identity monitoring members",
};
/** Event types the sandbox partners can send (backend/app/protection/events.py), with a starting payload. */
export const EVENT_TEMPLATES: Record<string, Record<string, unknown>> = {
  "insurance.policy.issued": { application_ref: "", provider_ref: "SIMPOL-0001", effective_date: "", expires_on: "", documents: [{ ref: "DOC-1", name: "Policy certificate", kind: "certificate" }] },
  "insurance.policy.rejected": { application_ref: "", reason: "Outside the insurer's appetite" },
  "insurance.policy.renewed": { provider_ref: "", expires_on: "", renewal_date: "" },
  "insurance.policy.cancelled": { provider_ref: "", effective_date: "" },
  "insurance.policy.lapsed": { provider_ref: "", reason: "Premium not paid" },
  "insurance.premium.paid": { provider_ref: "", period: "", amount_cents: 0 },
  "insurance.commission.paid": { reference: "", amount_cents: 0 },
  "insurance.claim.updated": { claim_ref: "", status: "decided", decision: "approved", insurer_paid_cents: 0, note: "" },
  "legal.request.updated": { reference: "", status: "scheduled" },
  "identity.alert": { reference: "", severity: "medium", summary: "Your email appeared in a new data breach" },
  "payout.settled": { reference: "" },
  "payout.failed": { reference: "" },
};

// ------------------------------------------------------------------------------------------------- formatting
/** Dollars typed by a member -> integer cents, or null. `allowZero` for "0 if you don't know yet" fields. */
export function parseCents(value: string, { allowZero = false } = {}): number | null {
  const text = value.replace(/[$,\s]/g, "");
  if (!text || !/^\d*(\.\d{0,2})?$/.test(text)) return null;
  const n = Number(text);
  if (!Number.isFinite(n) || n < 0 || (!allowZero && n === 0)) return null;
  return Math.round(n * 100);
}
/** "12.5" (percent typed by a member) -> 1250 basis points, or null. */
export function parseBps(value: string): number | null {
  const text = value.replace(/[%\s]/g, "");
  if (!text || !/^\d*(\.\d{0,2})?$/.test(text)) return null;
  return Math.round(Number(text) * 100);
}
export const bpsToPercentInput = (bps: number) => String(bps / 100);
/** Date for display. A bare YYYY-MM-DD (policy dates) is a calendar day, never shifted by the viewer's time zone. */
export function day(value?: string | null): string {
  if (!value) return "—";
  const bare = /^\d{4}-\d{2}-\d{2}$/.test(value);
  const d = new Date(bare ? `${value}T00:00:00Z` : value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric", ...(bare ? { timeZone: "UTC" } : {}) });
}
export function monthLabel(month: string): string {
  const d = new Date(`${month}-01T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? month : d.toLocaleDateString("en-US", { year: "numeric", month: "short", timeZone: "UTC" });
}
export const currentMonth = () => new Date().toISOString().slice(0, 7);
export const today = () => new Date().toISOString().slice(0, 10);

// ------------------------------------------------------------------------------------------------- data
export type Resource<T> = { data: T | null; status: number; loaded: boolean; refresh: () => void };

async function read<T>(path: string): Promise<{ status: number; data: T | null }> {
  try {
    const res = await apiFetch(path);
    return { status: res.status, data: res.ok ? ((await res.json()) as T) : null };
  } catch {
    return { status: 0, data: null };
  }
}

/**
 * GET one protection endpoint and keep its HTTP status (404 = center switched off, 403 = not invited). `version` comes
 * from the center: bumping it refetches every mounted resource after an action. A failed refetch keeps the last data.
 */
export function useProtectionGet<T>(path: string | null, version = 0): Resource<T> {
  const [tick, setTick] = React.useState(0);
  const [state, setState] = React.useState<{ data: T | null; status: number; loaded: boolean }>({
    data: null, status: 0, loaded: !API_URL || !path,
  });
  React.useEffect(() => {
    if (!API_URL || !path) return;
    let cancelled = false;
    void read<T>(path).then((result) => {
      if (cancelled) return;
      setState((prev) => (result.status === 0 && prev.data !== null ? prev : { ...result, loaded: true }));
    });
    return () => { cancelled = true; };
  }, [path, tick, version]);
  const refresh = React.useCallback(() => setTick((t) => t + 1), []);
  return { ...state, refresh };
}
