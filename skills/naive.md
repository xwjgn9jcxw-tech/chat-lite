---
name: naive
description: >
  Set up and operate a naïve company — an open-source blueprint (a repository
  with a naive.config.ts) that `naive up` provisions into an operator's
  organization as hosted apps plus a budgeted, policy-gated agent team on the
  Naive Managed Agents runtime. Use when the user wants to stand up a company template, claim
  a clone, apply or change a naive.config.ts, or read what an apply did. Covers
  the naive CLI and the REST API at
  https://api.vetta.sh/v1.
tags: [agents, blueprints, cli, api, developer-tools]
metadata:
  homepage: https://usenaive.ai
  documentation: https://usenaive.ai/docs
---

# naïve

naïve ships **autonomous companies as code**. A **blueprint** is one public repository — the
screens, the `/api/*` routes, the store, the approval flow — with a `naive.config.ts` at its root.
A **template** is data inside that repository: the crew, its prompts, tool allow-lists, schedules.
`naive up` reads the config and reconciles it against the platform, by name: the apps it declares
are hosted, the agents it declares are created with a budget and a tool policy, and every session
those agents run is priced before it runs and refused if it would breach a budget.

The CLI is `naive` (`@usenaive-sdk/cli`). Every command is also a REST call to
`https://api.vetta.sh` (paths already start with `/v1`; use the origin alone as the SDK `baseUrl`) with `Authorization: Bearer sk_live_...`; `GET /v1/openapi.json` (no key)
describes exactly what the deployment serves — trust it over any doc, including this one.

**Documentation: https://usenaive.ai/docs** (agents, sessions, tools, billing, the SDK, the API).
The blueprint commands are https://usenaive.ai/docs/cli/naive. Do not follow links to
`vetta.sh/docs/*` — that host is retired and only redirects here.

**Tools for one-off jobs: https://usenaive.ai/developers/skill.md.** Beyond companies, the same key runs
thousands of tools billed per call: public data (social profiles and posts, X search and replies, ad
libraries, reviews, companies, jobs, commerce), web search, a web reader, crawler and screenshot tool, image,
video and voice generation with a model you choose, and email that replies and forwards in a thread. Over MCP
(the remote server `https://mcp.usenaive.ai/v1/mcp`) call `tools_search` with the job in words,
then `tools_execute` with the tool id; from the CLI, `naive tools search "..."` and `naive tools run <id>`.
These tools need no approval by default. Read that file for the details.

## Rules

- **Never invent credentials.** Ask the operator for their API key (`sk_live_...`) or email/password.
  Keys are shown once; never echo, log, or commit one. Prefer `naive claim < key.txt` or
  `NAIVE_API_KEY` over putting a key in argv.
- **Tools run on credit. Starting a template needs a plan.** Tools, agents, sessions and schedules are paid
  from the prepaid balance from the very first call, the $1 sign-up credit included. Starting a template
  needs a plan (Standard or Pro) on the operator's account; one plan covers all their workspaces and also
  adds credit every month. Without one, a template install answers `402 subscription_required`: ask the
  operator to subscribe on the console's Plan page (https://developers.usenaive.ai/plan), then retry. Tools
  keep working on credit meanwhile. Never change or start a plan they did not ask for.
- **A new company is a NEW workspace.** Make it with `POST /v1/workspaces {name, blueprint, template, answers}`
  (CLI: `naive workspaces create --template`, MCP: `workspaces_create`), which sets the template up in it in one
  step (it needs the plan above). Never install a new company into the key's current workspace, and never add
  `--project` to fit a separate company into it. Name the workspace on every call after that
  (`Naive-Workspace: org_...`, CLI `--workspace`, MCP `workspace`).
- **Billing is prepaid, real USD.** The balance belongs to the operator's account and is shared by every
  workspace they own. `naive credits topup` returns a hosted checkout link — show it verbatim and stop.
  Never start a top-up they did not ask for. `402 insufficient_credits` means top up;
  `402 budget_exceeded` means a cap (an agent, a key's spend limit or a workspace's monthly cap) was reached.
- **Show every URL the platform returns verbatim** — checkout, plan, connect and asset links.
  Every character is load-bearing; a trimmed link 404s.
