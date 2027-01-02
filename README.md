# BUSINESS OS

**Your business, one step ahead.**

Nine agents watch your stock, money and customers. You make every decision.

**Try it: https://business-os-iota-mocha.vercel.app** (choose **Explore Business OS**, no sign-up).
Slides: [Business-OS-Mithraa.pptx](Business-OS-Mithraa.pptx).

Sign-in, the overview, analytics and all nine agents work on real records. With a Gemini or Claude API
key, BIZIQ answers typed questions and follow-ups, plans workflows from a sentence, and **Autopilot** looks
into new warnings by itself and prepares what to do. People approve everything. You can type, speak, or email a problem, in
English, Tamil or Hindi, and hear the answer.

**Files** keeps papers up to 30 MB each, 200 MB for each business. The agents don't read them.

After signing in once with a password, people can use a **fingerprint** (offered on phones) or a 6-digit **PIN** (offered on
computers). Both work per device and per web address, so everyone sets them up again if the address changes.

To present it, see [DEMO.md](DEMO.md). To put it online, see [DEPLOY.md](DEPLOY.md).

**Explore Business OS** on the welcome page opens Nexora Retail, a made-up shop. Each visitor gets a
separate copy, marked DEMO, which is deleted after 24 hours. It never touches other organisations.

## Voice, Tamil and Hindi

- Choose **English / தமிழ் / हिन्दी** at the top of any page. The choice stays on that browser.
- The agents answer in the language someone writes or speaks, also in an emailed problem. Messages to customers and
  suppliers stay in English.
- Speech becomes text in the browser (Chrome, Edge, Safari). Answers use the device's voice. If it has none for the
  language, `POST /api/assistant/speech` makes one with Gemini, when Gemini is the chosen provider.
- Pages are translated from `frontend/src/i18n/ta.json` and `hi.json`. After changing text, run
  `backend/scripts/translate_site.py`. It adds what is new and keeps corrections made by hand. The translations were made
  with AI, so ask someone who speaks the language to read them.

## First-time setup

You need Python 3.11 or 3.12 and Node 22 or later. Run these in PowerShell from the project folder.

```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -U pip
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python scripts\dev_db.py start     # creates PostgreSQL and backend\.env
.venv\Scripts\python -m alembic upgrade head     # creates the tables
.venv\Scripts\python -m app.seed                 # demo data; prints the sign-in password

cd ..\frontend
npm install
```

If pip reports `CERTIFICATE_VERIFY_FAILED`, an antivirus program is probably scanning HTTPS. Do not
turn verification off. Use a newer pip, which trusts the Windows certificate store. With Python 3.15
installed: `py -3.15 -m pip --python <full path to .venv\Scripts\python.exe> install -U pip`

After updating the code, run `python -m alembic upgrade head` in `backend` again.

## Run it

```powershell
# Terminal 1
cd backend
.venv\Scripts\python scripts\dev_db.py start
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000

# Terminal 2
cd frontend
npm run dev
```

Open http://localhost:5173. API documentation is at http://localhost:8000/api/docs.

- Lost the demo password? `python -m app.seed --reset` recreates the demo and prints a new one.
  Set `DEMO_PASSWORD` first to choose it. Other organisations are not touched.
- New here? Open **Guide** in the sidebar. BIZIQ walks you through each job on the real screens.
- Add one stock item, or record a sale, delivery or count, under Agent network, Inventory & Supplier.
- Add many records under Agent network, Administration & Operations, Import records.
- Record payments, invoices, bills and expenses under Agent network, Finance & Payment.
- Mark complaints as solved under Customer Service, and deadlines as done under Compliance & Documentation.
- Stop the database with `python scripts/dev_db.py stop`.
- To use your own PostgreSQL, set `DATABASE_URL` in `backend/.env` and skip `dev_db.py`.

## Connect an AI model

BIZIQ needs a Gemini or Claude API key. The rest of the app works without one.

