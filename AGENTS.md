# RUSnipeZ

Instructions for AI coding assistants (Claude Code, Codex and others) working in this
repository. Read all of it before making changes.

<!-- standards:start v1.1.0 | synced from dpat0103/.github; edit STANDARDS.md there, not here -->

## Engineering standards

These rules apply to every repository owned by dpat0103, for the owner and for every AI coding assistant (Claude Code, Codex or any other). The source of truth is `STANDARDS.md` in [dpat0103/.github](https://github.com/dpat0103/.github). Project repositories carry a synced copy: change the rules there, never in a project's copy.

A project's own section in its `AGENTS.md` may add rules or override one of these for that project. When it does, it says so explicitly.

### 1. Who decides

- The owner decides product scope, architecture, new dependencies, data and privacy handling, public visibility, releases and deployments.
- Assistants propose and implement. For anything beyond a small, local change, describe the approach, one alternative and the tradeoffs, then wait for approval before writing code.
- Never make an open decision silently. If a task depends on something the owner has not decided, stop and ask, or leave a `TODO(owner):` comment with the question and continue only on the parts that do not depend on it.
- Assistants have the owner's standing permission to commit, push working branches, open pull requests and merge them on the owner's behalf, without asking each time. This covers work the owner asked for, once it meets the merge conditions in section 6. If the owner says to hold or wants to review first, wait.
- Never deploy, publish a release, change repository settings or create cloud resources unless the owner asks for that specific action in the current conversation. A deployment that the repository already runs automatically when `main` changes counts as part of the merge; starting any other deployment does not.
- Never force-push, and never push directly to `main`: changes reach it through a pull request, except the first setup commit of a new repository (section 4).
- Be honest about what was and was not done. Never report a test, check or review that did not happen.
- The owner takes credit for the work. Never add AI attribution anywhere without the owner's confirmation (section 7).

### 2. Issues

- Every change starts as an issue, except Dependabot updates, standards syncs and one-line typo fixes.
- One issue fits one reviewable pull request. If it will not, split it, or make it an epic whose parts are GitHub sub-issues.
- **Feature:** the problem or user story ("As [who], I need [what], so that [why]"), two to five testable acceptance criteria as a checklist, and what is out of scope. For a visible feature, add a screenshot of the current screen or a rough mockup when it makes the request clearer (section 8).
- **Bug:** steps to reproduce, expected and actual behavior, and evidence: log lines and data as text, and a screenshot when the problem is visible (section 8). After the fix, add the root cause to the issue. Every bug fix adds a regression test.
- **Decision:** the question in plain language, why it matters and the options. It closes with a link to the ADR (section 10).
- Give every issue exactly one `type:` label and the milestone it is planned for. Add `area:` and `priority:` labels when they help.
- An issue is closed by the pull request that completes it. When closing one without a PR, choose the reason (completed, not planned or duplicate) and leave a one-line comment saying why, with a link to the duplicate or replacement.
- Use fictional or synthetic data in issues, tests, fixtures and screenshots. Never real personal data or secrets.

### 3. Labels

Every repository has the shared set from `config/labels.json` in dpat0103/.github:

- `type:feature`, `type:bug`, `type:chore`, `type:docs`, `type:decision`
- `priority:high`, `priority:medium`, `priority:low`
- `dependencies` (Dependabot)

Each project adds its own `area:<name>` labels. Do not use GitHub's default labels (`enhancement`, `bug`, `good first issue` and so on) for new work.

### 4. Branches

- `main` always works and is always deployable. Nobody commits to it directly; every change arrives through a pull request. The single exception is the first setup commit of a new repository.
- One short-lived branch per issue: `<type>/<issue-number>-<short-slug>`, for example `feat/12-hr-ingest` or `fix/31-duplicate-deactivation`.
- Branch types: `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `perf`, `ci`, `build`.
- Never name a branch after the tool that wrote it (no `codex/…` or `claude/…`). Branch names describe the work, not who or what did it (section 7).
- Branches are deleted when their pull request merges. Stack a PR on another PR's branch only when the work truly depends on it, and say so in both PR descriptions.

### 5. Commits

- Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/): `type(scope): subject`, for example `fix(export): keep excluded entries out of the report`. The scope is optional.
- Write the subject in the imperative mood, under about 72 characters, with no trailing period.
- The body explains why, not what. The diff already shows what changed. Add a body for any change that is not obvious.
- Make one logical change per commit. Never mix formatting with behavior changes. Keep tests in the same commit as the behavior they cover.
- Tidy commits freely while a branch is local. Once pushed, add new commits instead of rewriting history. Squash merge cleans up the result.
- When a change is worth a changelog entry, put the entry in the same pull request, not in a separate pull request later.
- Every commit is authored and committed with the owner's configured Git identity, which uses the GitHub noreply email address. Never change Git identity settings, and never author or commit as an assistant.
- Never commit secrets, `.env` files, credentials or real personal data.

### 6. Pull requests

- One pull request per issue. Link it in the description: `Closes #N` when the PR completes the issue, `Refs #N` when it ships only part of it.
- **The title is a Conventional Commit** because it becomes the single squash commit on `main`, for example `feat(search): filter by campus`. GitHub adds the `(#N)` suffix itself.
- Fill in every section of the pull request template. Write the summary so a non-technical reader understands it. Under testing, give the commands actually run and their actual results, and name anything skipped or blocked.
- For changes users can see, attach before-and-after screenshots (section 8).
- Aim for a pull request that can be reviewed in one sitting: roughly 400 changed lines or fewer, excluding lockfiles and generated files. If it grows past that, propose a split.
- Open it as a draft while work continues, and mark it ready when CI passes and the description is complete.
- Before merging or asking the owner to review, run an independent review of the diff (the `reviewer` agent, Claude Code's `/code-review`, or Codex review) and fix or report what it finds.
- The owner or an assistant acting for the owner may merge: **squash merge only**, for example `gh pr merge <number> --squash`. An assistant merges only when all of these are true, and otherwise leaves the pull request open and says why:
  - every CI check has passed; if the repository has no CI, the relevant checks were run locally and passed
  - the independent review is done and its must-fix findings are fixed
  - the description is complete, and no review thread or owner decision is still open
- After merging, the assistant tells the owner what merged, with a link. It never bypasses branch protection or a failing check to merge.
- Merge with the owner's GitHub account, so the owner is the author of the squash commit. The squash commit keeps the PR title and description, so the description follows the same credit rules as commits (section 7).

### 7. Credit and AI attribution

- **The owner takes the credit.** The owner directs the work, decides what ships and is the sole author of every commit, pull request, issue, comment and release in their repositories.
- **No AI attribution without the owner's confirmation.** By default, assistants add no attribution of any kind, including:
  - commit trailers such as `Co-authored-by:`, `Assisted-by:`, `Generated-by:` or session links
  - lines such as "Generated with Claude Code" or "Written by Codex", badges or emoji markers in pull requests, issues, comments, release notes or the README
  - comments in code or docs that name an assistant as the author
- **Asking.** Before adding attribution to a specific commit, pull request or other item, ask the owner and wait for a clear yes. A yes covers only that item.
- **Standing agreements.** Attribution is added without asking only for a process the owner has explicitly agreed to and written down, in the "Project rules" section of the repository's `AGENTS.md` or in the owner's global instructions. The agreement names the process, for example "commits made by the nightly dependency job carry `Assisted-by: OpenAI Codex`". Nothing outside that written scope is covered.
- **Tool defaults do not count as agreement.** When a tool adds attribution by default, turn the default off or remove the attribution before committing or publishing.
- Claiming credit never means misreporting work. Test results, review status and what was or was not checked are always reported accurately.
- The owner must be able to explain the code that ships. When an assistant writes something non-trivial, it explains in the pull request what the code does, why it has that shape and what could go wrong, so the owner can follow it before or after the merge. Never state that the owner read or approved a change unless they did.

### 8. Screenshots and visual evidence

A screenshot belongs in an issue or pull request when it shows the reader something that text cannot. Use these criteria:

| Situation | Screenshot |
| --- | --- |
| A pull request changes what users see: layout, styling, copy, a new page, state or chart | Required: before and after |
| A bug with a visible symptom | Required: the broken state |
| A responsive or theme change | Required: each viewport or theme affected |
| An interaction or animation that a still image cannot show | A short recording (GIF or video) instead |
| A visible feature request | Optional: the current screen or a rough mockup |
| Backend, refactoring, dependencies, CI or docs-only changes | None. Use text evidence |

- Show text as text. Paste terminal output, logs, stack traces and code in code blocks rather than as images, so they can be searched and read by everyone.
- Use fictional data only. Before attaching, crop to the relevant area and check that no real names, emails, tokens, keys, private URLs or personal data are visible.
- Put before and after side by side in a table with the labels "Before" and "After". Give each image alt text that says what to look at, and note the viewport, browser or theme when layout depends on it.
- Assistants capture screenshots by running the app locally (with browser tools or the project's end-to-end tests), save them outside the repository, and attach them with `gh pr create --attach`, `gh issue create --attach` or the matching `edit` and `comment` commands. If the app cannot be run, say so and leave a clearly marked placeholder for the owner instead of skipping the section silently.
- Do not commit screenshots for issues or pull requests to the repository. Images that belong in the README or docs live in `docs/images/`.

### 9. Releases

- Use semantic versioning with a `v` prefix: `vMAJOR.MINOR.PATCH`. Use `0.x` until the main workflows are ready for real users.
- Keep `CHANGELOG.md` in the [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format, with an `Unreleased` section that each pull request updates when users will notice the change.
- A release is its own pull request, `chore(release): vX.Y.Z`, which moves the Unreleased notes under the new version. After it merges, tag that commit and publish a GitHub release.
- Write release notes in plain language: what users can do now, what changed, known limitations and any upgrade steps. `.github/release.yml` groups generated notes by `type:` label as a starting point.
- A milestone closes when its last issue closes or the release ships.

### 10. Decisions

- Record durable, non-obvious decisions as Architecture Decision Records in `docs/adr/NNNN-short-title.md`, using `docs/adr/0000-template.md`.
- An assistant drafts the ADR from the owner's reasoning, in the owner's words where possible. The owner has final say on the wording.
- When a decision changes, write a new ADR that supersedes the old one. Do not rewrite history.

### 11. Code and repository hygiene

- No new dependency without naming it, explaining why it is needed and giving the alternative. Prefer none.
- No dead code, commented-out code, template leftovers or catch-all `utils` modules.
- Comments explain why, especially around failure handling, retries and data edge cases. Do not add comments that restate the code.
- Every behavior change comes with tests, and work is not done while tests fail.
- Formatting and linting run in CI and pre-commit, so style never comes up in review.
- The README starts with a plain-language explanation of the problem and what the project does, then links to the live demo and shows a screenshot if the project has a user interface, then explains how to run it.
- Repository baseline: a description and topics, a LICENSE for public repositories, squash merge only, automatic branch deletion, a ruleset protecting `main` where the plan allows it, grouped Dependabot updates labeled `dependencies`, CI on every pull request, and secret scanning with push protection.

<!-- standards:end -->

## This project

RU SnipeZ tells Rutgers students when a seat opens in a full course section. A Discord bot
sends the alerts, and [rusnipez.com](https://rusnipez.com) shows the same feed to everyone.
`README.md` explains how it works, and `docs/v3-plan.md` records the background and decisions.

## Stack and commands

The service is Python 3.12 (FastAPI, discord.py, SQLAlchemy, PostgreSQL 17). The website in
`web/` is React 19 and TypeScript, built with Vite. Setup is under "Run it locally" in
`README.md`. On macOS and Linux, use `.venv/bin/` instead of `.venv/Scripts/`.

```bash
docker compose up -d db                        # the tests need PostgreSQL
.venv/Scripts/ruff check src tests
.venv/Scripts/ruff format --check src tests
.venv/Scripts/pytest -q
npm --prefix web run lint
npm --prefix web run typecheck
npm --prefix web test
npm --prefix web run build
```

CI runs these in two jobs, `service` and `web`, and both must pass before a merge. The
`service` job also checks that migrations match the models and that the Docker image builds.

## Project rules

- **Merging deploys the website only.** Vercel publishes `web/` when `main` changes. The
  service and bot run on a separate server and update only through `deploy/release.sh`, which
  is a separate deployment and needs a specific request from the owner.
- **Service before website.** The site has no fallback for a missing API
  (`docs/live-metrics.md`). When a website change needs a new API route or field, merge the
  service change first, and leave the website pull request open until the service is deployed.
- **Squash merges:** this repository's GitHub defaults do not yet use the pull request
  description or delete branches, so merge with
  `gh pr merge <number> --squash --delete-branch --subject "<title> (#<number>)" --body-file <description>`.
- **Not set up here yet (#175):** the shared labels and the ADR template. Until then, use the
  existing labels.
- **Never point the tests at production.** The fixtures reset the database schema.
- **Never ask for a NetID or register for anyone.** Alerts link to WebReg, and students sign
  in there themselves.
- **Never commit secrets.** The Discord token and other settings live in `.env`. The names are
  in `.env.example`, `src/rusnipez/settings.py` and `compose.prod.yaml`.
- `legacy/v1/` is the archived original bot, kept for reference. Do not change it.

## Open decisions

- Which alert channel outside Discord comes first (#174). Do not start work that depends on it
  until the owner decides.
