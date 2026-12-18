# AI Usage

This file records, honestly and specifically, how AI tooling was used to build this project and
where it got things wrong.

## Tools and model

| Item | Detail |
| --- | --- |
| AI coding agent | **OpenCode CLI** (agent harness running in the terminal; `AI_AGENT=opencode`) |
| Model | **DeepSeek V4.1 Flash**, model ID `opencode/deepseek-v4.1-flash-free` |
| Session date | 2026-12-18 |
| Environment | Windows, Python 3.11.16, project virtualenv with pinned dependencies |

No other AI tools, code generators or templates were used. The application was written from scratch
in a new repository for this exercise.

## How the AI was used

- **Requirements and design**: the AI read the take-home brief, asked clarifying questions, and
  proposed a milestone plan (environment/tooling decisions, data model, API contracts, error
  formats, workflow, Docker and CI layout) before writing code. The candidate reviewed and approved
  the plan with corrections before implementation started.
- **Implementation**: the AI wrote all application code (Django project configuration, `accounts`,
  `common`, `customers`, `orders` apps, migrations, management command), the test suite, the
  Dockerfile, `docker-compose.yml`, entrypoint script, GitHub Actions workflow, README and this
  file. Work was done in small milestones with a git commit per milestone.
- **Testing and debugging**: the AI generated the tests from the brief, ran the Django test runner
  and `ruff` after each milestone, diagnosed failures, and fixed the code or the test expectations
  as described below.
- **Verification**: the AI ran the full test suite (94 tests), lint, Django system checks,
  migration/seed checks and an HTTP smoke script locally against SQLite. Docker and PostgreSQL were
  not available on the machine; the AI did not attempt to install them or work around them.

## Candidate's role and review

The candidate (Nishant Sahu) drove the work by:

- supplying the take-home brief and constraints (PostgreSQL 16, JWT auth, workflow rules, strict
  org isolation, no Docker/PostgreSQL installs on the local machine, no destructive operations or
  dependency installs without approval);
- approving the architecture, library choices, API contract and milestone-by-milestone plan;
- **catching a capacity bug in the proposed data model** (see below);
- reviewing the generated code and explanations at each milestone, and running/owning the final
  walkthrough of the code.

Review time spent by the candidate outside the AI session: **to be filled in by the candidate**.

## Prompt style and workflow

The conversation proceeded milestone by milestone. The AI ended each milestone with a short summary
and asked for approval before continuing when a decision was needed (for example, the database
field size correction, dependency installation, and the GitHub account mismatch). Prompts evolved
from the initial brief to targeted corrections and approvals. The candidate explicitly approved
each dependency set before installation and required that no system software be installed.

## Mistakes, corrections and course changes

These are the real issues encountered during the session, in order:

1. **`total_amount` column too small for the allowed limits (caught by the candidate).**
   The AI's initial design set `total_amount` to `DecimalField(max_digits=14, decimal_places=2)`.
   The candidate noticed that this could not hold large but valid orders under the agreed limits
   (100 items × quantity 100,000 × unit price 9,999,999,999.99 = 99,999,999,999,900,000.00) and
   asked for the field to be sized consistently with the limits. It was changed to
   `max_digits=20, decimal_places=2`, the rationale was documented in the model docstring and
   README, and a test was added that submits an order at the exact maximum limits.

2. **`PUT` on customers did not clear omitted optional fields (caught by a failing test).**
   The AI declared `email`, `phone` and `address` as `required=False, allow_blank=True`, assuming
   replacement semantics. The test `test_admin_can_replace_customer_with_put` failed because
   omitting `phone` kept the previous value (`'+91 90000 00001' != ''`). Fixed by adding
   `default=""` to the three optional fields so create/PUT clear omitted fields while `PATCH`
   (partial) leaves them untouched.

3. **Unnecessary custom `MoneyField`, and a wrong assumption about DRF decimals.**
   The AI assumed DRF's `DecimalField` silently rounds extra decimal places and wrote a custom
   `MoneyField` in `common/fields.py` to reject them. When a test expecting `"19.990"` to be
   accepted and normalised failed, investigation showed DRF 3.16 already rejects values with too
   many decimal places. The redundant `MoneyField` was deleted, the standard DRF `DecimalField` is
   used, and the test now expects `"19.999"` and `"19.990"` to both be rejected with `400`.

4. **Order listing lost its ordering after adding an annotation (caught by failing test and
   `UnorderedObjectListWarning`).**
   Adding `annotate(item_count=Count("items"))` for the order list caused Django to drop
   `Meta.ordering` on the grouped query (`qs.ordered == False`), so pagination was unordered and
   the newest-first test failed. Fixed by explicitly calling `.order_by("-created_at", "-id")` on
   the list queryset after filtering/annotation, with a comment explaining why.

5. **Minor issues fixed during development**:
   - The first `test_edit.py` version exceeded the ruff line-length limit (100); reformatted.
   - A `ruff` line-length error in `seed_demo.py` was fixed before running the checks.
   - An early draft of the orders service had a factory function raising `Conflict` and imported it
     lazily; it was simplified to raise `Conflict` directly and import it at module level.
   - The first local smoke script failed with `AttributeError` because `ALLOWED_HOSTS` did not
     include `testserver`; re-run with `DJANGO_ALLOWED_HOSTS` including `testserver` (tests define
     their own settings; this was only a script issue).

## Things the AI deliberately did not do

- It did not invent human contributions or human working hours. The candidate's review/walkthrough
  hours are filled in by the candidate.
- It did not claim that PostgreSQL or Docker Compose were verified locally. Those checks are
  implemented in CI and the README/appendix state clearly what was and was not executed on the
  local machine. The local test runs used `DB_ENGINE=sqlite`; CI is configured to run the same suite
  against PostgreSQL 16 and to smoke-test the Compose stack.
- It did not install Docker, WSL, PostgreSQL or any other system software, and did not add
  `pgserver` or local database workarounds (the candidate explicitly ruled these out).
- It did not create the public GitHub repository, switch GitHub accounts, push, or open the pull
  request until the candidate resolves the `gh` account mismatch and explicitly approves it.
- It did not commit any real secrets or a `.env` file. All credentials in the repo and README are
  clearly labelled development-only demo values.

## Confidentiality and originality

The work was produced from the public take-home brief in a fresh repository. No proprietary code,
customer data or confidential material from any employer was used as input.

## Time record (factual)

- First AI session activity recorded by the candidate: **2026-12-18 18:41:16 +05:30**.
- Milestone commits by the AI (timestamps from git):
  - 18:41 — repository initialisation
  - 18:45 — accounts/auth/bootstrap
  - 18:49 — customers
  - 18:57 — orders (models, totals, workflow, listing, isolation)
  - 18:59 — seed command and common tests
  - 19:00 — Docker, Compose and CI
  - README / AI usage document committed after the above.
- Candidate review time and walkthrough preparation: to be added by the candidate (not estimated or
  invented by the AI).