1. Create a key: Gemini at https://aistudio.google.com/apikey, or Claude at
   https://platform.claude.com/keys/api-keys (needs credit, billed apart from a claude.ai plan).
2. Put it in `backend/.env` as `GEMINI_API_KEY=...` or `ANTHROPIC_API_KEY=...`. Never put it in
   frontend code.
3. Run `.venv\Scripts\python scripts\check_ai.py` in `backend`. It sends one tiny real request.

If both keys are set, `AI_PROVIDER=gemini` or `claude` chooses; blank means Claude. For Claude you can
also sign in with `ant auth login` instead of a key (ant CLI:
https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart).

Each question, and the records the agents read for it, are sent to the provider.

| | Gemini | Claude |
| --- | --- | --- |
| Default model | `gemini-3.8-flash` (`GEMINI_MODEL`) | `claude-opus-5-6` (`CLAUDE_MODEL`) |
| Data | On the free tier Google may use content to improve its products, people may review it, and its terms say not to submit personal or confidential information. Use a paid project for real records. | Kept by Anthropic for 30 days with this model |
| If overloaded or at its limit | `gemini-3.5-flash-lite` answers (`GEMINI_BACKUP_MODEL`); the answer names it | BIZIQ says so |
| If declined | BIZIQ says so | Another Claude model may answer; the answer names it |

## Test it

```powershell
cd backend;  .venv\Scripts\python -m pytest
cd frontend; npm run build
```

No test calls an AI provider. Backend tests use a separate PostgreSQL database that is wiped on every run.

## Architecture

```
React app  ->  /api (FastAPI)  ->  services  ->  PostgreSQL
               auth, roles,        rules and
               validation          calculations
```

It is one modular backend, not separate services. All business logic lives in the backend.

| Folder | Contents |
| --- | --- |
| `backend/app/core` | Settings, security, permissions, error format, agent registry |
| `backend/app/database` | Connection and models |
| `backend/app/agents` | The base agent, the nine agents and their registry |
| `backend/app/orchestrator` | Turns a question or a problem into agent tasks and one answer; Autopilot |
| `backend/app/services` | Task runner, AI providers, approvals, workflows, early-warning rules, dashboard figures, audit log |
| `backend/app/api` | HTTP endpoints |
| `backend/migrations` | Database migrations (Alembic) |
| `frontend/src/components` | `ui` primitives, `layout`, `dashboard`, `agents`, `shared` |

### How agents work

Each thing an agent can do is a method marked `@capability` in `backend/app/agents`. The task runner
(`services/agent_service.py`) checks permissions and inputs, runs it, checks the result (stated totals
must equal their rows) and stores an `agent_tasks` record. Agents ask each other through `ctx.ask()`,
which creates a linked task under the same user's permissions. Failed tasks undo anything they wrote.
Pasted text such as resumes and invoices is not kept in the task record.

### How BIZIQ answers

The Orchestrator (`orchestrator/coordinator.py`) offers the AI model the tasks the user's role allows, runs
the ones it picks through the task runner, and returns the results for it to explain. Tasks that write
records are never offered. A question can use up to 12 tasks. Questions are visible only to the person
who asked, and each is stored with its answer, tasks, model and token use.

BIZIQ's answers about the business are shown as finding, evidence, problem, action, impact and approval.
A follow-up question carries the earlier questions and answers in its conversation.

### How describing a problem works

The box on the Overview sends a problem instead of a question (`orchestrator/solver.py`). One agent takes a
first look before the AI model is asked. BIZIQ then shows which agents it chose and why. The code runs a check
by each of them and has them prepare what they can: orders, replies, reminders, messages about late deliveries or questions about bills. If
BIZIQ says the records can't help with the problem, the code lets it send nothing.
If the AI model stops answering, or takes more than 45 seconds, simple rules choose the agents and the page lists what they found, marked as
made without AI. BIZIQ sends the ones that fit to
Approvals with a reason. If it sends none although some were prepared, it is reminded once.

