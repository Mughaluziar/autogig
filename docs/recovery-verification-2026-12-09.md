# Verification record, rebuilt workspace (2026-12-09)

Branch `integration/crypto-pools-demo` (PR #6 `96e8e85` + PR #7 `ef81fae` + Codex QA `d97bed4` + Circle sandbox adapter + data-map fixes).
Workspace: `/home/kali/autogig-integrate`; logs: `/home/kali/autogig-logs/`.

| Check | Result |
|---|---|
| Backend, full suite, memory mode | 920 passed, 10 skipped (930 collected) |
| Backend on real MongoDB 7: data map, credit concurrency, wallet limits/history, cards, credit withdrawals, treasury, Circle, ratelimit, mongo, radar detail, crypto pools, credit jobs | all passed (after fixing ten unclassified collections + audit log) |
| Typecheck, lint, static QA | pass; QA 26 pass / 3 warn / 0 fail |
| Production build | pass |
| Browser: investor/operator journey (Chromium, seeded pools) | 20/20 |
| Browser: finance modules + first sale + unified messaging + Agent Fleet, desktop and 390px phone | 68/68 |

Test counts by ref (collected): origin/main 830 (820 passed + 10 skipped), PR #6 899 (889 + 10), + pools 914, + Circle 930.
So "820" was measured on the tree without PR #6's finance tests; "889" was PR #6. No tests were lost.

Not verified here: Circle against the real sandbox (no key available), Atlas backup/restore, Render/Vercel environment
variables, live-site checks, iPhone Safari.