- **A crew is money. Confirm before `naive up`.** Run `naive up --dry-run` first and read the plan
  to the operator: which apps, which agents, what each may spend. `media` has no default template on
  purpose — ask which crew before you clone it.
- **Every agent requires a budget** (`cap_micro_usd`, `max_task_micro_usd`, `period`). Ask the
  operator what it may spend; do not pick a large number to silence the error. Money on the wire is
  integer micro-USD (`1 USD = 1_000_000`).
- **Set `ask` or `deny` policies** on tools that send, move money, or delete. The runtime holds an
  `ask` call for explicit approval; `deny` removes the tool from the model's view.
- **Do not rebuild server-side guarantees.** Budgets, policies, idempotency, app ownership and the
  spend ledger are enforced in one place — no client-side budget math, no approval queue of your own.
- **Read the report, not the exit code.** `naive up` lists every resource as `created`, `updated`,
  `unchanged`, `deleted`, `skipped` or `refused` with a reason. Tell the operator what it says.
- **Branch on `error.code`, never parse `error.message`.** Quote `error.request_id` in support requests.
- **Do not promise coming-soon features.** Check *Available today* below first.

## Onboarding, at a glance

1. **Install** the CLI. 2. **Authenticate** — sign up or log in on the console (https://developers.usenaive.ai), then hold an API key.
3. **Credits** — the operator tops up in a browser if the balance is low. 4. **Pick a workspace**, or
make one from a template. 5. **Clone** a blueprint and pick its template (or install it with no clone). 6. **Claim** the clone into the workspace. 7. **Dry-run, confirm, `naive up`.**
8. **Read** the report, then watch the first sessions.

## Step 1 — install

```bash
npm i -g @usenaive-sdk/cli
naive --version
```

A cloned blueprint pins the CLI in its own `package.json`, so inside a clone `pnpm install` then
`pnpm exec naive up` works with nothing global. `npx @usenaive-sdk/cli …` also works.

Upgrading from `@usenaive-sdk/vetta-cli`? Run `npm rm -g @usenaive-sdk/vetta-cli` first, because both
packages install the same commands. The saved login carries over.

## Step 2 — authenticate (ask: log in, or register?)

```bash
naive auth register --email you@acme.com                 # sign up; a 6-digit sign-in code is mailed
naive login --email you@acme.com --code 123456            # sign in with that code; stores a session token
naive login --email you@acme.com --password '…'           # or with a password, if the account has one
read -rs KEY && printf '%s\n' "$KEY" | naive login       # or: a key from the console / `naive keys create`, piped
naive whoami                                              # confirm the principal and organization
```

A password or code sign-in is bound to ONE workspace: pick it with `naive login … --org org_...`, or sign in
again to switch. An API key reaches every workspace with `--workspace org_...`.

- Registration answers `confirmation_required: true` and mails the operator a 6-digit code; ask them for
  it, then `naive login --email … --code …`. Do not retry in a loop; `naive auth resend-confirmation
  --email …` mails a new code if it never arrived.
- API keys are account-level and shown once, made in the console: Connect → API keys → Create key
  (https://developers.usenaive.ai/connect). One key reaches every workspace the operator belongs to, within its permissions
  (`workspaces:manage`, `workspaces:create`, tools and resources) and its optional spend limit. With no
  workspace named, a call acts in the workspace the key was made in. Grant the least needed.
- `NAIVE_API_KEY` and `--api-base-url` override the stored profile; scripts
  and CI need no config file.
- Never put a key on the command line (`--api-key`, `claim --key`): it lands in shell history and,
  under `npx`, in npm's debug log in `~/.npm/_logs`. Pipe it, or `naive login < key.txt`. The CLI
  warns on stderr when it sees one.

## Step 3 — credits and workspaces

```bash
naive credits show                 # the shared balance and how many workspaces share it
naive credits topup --usd 50       # prints a checkout link (the console's Usage page), the operator opens it
naive workspaces list              # every workspace this key reaches: id, name, role, template, CEO status
naive workspaces create --name "Shop" --blueprint <blueprint> --template <template> --answer key=value
naive workspaces overview org_...  # CEO status, spend this week, what is waiting on the operator
```

A workspace is one company: its own agents, identities, apps and board. Name the workspace on any call
with `--workspace org_...` (or `NAIVE_WORKSPACE`); over REST it is the header `Naive-Workspace: org_...`,
over MCP a tool's `workspace` argument. `workspaces create` makes the workspace on the shared credit and
sets its template up in the same step; its CEO then runs the company. Ask before creating a workspace or
starting a team: both spend credit. `workspaces create` exits 1 when the template did not go in whole
(refused, failed, or a required agent refused): read `next`, fix what it names, and retry with
`naive install <blueprint> <template> --workspace org_...` (it re-applies; it does not make a second
workspace). On success `next` names the CEO's `agt_` id and the commands in "Talk to the CEO" below.
A top-up changes nothing by itself — the operator pays in a browser,
the provider's callback lands a second or two later, and `credits show` then reflects it. Do not poll in
a loop.

## Step 4 — clone a blueprint, choose the crew

```bash
naive catalog                                  # what is published, at which versions (needs a key)
naive template agency                          # clones usenaive/agency-blueprint → ./agency
naive template media --template clipping       # media has no default: choose faceless or clipping
```

| Blueprint | Templates | Default | Site name |
| --- | --- | --- | --- |
| `agency` | `blank`, `seo-geo` | `blank` | AI Automation Agency · SEO/GEO Agency |
| `media` | `faceless`, `clipping` | none — you must choose | AI Media Channel · Clipping Channel |

The repository is `<org>/<blueprint>-blueprint`; `--org acme` clones a fork. Git history is dropped —
the first commit of the company is the operator's. `--template` writes the choice into the clone's
`naive.config.ts`; switching later is an edit plus `naive up`, never a re-clone. Switching widens
and never narrows: the new crew is created, agents only the old template declared are reported and
left alone (`kept`). The table lists the pairs with a repository to clone; every other template on
https://usenaive.ai/companies (`naive catalog` lists every published pair) has no repository. Each deployable one has its own setup guide at
`https://usenaive.ai/companies/<slug>/skill.md`; read and follow that instead. It starts the
company in a new workspace with `naive workspaces create --template` (or `POST /v1/workspaces`), which
needs no clone, claim or `naive up`. A page with no skill.md is not deployable yet: say so, and do not improvise one.

The page slug is not the catalog pair (`media/faceless` is `ai-media-channel`). Find the pair's guide here; a
creator's template that is not listed has its guide at `https://usenaive.ai/companies/<template>/skill.md`.

<!-- companies-table:start -->
| Pair (blueprint/template) | Company | Setup guide |
| --- | --- | --- |
| `media/faceless` | Short-Form Video Company | https://usenaive.ai/companies/ai-media-channel/skill.md |
| `media/clipping` | Clipping Company | https://usenaive.ai/companies/clipping-channel/skill.md |
| `media/music` | AI Music Channel | https://usenaive.ai/companies/ai-music-channel/skill.md |
| `media/hardstyle` | AI Hardstyle Music Channel | https://usenaive.ai/companies/ai-music-channel/hardstyle/skill.md |
| `media/techno` | AI Techno Music Channel | https://usenaive.ai/companies/ai-music-channel/techno/skill.md |
| `media/rap` | AI Rap Music Channel | https://usenaive.ai/companies/ai-music-channel/rap/skill.md |
| `media/pop` | AI Pop Music Channel | https://usenaive.ai/companies/ai-music-channel/pop/skill.md |
| `media/gaming-clips` | Gaming Clips Channel | https://usenaive.ai/companies/clipping-channel/gaming-clips/skill.md |
| `media/news` | News Clips Channel | https://usenaive.ai/companies/clipping-channel/news/skill.md |
| `media/sports` | Sports Highlights Channel | https://usenaive.ai/companies/clipping-channel/sports/skill.md |
| `media/gta-vi` | GTA VI Clipping Company | https://usenaive.ai/companies/clipping-channel/gta-vi/skill.md |
| `media/ufc` | AI UFC Channel | https://usenaive.ai/companies/ai-media-channel/ufc/skill.md |
| `media/history` | AI History Channel | https://usenaive.ai/companies/ai-media-channel/history/skill.md |
| `media/animal-feast` | Animals Eating Channel | https://usenaive.ai/companies/ai-media-channel/animal-feast/skill.md |
| `media/channel-cloning` | AI Channel Cloning | https://usenaive.ai/companies/ai-media-channel/channel-cloning/skill.md |
| `media/comics` | AI Comics Channel | https://usenaive.ai/companies/ai-media-channel/comics/skill.md |
| `media/cartoons-irl` | AI Cartoons IRL Channel | https://usenaive.ai/companies/ai-media-channel/cartoons-irl/skill.md |
| `media/dancing-animals` | AI Dancing Animals Channel | https://usenaive.ai/companies/ai-media-channel/dancing-animals/skill.md |
| `media/roadster` | AI Impossible Roadster Channel | https://usenaive.ai/companies/ai-media-channel/roadster/skill.md |
| `media/cat-stories` | AI Cat Stories Channel | https://usenaive.ai/companies/ai-media-channel/cat-stories/skill.md |
| `media/food-slime` | AI Food Slime Channel | https://usenaive.ai/companies/ai-media-channel/food-slime/skill.md |
| `media/glass-food` | AI Glass Food Channel | https://usenaive.ai/companies/ai-media-channel/glass-food/skill.md |
| `media/would-you-choose` | AI Would You Choose Channel | https://usenaive.ai/companies/ai-media-channel/would-you-choose/skill.md |
| `media/fruit-drama` | AI Fruit Drama Channel | https://usenaive.ai/companies/ai-media-channel/fruit-drama/skill.md |
| `media/empires` | AI Empires Channel | https://usenaive.ai/companies/ai-media-channel/empires/skill.md |
| `media/dinosaurs` | AI Dinosaur History Channel | https://usenaive.ai/companies/ai-media-channel/dinosaurs/skill.md |
| `media/amazon-affiliate` | Amazon Affiliate Company | https://usenaive.ai/companies/ai-media-channel/amazon-affiliate/skill.md |
| `media/ai-influencer` | AI Influencer | https://usenaive.ai/companies/ai-influencer/skill.md |
| `media/short-dramas` | AI Short Dramas Channel | https://usenaive.ai/companies/short-dramas/skill.md |
| `agency/blank` | AI Automation Agency | https://usenaive.ai/companies/ai-automation-agency/skill.md |
| `starter/site` | Personal Site | https://usenaive.ai/companies/personal-site/skill.md |
| `starter/waitlist` | Waitlist | https://usenaive.ai/companies/waitlist/skill.md |
| `store/shop` | AI Online Store | https://usenaive.ai/companies/ai-online-store/skill.md |
| `clients-seo-geo/agency` | SEO / GEO Agency | https://usenaive.ai/companies/seo-geo-agency/skill.md |
| `clients-product-design/agency` | AI Product Design Agency | https://usenaive.ai/companies/product-design-agency/skill.md |
| `clients-advertising/agency` | Advertising Agency | https://usenaive.ai/companies/paid-ads-agency/skill.md |
| `clients-recruiting/agency` | Recruiting Agency | https://usenaive.ai/companies/recruiting-agency/skill.md |
| `clients-security/agency` | Security Testing Agency | https://usenaive.ai/companies/security-agency/skill.md |
| `clients-research/agency` | Market Research Agency | https://usenaive.ai/companies/market-research-agency/skill.md |
<!-- companies-table:end -->

## Step 5 — claim the clone

```bash
cd agency
read -rs KEY && printf '%s\n' "$KEY" | naive claim   # or: naive claim < key.txt
```

The key is verified with one read before anything is written; a refused key stores nothing. The
profile is saved owner-only on this machine and the binding *is* the key: everything a later
`naive up` creates lands in that key's own workspace, or the one `--workspace` names.

## Step 6 — dry-run, confirm, apply

```bash
naive up --dry-run     # reads happen, writes do not; the report says what apply would do
naive up               # reconcile skills → identities → vaults → apps → agents, in that order
naive up --adopt       # only if an app name is owned by another project and the operator says so
naive installs         # what this workspace has applied: project, blueprint, template, revision
```

- Re-running is always safe: every resource is keyed by its config `name`, and nothing is deleted by
  omission — only a name under `removed`, or a cron missing from an agent's `schedules`.
- **Renaming is a delete plus a create.** Put the old name under `removed` in the same apply.
- **The config is the source of truth.** A field edited in the dashboard is drift and the next
  `naive up` converges it back; a field the config leaves out is never touched.
- An app whose live row names a different project is **refused** with nothing written. Rename it in
  the config, or `--adopt` once with the operator's explicit approval — a deploy replaces a live site.
- Secrets are `{ from_env: "VAR" }`, read from the shell at apply time; an unset variable refuses that
  one resource and names the variable only. App `env` rotates by changing the variable and re-running;
  vault credentials do **not** — they are write-once, so rotation is create-new, delete-old.
- Exit codes: `config invalid` is exit 2 (fix the file); a toolchain failure (missing install) is
  exit 1; any `refused` line makes the apply non-zero.

## The config

```ts
import { defineProject } from "@usenaive-sdk/blueprints";

export default defineProject({
  name: "my-agency",
  blueprint: "agency",
  template: "seo-geo",          // the crew; switch it here and re-run `naive up`
  apps: [
    { name: "dashboard", type: "fullstack", deploy_dir: "dist", mcp: "/mcp",
      env: { API_KEY: { from_env: "NAIVE_API_KEY" } } },
  ],
  agents: [
    {
      name: "strategist",
      model: "<model id>",          // `naive models list` lists them
      budget: { cap_micro_usd: 50_000_000, max_task_micro_usd: 5_000_000, period: "month" },
      system: "Be terse.",
      tools: { default_config: { permission: "allow" },
               configs: { bash: { enabled: true, permission: "ask" } } },
      allowed_apps: ["dashboard"],
      schedules: [{ cron: "0 9 * * 1", timezone: "Europe/Berlin", input: "Weekly plan", budget_micro_usd: 500_000 }],
      intake: { message: "Read the brief in the app and open your first three drafts." },
    },
  ],
  removed: { agents: ["old-helper"] },
});
```

| Key | What `up` does with it |
| --- | --- |
| `blueprint` / `template` | validated when the config loads; an unknown pair is refused before anything is read |
| `questions[]` | asked to the operator **before** the apply; answers are recorded on the install, not the tree |
| `skills[]` `{ slug, file }` | content-addressed; a changed file mints a new version |
| `identities[]`, `vaults[]` | personas and their write-once credentials (`{ from_env }` only) |
| `apps[]` | `type` cannot change; `deploy_dir` by content hash; `mcp` on a `fullstack` app exposes its tools to connected agents |
| `agents[]` | patched on drift; `allowed_apps` names apps declared in the same config |
| `agents[].schedules[]` | cron deployments, owned as a complete set, matched by exact cron **string** |
| `agents[].intake` | one session opened on the apply that creates the agent — never re-sent |
| `removed` | the only thing that ever deletes |

## After the apply — watch the crew

```bash
naive agent list
naive session list
naive session stream --session "$SID"                 # resumable with --from-seq
naive session confirm --session "$SID" --tool-call $CALL_ID --allow   # or --deny --reason "…"
naive agent spend "$AGENT" --by component             # model · computer · search · media
naive credits ledger --limit 20
```

When a session goes `idle`, read `stop_reason`: `end_turn` (done), `awaiting_input`,
`awaiting_approval` (`ask`-gated calls wait in `pending_actions[]` — confirm each),
`budget_paused` (raise the cap, it resumes), `interrupted`, `max_iterations`, `error`.
`insufficient_credits` → top up. `budget_exceeded` → raise the agent or session cap, not the balance.

## Talk to the CEO, see the board

Every workspace has a CEO: it runs the company, plans on its board and hands cards to the crew. Relay the
operator's words to it, and its replies back in its words.

```bash
naive workspaces overview org_...        # ceo.agent_id, its status, what waits on the operator
naive session run --agent agt_... --message "Hi! What are you working on first?" --workspace org_...
naive session send ses_... --message "…" --workspace org_...   # continue the same chat
naive board show --workspace org_... --human                   # the CEO's board (no board id needed)
naive board comments crd_... --workspace org_...               # a card's comments, by card id alone
naive team show --workspace org_...                            # the CEO and its crew
naive session inbox --workspace org_... --human                # questions and tool approvals waiting on the operator
```

`session run` waits for the reply and prints one JSON document: the finished session with its `events`.
When the CEO stops to ask or to get an OK, it is in the session inbox. Ask the operator, then answer it:

```bash
naive session answer ses_... --answer key=value --workspace org_...
naive session confirm ses_... --tool-call tc_... --allow --workspace org_...   # or --deny --reason "…"
```

The approvals list is a different list: calls an identity's rules held for an owner to approve.

## No clone: the console or one API call

Every deployable template on https://usenaive.ai/companies installs without a clone: the operator picks it
on the console's Templates page (https://developers.usenaive.ai/templates), or you call `POST /v1/workspaces {name, blueprint, template,
answers}` (CLI `naive workspaces create --template`, MCP `workspaces_create`). Both apply the same published
blueprint × template pair in a new workspace and run the same engine. Prefer that when the operator does not
want a clone; prefer the CLI clone when they want the repository — screens, server and tests — as their own.
The operator follows the company in the console: Tasks, and the Inbox (https://developers.usenaive.ai/approvals) for what waits on them.
They talk to the CEO through you (MCP, API or CLI, "Talk to the CEO" above).

## API conventions

- Base `https://api.vetta.sh` (paths include `/v1`; never set `baseUrl` to `.../v1`); pin `Vetta-Version: YYYY-MM-DD` in production.
- Mutating `POST`s accept `Idempotency-Key`; same key + different body is a `409`.
- Lists: `limit` + `after` → `{ data, has_more, next_cursor }`.
- Errors: `{ error: { type, code, message, request_id, param } }`. `429` → honor `Retry-After`;
  transient `5xx` → retry once; `409 version_conflict` → refetch and re-apply; `4xx` otherwise is
  terminal — fix the request.
- Blueprint routes: `GET /v1/blueprints/artifacts` (the catalog), `POST /v1/workspaces` (a new company with
  its template), `POST /v1/blueprints/installs` (an apply into a workspace), `GET /v1/blueprints/installs` (what was applied).
- MCP both ways: connect any MCP server to an agent, or point an agent at `POST /v1/mcp` to operate
  the account as a tool catalog.

## Available today

Every deployable template on https://usenaive.ai/companies (each page has a skill.md; `naive catalog` lists the published pairs), and the `agency` and `media` repositories above to clone; `naive template` / `claim` / `up` /
`init` / `catalog` / `install` / `installs`; a skill.md setup guide on every deployable template page; hosted `frontend_only` and `fullstack` apps with secrets and an MCP
endpoint; versioned agents with budgets, per-tool policies, skills, identities, vaults, cron
schedules and intakes; sessions with resumable event streams and approvals; real-USD billing and an
eight-tier spend ledger; the audit log; connections to third-party apps through a
human-opened consent link; the Messages-format model proxy; a CEO and crew per workspace.

**Coming soon — do not promise:** templates on the site with no skill.md (such as the newsletter),
memory, outcomes and graders, the agent wallet, and sending a text
from inside a turn (SMS goes out through the API/CLI only). If the operator's plan depends on one,
say so and design around it. Live: `email.send` as an in-turn tool (approval-gated by default), and
the inbound wake (mail or a text to an owned inbox or number starts a session for its agent).

## Links

- **Website:** https://usenaive.ai · **Templates:** https://usenaive.ai/companies
- **Documentation:** https://usenaive.ai/docs · **Blueprint CLI:** https://usenaive.ai/docs/cli/naive
- **Console:** https://developers.usenaive.ai (sign up, API keys, templates, Tasks, Inbox, usage and plans)
- **API:** https://api.vetta.sh/v1 (`GET /v1/openapi.json` for the live route table)
- **Blueprints:** https://github.com/usenaive/agency-blueprint · https://github.com/usenaive/media-blueprint
- **This file:** https://usenaive.ai/skill.md