**Add a photo** (`orchestrator/photo.py`) has the AI model write what a photo shows into the box, for the person to
check. It starts nothing. The photo is shrunk in the browser, sent to the AI provider and not stored. At most 30 an hour each.

It has the permissions of the person asking, sends at most 5 items per problem, leaves out leave requests and
anything a person decided on in the last 7 days, and doesn't send twice what is already waiting. It can't
approve or email anything. With Gemini it uses the lighter model first, because someone is watching, and the
main model as the backup.

### How agent collaboration works

A collaboration (`orchestrator/collaboration.py`) is a fixed set of agent tasks with an order: some wait
for others. The backend runs them as ordinary agent tasks and stores each step's status and times. The page
only shows what is stored. "Replay" walks through a finished run again, is labelled as a replay, and runs
nothing. The report at the end is put together by rules, without AI.

### How the health score, history and simulator work

The score is a plain average of up to six areas, by rules in `services/dashboard_service.py`. Earlier weeks
are worked out again from the dates on the records, so a record corrected later also changes its past.

The simulator (`services/simulator_service.py`) applies changes to an average month. It reads records and
writes nothing. Its assumptions are listed on the page. It is arithmetic, not a forecast.

### How the audit history is protected

A database trigger refuses changes and deletions, except when a whole organisation is deleted. Each entry
also stores a code made from its contents and the entry before it. **Audit history** checks the chain and
names the first entry that doesn't fit. Two limits: it can't notice missing entries at the very end, and
someone with full control of the database could rebuild the whole chain.

### How the Guide works

Walkthroughs are data in `frontend/src/components/guide/guides.ts`: a page, an element to point at and a
sentence or two. If a screen or label changes, change its steps there and the short guide in the prompt in
`orchestrator/coordinator.py`, which BIZIQ uses for "how do I" questions.

### How Autopilot works

An owner or manager turns it on. Every 15 minutes while the backend is on, `orchestrator/autopilot.py`
runs the early-warning rules, which use no AI. Something new or more serious starts an investigation:
the AI model asks agents, then records a decision for each warning. It sends an agent's proposal to
Approvals with its reason, hands the warning to a person, or keeps watching.

