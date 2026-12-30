"""Application settings — loaded from environment / .env file."""
from email.utils import parseaddr
from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _is_https_origin(value: str) -> bool:
    try:
        url = urlsplit(value)
        _ = url.port
        return bool(url.scheme == "https" and url.hostname and not url.username and not url.password
                    and url.path in ("", "/") and not any(c in value for c in "?#\\@*")
                    and not any(c.isspace() for c in value))
    except ValueError:
        return False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:3000"

    # Auth — SECRET_KEY signs session tokens. Production refuses to start with
    # the dev default (see validate_for_production).
    secret_key: str = "dev-secret"
    access_token_expire_minutes: int = 60
    # "true"/"false" forces the Secure flag on session cookies; blank = Secure in production or over https.
    cookie_secure: str = ""
    # Requests per minute per client IP. One dashboard page load makes ~25 API calls and offices share an IP.
    rate_limit_per_minute: int = 900
    # Where per-IP request counters live (ratelimit.py): "auto" = MongoDB when configured (shared by every API instance),
    # otherwise process memory. "memory" is for one instance only and needs SINGLE_INSTANCE=true in production.
    rate_limit_backend: str = "auto"
    single_instance: bool = False
    # How many PUBLIC reverse proxies sit in front of the API and each append the address they saw to
    # X-Forwarded-For. Internal addresses (Render's load balancer) and the number of Cloudflare edge entries in
    # TRUSTED_CLOUDFLARE_HOPS are skipped without being counted (app/clientip.py); the client is then the entry that many places from the END of the header.
    # Anything to its left is client-controlled and ignored (so a spoofed header can't dodge the per-IP limits).
    # 1 = the nearest public proxy wrote the client's address. 0 = ignore the header and use the socket peer.
    # Check the shape with GET /api/diag/forwarding (DIAG_FORWARDING=true), see docs/deployment-runbook.md.
    trusted_proxy_hops: int = 1
    # How many Cloudflare edge entries ordinary traffic carries in X-Forwarded-For, to be skipped. EXACTLY that many, never
    # more: a caller's own Cloudflare Worker adds one Cloudflare entry of its own, which must stay the answer. 0 (default)
    # = none are skipped. Set it only to what GET /api/diag/forwarding shows for ordinary requests (app/clientip.py).
    trusted_cloudflare_hops: int = 0
    # Legal document versions recorded when a user accepts them (terms.py). Bump when the text changes so
    # existing users are asked again. "draft-..." means the text has not been reviewed by a lawyer.
    terms_version: str = "draft-2026-11-14"
    privacy_version: str = "draft-2026-12-20"
    # New accounts must accept the Terms and Privacy Policy (versions above); existing and social-sign-in accounts
    # are asked at their next visit.
    require_terms_acceptance: bool = True
    # Data rights (datarights.py): deleting an account is scheduled this many days ahead so a mistaken or
    # malicious request can be cancelled. Financial and contract records that must be kept are retained
    # (personal fields removed) for this many years: a PLACEHOLDER until a lawyer sets the real period.
    deletion_grace_days: int = 14
    financial_retention_years: int = 7
    # An hourly in-process job executes deletions whose grace period has ended and removes retained rows past their
    # retention date. Safe with several instances (every step is idempotent). Off in tests. POST /api/admin/deletions/run does the same on demand.
    deletion_runner: bool = True
    # Hourly late/default/expiry pass for the simulated credit prototype (idempotent, safe on several instances).
    credit_jobs_runner: bool = True
    # Agent Fleet scheduler (app/fleet/service.py): every minute, starts the agents whose schedule is due, inside
    # each user's guardrails. Safe with several instances (an agent is claimed by compare-and-set). Off in tests.
    fleet_runner: bool = True
    # In-process background jobs (app/scheduler.py): Radar alert scan, mailbox sync, order sync, capital jobs and token
    # sync, each on its own interval with a MongoDB lease per job, so several API instances run each job once. Replaces
    # the arq worker (app/queue.py), which still works where one is deployed; run one or the other. Off in tests.
    jobs_runner: bool = True
    # Comma-separated job names the runner skips (see GET /api/system/jobs for the names), e.g. "token_sync".
    # Unset: production holds the jobs that would act on the whole backlog of existing data the first time they run
    # (app/scheduler.py HELD_IN_PRODUCTION). Set it (even to "") to choose yourself.
    jobs_disabled: str | None = None
    # Who may open the simulated money modules (Banking, Marketplace, Capital, Token): "off" = owners only,
    # "invited" = owners and accounts an owner granted access to, "all" = every signed-in user. Production
    # refuses "all" unless ALLOW_PUBLIC_SIMULATED_MODULES=true.
    simulated_modules: str = ""      # blank: "invited" in production, "all" elsewhere
    allow_public_simulated_modules: bool = False
    # Edge proof (edge.py): the shared secret the Vercel middleware signs proxied requests with. Both servers need
    # the same value (never a NEXT_PUBLIC_ variable, never committed). The PREVIOUS value is accepted too, for rotation.
    edge_shared_secret: str | None = None
    edge_shared_secret_previous: str | None = None
    edge_max_skew_seconds: int = 60
    # Refuse requests that did not come through the signed website proxy (webhooks, health and API keys excepted).
    # Turn on only after staging shows the proof verifies (docs/staging-verification.md).
    require_edge_proof: bool = False
    # Staging only: lets the platform owner call GET /api/diag/sleep to measure how long the proxy chain keeps a request
    # open (AI draft calls can take 30+ s). Leave off in production.
    enable_diag_sleep: bool = False
    # Lets the platform owner call GET /api/diag/forwarding: how many forwarded-address entries a request carried and
    # whether each is private, public or a known proxy (never the addresses). For checking TRUSTED_PROXY_HOPS; off by
    # default, turn it off again afterwards.
    diag_forwarding: bool = False
    # Comma-separated emails of platform owners (credential vault, all users,
    # audit log, demo reset).
    owner_emails: str = ""

    # Email verification for password signups (docs/social-sign-in.md). The
    # code is emailed; outside production with no email provider the API
    # returns it so local development works. Production signup requires a
    # configured provider when verification is enabled.
    email_verification: bool = True
    # EMAIL_VERIFICATION_REQUIRED=false lets people register and sign in while no email sender exists. Allowed in
    # production (EMAIL_VERIFICATION=false is not). Such accounts stay marked unverified and can't use money features
    # or owner rights (auth.current_user). Set it back to true to require verification again.
    email_verification_required: bool = True

    # Social sign-in (docs/social-sign-in.md). Each provider is offered only
    # once its credentials are set. Callback URLs are
    # PUBLIC_API_URL + /api/auth/oauth/<provider>/callback.
    public_api_url: str = ""
    google_client_id: str | None = None
    google_client_secret: str | None = None
    github_client_id: str | None = None
    github_client_secret: str | None = None
    microsoft_client_id: str | None = None
    microsoft_client_secret: str | None = None
    microsoft_tenant: str = "common"
    # Sign in with Apple: the Services ID, team, and a Sign in with Apple key
    # (.p8 contents; literal "\n" sequences are accepted for one-line env vars).
    apple_client_id: str | None = None
    apple_team_id: str | None = None
    apple_key_id: str | None = None
    apple_private_key: str | None = None

    # Optional hardening — when set, mutating requests require X-API-Key.
    api_key: str | None = None

    # LLM — Groq (OpenAI-compatible). Free tier model works for the demo.
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"

    # AutoBot help assistant (app/assistant.py). Off unless ASSISTANT_PROVIDER ("openai", "gemini" or "groq") and its key are set.
    assistant_provider: str = ""
    assistant_model: str = ""
    openai_api_key: str | None = None
    gemini_api_key: str | None = None
    assistant_user_per_minute: int = 6
    assistant_user_per_day: int = 40
    assistant_global_per_day: int = 1000

    # Email — either provider works, both have free tiers.
    # Option A: Resend API (resend.com — 3,000 emails/mo free).
    resend_api_key: str | None = None
    resend_from: str = "AutoGig <onboarding@resend.dev>"
    # Option B: any free SMTP (Brevo 300/day, Gmail app password, MailerSend).
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None  # defaults to smtp_user

    # Database — MongoDB Atlas (Motor). When unset the app keeps working
    # fully in-memory.
    mongodb_uri: str | None = None
    mongodb_db: str = "autopilot"

    # Freelancer.com connector — official API (OAuth). When unset, the connector
    # serves a realistic sandbox feed so the UI works in the demo.
    freelancer_oauth_token: str | None = None
    freelancer_sandbox: bool = True
    # Keep production API calls disabled until written permission covers this
    # commercial, multi-user product (see docs/platform-matrix.md).
    freelancer_api_approved: bool = False


    # Reddit's Data API requires OAuth, and commercial use requires approval.
    reddit_access_token: str | None = None
    reddit_commercial_approved: bool = False
    hn_commercial_reuse_approved: bool = False

    # Job Radar sources (backend/app/job_sources.py). Comma-separated source ids.
    # APPROVED turns on public feeds whose reuse terms needed a recorded review;
    # DISABLED switches any source off, including default-on public feeds.
    job_sources_approved: str = ""
    job_sources_disabled: str = ""
    # Optional keys for job-search APIs; each source stays off until its key is set
    # (The Muse works without one at a lower rate limit).
    the_muse_api_key: str | None = None
    usajobs_api_key: str | None = None
    usajobs_user_agent: str | None = None  # the email registered with the key
    adzuna_app_id: str | None = None
    adzuna_app_key: str | None = None
    adzuna_country: str = "us"
    jooble_api_key: str | None = None
    reed_api_key: str | None = None
    findwork_api_token: str | None = None
    web3_career_token: str | None = None

    # Automation Worker (browser automation, separate service). When unset, the
    # automation engine simulates the step log so the queue/approval UX works.
    worker_url: str | None = None
    worker_key: str | None = None

    # Launch mode: only real data. Demo/fabricated seeds are opt-IN for
    # development — set SEED_DEMO_DATA=true locally to explore with mock data.
    # When false, startup also purges fabricated collections already persisted.
    seed_demo_data: bool = False
    database_url: str | None = None
    redis_url: str | None = None
    sentry_dsn: str | None = None
    chromadb_url: str | None = None
    inbound_email_domain: str | None = None
    inbound_email_webhook_secret: str | None = None
    inbound_email_platforms: str = ""
    # Outlook inbox import stays disabled until the approved OAuth consent,
    # Mail.Read scope, and privacy review are complete.
    outlook_inbox_read_approved: bool = False
    nango_secret_key: str | None = None
    nango_base_url: str = "https://api.nango.dev"
    # Comma-separated Nango integration IDs explicitly enabled for user OAuth.
    nango_integrations: str = ""
    # Environment Settings > Webhooks > Signing key in Nango (not the API
    # secret). Without it, /api/orders/webhooks/nango rejects every call.
    nango_webhook_signing_key: str | None = None
    composio_api_key: str | None = None
    # Empty means no toolkit can be exposed to an agent.
    composio_allowed_toolkits: str = ""
    # Capital program (investor pool, early payment, protection fund). All
    # settlement is simulated: no money moves until a licensed settlement
    # partner is integrated. Comma-separated ISO-2 countries investors may
    # come from; empty means no allowlist, acceptable only while simulated.
    capital_investor_jurisdictions: str = ""
    # Finance compliance (docs/finance-compliance.md): verification checks, risk flags, approvals, protection tiers
    # and the provider-integration layer. Every provider is "simulated" until the partner APIs and approved
    # financial terms exist. Any other name is refused until its adapter is added AND FINANCE_PROVIDERS_APPROVED=true.
    verification_provider: str = "simulated"
    payment_rails_provider: str = "simulated"
    card_issuing_provider: str = "simulated"
    finance_providers_approved: bool = False
    # Webhook signing secrets, "provider:secret" pairs, comma-separated. A provider without one has every webhook
    # call rejected. The simulated provider's secret lets staging exercise the signed path end to end.
    provider_webhook_secrets: str = ""
    # Maker-checker: approvals over the configured thresholds and every fee/policy change need two different people.
    # Production always enforces it; false is only for a single-person local demo.
    finance_dual_control: bool = True
    # HMAC key for fingerprints of identity-document and bank-account numbers, used only to spot the same document or
    # account on two accounts (the numbers themselves are never stored). Blank derives a key from SECRET_KEY.
    verification_fingerprint_key: str | None = None
    # Stripe Identity (VERIFICATION_PROVIDER=stripe_identity, still refused until FINANCE_PROVIDERS_APPROVED=true).
    # Blank falls back to STRIPE_SECRET_KEY. Live keys (sk_live_/rk_live_) are refused in production for this release.
    stripe_identity_secret_key: str | None = None
    # Where Stripe sends the member after the hosted document + selfie capture (the verification dialog's URL).
    stripe_identity_return_url: str = ""
    # Years to keep verification and credit documents after a decision before they are purged (audit records stay).
    verification_retention_years: int = 5
    # A member's bank withdrawals per UTC day, in cents (reserved atomically with the request).
    bank_daily_withdrawal_cents: int = 25_000_00
    # Token program: pool shares as a permissioned ERC-3643 token
    # (docs/token-program.md). Off by default. Only test networks are
    # allowed until every launch-gate item is recorded AND
    # TOKEN_MAINNET_ENABLED is true. The backend reads the chain and drafts
    # Safe transactions; it never holds a private key.
    token_program_enabled: bool = False
    token_mainnet_enabled: bool = False
    token_chain_id: int = 84532  # Base Sepolia
    token_rpc_url: str | None = None
    token_address: str | None = None
    token_identity_registry: str | None = None
    token_id_factory: str | None = None
    token_safe_address: str | None = None
    token_usdc_address: str | None = None
    token_start_block: int = 0
    token_confirmations: int = 10
    token_lockup_days: int = 365
    # Encrypts stored third-party credentials (OAuth tokens). One or more Fernet keys,
    # comma-separated; the first encrypts. See app/crypto.py. Kept for future connectors.
    token_encryption_key: str | None = None
    # Invoice pay links (docs/payments.md). Clients pay an invoice or a
    # milestone through Stripe Checkout. Without STRIPE_SECRET_KEY the pay
    # page works but says online payment isn't switched on, and nothing is
    # charged. STRIPE_WEBHOOK_SECRET is the endpoint's signing secret
    # (whsec_...); without it the webhook rejects every call. Crypto (USDC
    # through Stripe's stablecoin payments) also needs the method enabled on
    # the Stripe account, then PAYMENTS_CRYPTO_ENABLED=true.
    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None
    # Stripe Connect (docs/payments.md, "Freelancer payouts"): signing secret of the separate Connect webhook endpoint
    # (/api/payments/stripe/connect-webhook, "Events on Connected accounts"). Without it that endpoint answers 503.
    # Payouts through Connect also need PAYMENT_RAILS_PROVIDER=stripe_connect and FINANCE_PROVIDERS_APPROVED=true.
    stripe_connect_webhook_secret: str | None = None
    payments_crypto_enabled: bool = False
    # Circle SANDBOX (docs/circle-sandbox.md): developer-controlled wallets and USDC on Base Sepolia only. Backend secrets:
    # never a NEXT_PUBLIC_ variable, never logged. A key that isn't a sandbox key (TEST_API_KEY:...) is refused at
    # startup in every environment, so real-money operations cannot be switched on by configuration.
    circle_api_key: str | None = None
    circle_entity_secret: str | None = None        # 32-byte hex, registered once with Circle; needed to create wallets and transfer
    circle_wallet_set_id: str | None = None
    circle_max_transfer_usdc: int = 25             # hard cap per testnet transfer
    # Public frontend origin for Stripe's return URLs; blank means the first
    # CORS origin.
    public_site_url: str = ""
    # Freelancer pool (pool/credits.py): a freelancer's first bid on a spec spends one bid credit from their plan
    # (Basic 10 included, Plus 50 a month, Pro unlimited; packs top up). false = bidding in the pool is free.
    pool_bid_credits: bool = True
    # Messages between a freelancer and an agency (routers/pool_messages.py): sends per user per minute.
    pool_message_rate_per_minute: int = 30
    activepieces_webhook_url: str | None = None
    activepieces_webhook_secret: str | None = None
    # Protection & Benefits Center (docs/protection-benefits-center.md): insurance marketplace, Safety Net advances,
    # emergency assistance, savings, legal, cyber, retirement, family and career support. SIMULATED partners only.
    # "off" = 404 for everyone but owners, "invited" = owners and accounts granted simulated-module access, "all" = every
    # signed-in user. Blank follows SIMULATED_MODULES. Production refuses "all" unless ALLOW_PUBLIC_SIMULATED_MODULES=true.
    protection_center: str = ""
    # Largest raw request body PUT /api/fleet/workflow accepts. A maximal valid workflow (60 layout nodes, 40 handoffs)
    # is about 20 KB; real ones are 3-6 KB.
    fleet_workflow_max_body_bytes: int = 32768
    # Real money and real policies stay off until licensed partners are contracted and counsel signs off. Production refuses
    # true for this release, and no live partner adapter exists, so the switch cannot turn anything real on by itself.
    protection_live_approved: bool = False
    # Liquidity facility (crypto pools -> Safety Net lending capital): every allocation is simulated. Production refuses true.
    liquidity_live_transfers: bool = False

    @field_validator("*", mode="before")
    @classmethod
    def _blank_is_unset(cls, value, info: ValidationInfo):
        # Hosting dashboards (Render prompts for every `sync: false` key) can
        # store a cleared variable as "". For switches and numbers that means
        # "use the default"; blank strings stay blank so tests can override .env.
        if value == "" and info.field_name:
            field = cls.model_fields[info.field_name]
            if field.annotation in (bool, int):
                return field.default
        return value

    @property
    def cookie_secure_flag(self) -> bool | None:
        return {"true": True, "1": True, "false": False, "0": False}.get(self.cookie_secure.strip().lower())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().removesuffix("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def site_url(self) -> str:
        url = self.public_site_url.strip() or (self.cors_origin_list or ["http://localhost:3000"])[0]
        return url.rstrip("/")

    @property
    def verification_enforced(self) -> bool:
        return self.email_verification and self.email_verification_required

    @property
    def simulated_modules_mode(self) -> str:
        value = self.simulated_modules.strip().lower()
        return value or ("invited" if self.environment == "production" else "all")

    @property
    def protection_center_mode(self) -> str:
        value = self.protection_center.strip().lower()
        if value:
            return value
        # Blank follows SIMULATED_MODULES for local work; production needs it switched on by name.
        return "off" if self.environment == "production" else self.simulated_modules_mode

    @property
    def owner_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.owner_emails.split(",") if e.strip()}

    def production_problems(self) -> list[str]:
        """Everything that makes a production deploy unsafe or lossy."""
        problems: list[str] = []
        if self.secret_key in ("dev-secret", "change-me-in-production") or len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be a random value of at least 32 characters in production.")
        if not (self.mongodb_uri or "").strip():
            problems.append(
                "MONGODB_URI is not set: accounts and data would live in memory and be lost on every "
                "restart. Configure a persistent MongoDB connection."
            )
        if not self.mongodb_db.strip():
            problems.append("MONGODB_DB must name the target database.")
        if self.resend_api_key:
            sender = parseaddr(self.resend_from)[1]
            local, sep, domain = sender.rpartition("@")
            if not (sep and local and "." in domain) or domain.lower() == "resend.dev":
                problems.append("RESEND_FROM must specify a sender on your verified domain when RESEND_API_KEY is set.")
        if self.groq_api_key and not self.groq_model.strip():
            problems.append("GROQ_MODEL cannot be blank when GROQ_API_KEY is set.")
        if not self.email_verification:
            problems.append("EMAIL_VERIFICATION must be enabled in production.")
        origins = self.cors_origin_list
        if not origins or "*" in origins:
            problems.append("CORS_ORIGINS must list the real frontend origin(s); '*' is not allowed with credentials.")
        elif all(o.startswith("http://localhost") or o.startswith("http://127.0.0.1") for o in origins):
            problems.append("CORS_ORIGINS only lists localhost; set the deployed frontend origin.")
        elif not all(_is_https_origin(origin) for origin in origins):
            problems.append("CORS_ORIGINS must list https:// origins without credentials, path, query, or fragment.")
        if self.public_site_url.strip() and not _is_https_origin(self.public_site_url.strip()):
            problems.append("PUBLIC_SITE_URL must be an https:// origin without credentials, path, query, or fragment.")
        if self.seed_demo_data:
            problems.append("SEED_DEMO_DATA=true serves one shared set of demo data to every account; it must be off in production.")
        if self.cookie_secure_flag is False:
            problems.append("COOKIE_SECURE=false would send session cookies over plain http; remove it in production.")
        if not 0 <= self.trusted_proxy_hops <= 5:
            problems.append("TRUSTED_PROXY_HOPS must be between 0 and 5.")
        if not 0 <= self.trusted_cloudflare_hops <= 2:
            problems.append("TRUSTED_CLOUDFLARE_HOPS must be between 0 and 2.")
        if self.require_edge_proof and len((self.edge_shared_secret or "").strip()) < 32:
            problems.append("REQUIRE_EDGE_PROOF=true needs EDGE_SHARED_SECRET (at least 32 random characters), the same value "
                            "as on the website host.")
        if (self.edge_shared_secret or "").strip() and len(self.edge_shared_secret.strip()) < 32:
            problems.append("EDGE_SHARED_SECRET must be at least 32 characters.")
        if self.enable_diag_sleep:
            problems.append("ENABLE_DIAG_SLEEP=true is for staging measurements only; remove it from production.")
        if self.simulated_modules_mode not in ("off", "invited", "all"):
            problems.append("SIMULATED_MODULES must be off, invited or all.")
        elif self.simulated_modules_mode == "all" and not self.allow_public_simulated_modules:
            problems.append("SIMULATED_MODULES=all would show demo-only money features to every user; use 'invited', or set "
                            "ALLOW_PUBLIC_SIMULATED_MODULES=true after the owner has decided.")
        if (self.stripe_secret_key or "").strip().startswith(("sk_live_", "rk_live_")):
            problems.append("STRIPE_SECRET_KEY must remain unset or use Stripe test mode for this release.")
        if (self.stripe_identity_secret_key or "").strip().startswith(("sk_live_", "rk_live_")):
            problems.append("STRIPE_IDENTITY_SECRET_KEY must remain unset or use Stripe test mode for this release.")
        if self.verification_retention_years < 1:
            problems.append("VERIFICATION_RETENTION_YEARS must be at least 1.")
        if self.payments_crypto_enabled:
            problems.append("PAYMENTS_CRYPTO_ENABLED must remain false for this release.")
        if (self.circle_api_key or "").strip() and not (self.circle_api_key or "").strip().startswith("TEST_API_KEY:"):
            problems.append("CIRCLE_API_KEY must be a Circle sandbox key (TEST_API_KEY:...); live keys are refused for this release.")
        if self.token_mainnet_enabled:
            problems.append("TOKEN_MAINNET_ENABLED must remain false for this release.")
        if not self.finance_dual_control:
            problems.append("FINANCE_DUAL_CONTROL=false lets one person approve large payouts and fee changes alone; "
                            "it must stay on in production.")
        live_providers = sorted({p.strip().lower() for p in (self.verification_provider, self.payment_rails_provider,
                                                             self.card_issuing_provider)} - {"simulated"})
        if live_providers and not self.finance_providers_approved:
            problems.append(f"Provider(s) {', '.join(live_providers)} selected without FINANCE_PROVIDERS_APPROVED=true; "
                            "partner contracts and financial terms must be approved first.")
        if self.finance_providers_approved:
            problems.append("FINANCE_PROVIDERS_APPROVED must remain false for this release: no partner adapter is "
                            "integrated yet.")
        if self.protection_center_mode not in ("off", "invited", "all"):
            problems.append("PROTECTION_CENTER must be off, invited or all.")
        elif self.protection_center_mode == "all" and not self.allow_public_simulated_modules:
            problems.append("PROTECTION_CENTER=all would show simulated insurance, advances and grants to every user; use "
                            "'invited', or set ALLOW_PUBLIC_SIMULATED_MODULES=true after the owner has decided.")
        if self.protection_live_approved:
            problems.append("PROTECTION_LIVE_APPROVED must remain false for this release: no licensed insurance, banking, "
                            "lending or payout partner is integrated, and counsel has not approved live activity.")
        if self.liquidity_live_transfers:
            problems.append("LIQUIDITY_LIVE_TRANSFERS must remain false: crypto liquidity allocations are simulated until "
                            "provider agreements and regulatory approvals are final.")
        if self.rate_limit_backend.strip().lower() not in ("auto", "mongo", "memory", ""):
            problems.append("RATE_LIMIT_BACKEND must be auto, mongo or memory.")
        elif self.rate_limit_backend.strip().lower() == "memory" and not self.single_instance:
            problems.append("RATE_LIMIT_BACKEND=memory keeps request counters inside one process, so a second API instance would "
                            "double every limit. Use MongoDB (auto), or set SINGLE_INSTANCE=true if exactly one instance runs.")
        if self.rate_limit_per_minute < 60:
            problems.append("RATE_LIMIT_PER_MINUTE below 60 would lock out normal dashboard use.")
        if (self.token_encryption_key or "").strip():
            from .crypto import key_problem  # cryptography is only needed once a key is set
            problem = key_problem(self.token_encryption_key)
            if problem:
                problems.append(problem)
        return problems

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)

    def production_warnings(self) -> list[str]:
        """Settings that don't stop the app from starting but leave a feature off or unsafe-by-omission."""
        warnings: list[str] = []
        if not (self.resend_api_key or self.smtp_configured):
            warnings.append("No email provider (RESEND_API_KEY or SMTP_*): password-reset and verification emails cannot be "
                            "sent. Signup requires a provider when EMAIL_VERIFICATION is enabled.")
        if not self.groq_api_key:
            warnings.append("No GROQ_API_KEY: proposal drafts use the built-in template, not an AI model.")
        if not (self.inbound_email_domain and self.inbound_email_webhook_secret):
            warnings.append("Inbound email (INBOUND_EMAIL_DOMAIN + INBOUND_EMAIL_WEBHOOK_SECRET) is not configured: "
                            "Upwork alert emails cannot be forwarded in; the manual paste import still works.")
        if not self.sentry_dsn:
            warnings.append("No SENTRY_DSN: errors are only in the platform logs.")
        if not (self.stripe_secret_key and self.stripe_webhook_secret):
            warnings.append("Stripe is not configured: invoice pay links and card checkout return 503 (nothing is charged).")
        if not (self.edge_shared_secret or "").strip():
            warnings.append("No EDGE_SHARED_SECRET: per-IP limits fall back to X-Forwarded-For hop counting and the public API "
                            "address can be used to bypass the website's proxy.")
        elif not self.require_edge_proof:
            warnings.append("REQUIRE_EDGE_PROOF is off: direct requests to the API address are still accepted.")
        if not self.owner_email_set:
            warnings.append("OWNER_EMAILS is empty: no account can reach the platform-owner pages.")
        from .oauth import config_warnings  # oauth imports this module
        return warnings + config_warnings(self)

    def validate_for_production(self) -> None:
        """Fail fast on settings that would make a production deploy insecure."""
        if self.environment != "production":
            return
        problems = self.production_problems()
        if problems:
            raise RuntimeError("Refusing to start in production:\n - " + "\n - ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
