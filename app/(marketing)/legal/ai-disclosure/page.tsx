import { LegalPage } from "@/components/marketing/legal-page";

export default function AiDisclosurePage() {
  return (
    <LegalPage title="AI Disclosure" updated="December 13, 2026">
      <p>
        AutoGig uses artificial intelligence throughout its workflows. In <strong>Compliance mode</strong>, we
        proactively disclose the use of AI in client communications. This page documents how AI is used across the
        platform.
      </p>
      <h2>Where AI is used</h2>
      <p>
        AI agents assist with lead discovery, proposal drafting, client communication, freelancer coordination,
        quality assurance, and delivery. A human-in-the-loop reviews escalations and approves payouts.
      </p>
      <h2>AutoBot help assistant</h2>
      <p>
        AutoBot answers questions about using the platform. It cannot see your account or take actions, and its
        answers can be wrong. What is sent to the AI provider is described in the{" "}
        <a href="/legal/privacy">Privacy Policy</a>.
      </p>
      <h2>No concealment of AI</h2>
      <p>
        The platform has no mode or setting that hides AI assistance or impersonates a human. Drafts are always
        reviewed and sent by the user, and users are responsible for disclosing AI assistance where the law or
        a marketplace's rules require it.
      </p>
      <h2>Anti-hallucination safeguards</h2>
      <p>
        Retrieval-augmented generation is strictly bounded to verified context. Agents may only reference projects
        that exist in the provided portfolio and never promise delivery timelines without engineering review.
      </p>
      <h2>Human oversight</h2>
      <p>
        Sentiment monitoring automatically escalates frustrated conversations to a human administrator, and all
        capital movements require explicit human approval.
      </p>
    </LegalPage>
  );
}