Limits set in code: the permissions of whoever turned it on, 8 warnings per investigation, 6
investigations in 24 hours (starting one by hand isn't counted), nothing a person decided on in the last
7 days, and no leave requests. Turning it off stops a run it started from deciding anything more. The
model is shown the last 30 days of approvals and rejections, with their notes.

Warnings and the records agents read are sent to the AI provider **without a person asking each time**.
See the data row above before using it with real records.

"What it has led to" (`services/impact_service.py`) counts records. Time saved is an estimate from a number
the reader sets.

### How approvals work

Reorder plan, late deliveries, payment reminders, complaint replies, duplicate-bill questions and leave requests attach proposals to their
results. A person sends one for approval, and an owner or manager decides
(`services/approval_service.py`). The proposal is always read from the stored result, records are
checked again when it is approved, and every step is in the audit log.

Nothing is sent by approving. A person then chooses **Send email**, or sends it themselves and marks it as
sent. An approved order is a draft, and becomes stock on the way only once it has gone out. Leave is recorded as soon as it is decided.

### How email works

`services/email_service.py` sends one approved message at a time through the mailbox in `backend/.env`, always
encrypted. Agents, workflows and Autopilot can't call it. To set it up, fill in the `SMTP_` and `EMAIL_` settings
described in `backend/.env.example`, then run `.venv\Scripts\python scripts\check_email.py` in `backend`.

- While `EMAIL_TEST_TO` is set, everything goes to that address, marked as a test. Demo businesses can only
  send tests. A real record doesn't move on after a test.
- Replies go to the person who sent it. Reminders, replies and bill questions are checked again just before sending.
- At most 100 emails per organisation in 24 hours. In production, only the ids in `EMAIL_ORGANISATIONS` may send.

### Problems sent by email

A problem can be emailed instead of typed. The Overview shows the address to people who can use it, and the
latest emailed problem while the agents work on it. `services/inbox_service.py` looks in a separate mailbox every
20 seconds, the agents work on it as they do for a typed problem, and the answer goes back with its evidence.

To set it up, fill in the `INBOX_` settings in `backend/.env`, then run `.venv\Scripts\python scripts\check_inbox.py`
in `backend`. With `INBOX_BUSINESS=demo` the agents use the newest demo business (development only), so open the demo first.

- Anyone can say on the Overview which address they will write from, for a day. A plain email from it, with any subject,
  then opens that page's agents. An address that has its own account can only be named by its owner.
- Otherwise only `INBOX_FROM` is listened to and, with `INBOX_ACCOUNTS=yes`, anyone with an account, about their own business.
- The mail server has to confirm the sender (DMARC). Replies go only to that person.
- If agents prepared something, the reply waits until it is approved or rejected, on the page that shows the agents or on
  Approvals, and says what was decided. After 10 minutes, or with **Send the reply now**, it goes out without that.
- Anything for a customer or supplier still waits on the Approvals page.
- Replies, automatic messages and attachments aren't read. At most 30 problems per business in 24 hours, 100 in all.
- Where the host blocks sending email, replies go through `scripts/mail_relay.gs`. See DEPLOY.md.
- It works only while the backend is on. Emails opened in Gmail first, or older than about a day, are skipped.

### How problems are closed

Warnings are worked out from records, so they clear when the records change: a payment is recorded, a delivery
arrives, a complaint is marked as solved or a deadline as done. **Mark as reviewed** only says someone has looked.

### How workflows work

A workflow is up to ten agent tasks in order, started by hand or by a schedule
(`services/workflow_service.py`). It runs with its owner's permissions, which are checked again on every
run, so only the owner can change or start it; owners and managers can pause or delete anyone's. A step
that fails or isn't allowed is noted, and the rest still run.

`app/scheduler.py` is a thread in the backend that looks for due workflows every 20 seconds. **Schedules
run only while the backend is on.** Runs missed while it was off are made up once, when it starts again.
Several backend processes can share a database without running anything twice.

**Describe it** on a new workflow asks the AI model for a plan (`orchestrator/planner.py`). The code checks
it against the tasks the person may use, and it only fills in the form. A person saves it.

A step can send what it prepares to Approvals. It leaves out anything already waiting, or decided in the
last 7 days, so a daily workflow doesn't keep asking.

Decisions later phases rely on:

- **Tenant separation is enforced by PostgreSQL.** Links between business tables include
  `organisation_id`, so a record cannot point at another organisation's data.
- **Derived facts are not stored.** Overdue status comes from due dates and payments; stock on hand
  comes from stock movements.
- **Money uses exact decimals**, and totals are computed by SQL or Python, never by AI.
- **Every business record has an `origin`**: verified, user-provided or sample.
- **The audit log is append-only**, enforced by a database trigger.
- **Hiring and leave decisions must name a person**, enforced by a database constraint.
- **Sessions are server-side**, held in an HttpOnly cookie, and can be revoked.

## Environment variables

See `backend/.env.example`. `backend/.env` holds the database password; do not commit or share it.

## Phases

1. **Foundation** (done)
2. **Nine specialised agents** (done)
3. **Central Orchestrator** (done: questions, workflow plans, collaboration)
4. BIZIQ assistant (typed questions, follow-ups and Autopilot done; voice, Tamil and Hindi done)
5. **Multi-agent workflows** (done; six ready-made, or build your own)
6. **Workflow Studio, approvals, analytics, simulator, weekly report, audit history** (done)
7. Testing and polish; deployed on Vercel and Render
