import { LegalPage } from "@/components/marketing/legal-page";

export default function AiDisclosurePage() {
  return (
    <LegalPage title="AI Disclosure" updated="December 13, 2026">
      <p>This page describes how artificial intelligence is used on AutoGig.</p>
      <h2>Where AI is used</h2>
      <p>
        AI helps draft proposals, gig listings, messages and outreach, and answers questions in the AutoBot help chat.
        Drafts can be wrong: check facts, prices and timelines before you send anything. You review and approve what
        is sent. Some automation features are still in beta and only simulate their steps.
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
      <h2>Limits</h2>
      <p>AI output is not professional, legal or financial advice. No real money is moved by any AI feature.</p>
    </LegalPage>
  );
}
