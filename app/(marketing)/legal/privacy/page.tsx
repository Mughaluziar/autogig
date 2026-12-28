import { PrivacyVersionNotice } from "@/components/marketing/privacy-version-notice";
import Link from "next/link";
import { LegalPage } from "@/components/marketing/legal-page";

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy Policy" updated="December 20, 2026">
      <p>
        This Privacy Policy describes what AutoGig stores about you and what you can do with it. It is a draft
        that has not been reviewed by a lawyer; the descriptions below match how the product works today.
      </p>
      <h2>1. What we collect</h2>
      <p>
        Your account details (name, email, role, company, an optional profile), the work you create in the app
        (workspace, gigs, proposals, saved bids, settings, API key names), emails you forward to your AutoGig
        inbox address, the contracts, bids and recorded payouts you share with other users, and a record of the
        Terms and Privacy Policy versions you accepted and when. We set two cookies, a session cookie and a CSRF
        cookie, that are needed to keep you signed in. We do not install advertising or analytics trackers.
      </p>
      <h2>2. How we use it</h2>
      <p>
        To run your account, match and draft proposals, coordinate freelancers and agencies, and keep the service
        secure. Some drafts are written by an AI provider (section 3). Nothing is sent to a marketplace or client for
        you: every draft is reviewed and sent by you.
      </p>
      <h2>3. Who else receives data</h2>
      <p>
        Service providers process data for us: the database host (MongoDB Atlas), the API and web hosts (Render,
        Vercel), AI providers (Groq for drafting; Groq, OpenAI or Google for the AutoBot help chat, when it is switched on), an email provider for account emails, and, only if the
        operator turns it on, Stripe for card payments, Sentry for error reports and an inbound email provider.
        Some of these are in other countries. Other users see only what the product shows them, for example a
        freelancer&apos;s name on a contract with an agency.
      </p>
      <PrivacyVersionNotice />
      <h3>What is sent to Groq for AI drafting</h3>
      <ul>
        <li>
          <strong>Inbox replies:</strong> the platform name, the message subject and up to 2,500 characters of the
          message, and the tone. Not the sender&apos;s name or address, and not your name. This happens when you ask for a
          draft, or on a schedule if you have set the Closer agent in Agent Fleet running (it is paused until you do;
          &quot;Resume all&quot; starts it too).
        </li>
        <li>
          <strong>Proposals and bids</strong> (when you ask, or when your running Writer agent drafts them): the job
          title, description and platform, your skills and tone, and, for Job Radar drafts, the experience,
          availability, hourly rate, country and &quot;about&quot; text from your profile. Not your name. Rules you write
          for the Writer agent are sent as you wrote them.
        </li>
        <li>
          <strong>Agent Fleet Copilot:</strong> when the app cannot act on a typed instruction itself, the instruction and
          your agents&apos; names, settings and last status lines.
        </li>
        <li>
          <strong>Safety Net advances:</strong> when you apply, your ranking, its reasons (including average verified
          income and repayment record), review flags and limit, to write a short explanation for the reviewer. No name,
          email or account ID. The explanation does not decide the outcome.
        </li>
        <li>
          <strong>Agency account tools</strong> (gig listings, outreach and lead ideas, sample data): the service, skills,
          business names and notes typed into them.
        </li>
      </ul>
      <p>
        Before sending message, job, profile and Copilot instruction text we automatically remove names we can
        recognise and things that look like email addresses, phone, card and account numbers, ID and order numbers, links, street addresses,
        wallet addresses, keys and passwords. Prices, dates and the rest of the wording are kept so the draft makes sense.
        Automatic removal is not perfect: a name or identifying detail can get through.
      </p>
      <p>
        Groq&apos;s published terms, as we read them on December 20, 2026, say it does not use inputs or outputs to train
        models without permission, and does not keep request data by default, except that it may log it for reliability
        and abuse monitoring for up to 30 days, or longer if the law requires. See{" "}
        <a href="https://console.groq.com/docs/your-data">Groq&apos;s data page</a>.
      </p>
      <h2>4. AutoBot, the help assistant</h2>
      <p>
        Visitors who are not signed in only see a scripted tour: nothing they click is sent to an AI provider.
        Signed-in users can chat with AutoBot when it is switched on. Each question is sent to our server, which
        forwards to the AI provider only our instructions, the name of the section you are in (for example
        &quot;Job Radar&quot;) and your last few messages from that conversation. We do not send your name, email,
        account ID, page address or records from your account.
      </p>
      <p>
        The provider may be Groq, OpenAI or Google, depending on which the operator switches on.
      </p>
      <p>
        Before forwarding, we automatically remove your own name and company, and things that look like other names,
        street addresses, links, ID numbers, email addresses, phone, account and card numbers, bank and wallet
        identifiers, passwords, keys and money amounts. Automatic removal is not
        perfect, so <strong>do not type sensitive personal or financial information into the chat.</strong>
      </p>
      <p>
        We do not save your chat text on our servers; we keep a count of requests to enforce usage limits, which
        expires within two days. The provider processes the text under its own API terms and may keep it for a
        limited period for abuse monitoring (OpenAI states up to 30 days and that API data is not used for training
        by default; Groq&apos;s terms are summarised in section 3).
      </p>

      <h2>5. Security</h2>
      <p>
        Passwords are stored as one-way hashes. Provider tokens are encrypted with a key held outside the database.
        Sessions can be ended individually or all at once. No system is perfectly secure.
      </p>
      <h2>6. Your rights: download and delete</h2>
      <p>
        You can download your data and delete your account yourself on the{" "}
        <Link href="/dashboard/your-data">Your data</Link> page.
      </p>
      <ul>
        <li><strong>Download:</strong> a JSON file with your own records. It leaves out passwords, key hashes and other people&apos;s data.</li>
        <li>
          <strong>Delete:</strong> deletion is scheduled with a grace period (14 days by default) during which you can
          cancel by signing in. Afterwards your account, workspace, settings, notifications, activity, messages,
          leads, orders and API keys are deleted.
        </li>
        <li>
          <strong>Kept without your name:</strong> contracts, recorded payouts and similar records shared with another
          person or needed for financial records stay for a retention period (set by the operator and to be confirmed
          with a lawyer), with your name replaced by a generic label, then they are removed. Proof that you accepted the
          Terms and a log that a request happened are kept without personal content.
        </li>
        <li>Deletion is refused while there are active contracts, team members or open simulated positions that others depend on.</li>
      </ul>
      <p>Backups made by our database host may keep deleted data for a short time until they expire.</p>
      <h2>7. Contact</h2>
      <p>Contact details for privacy requests will be added before launch.</p>
    </LegalPage>
  );
}
