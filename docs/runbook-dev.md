# Development runbook

## One-time setup: Postgres installed on Windows (current dev PC)
Postgres from the Windows installer is enough for the backend and its tests; Docker is not needed.
1. In PowerShell, from the repo folder: `powershell -ExecutionPolicy Bypass -File deploy\dev\setup-windows-postgres.ps1`.
   It writes `deploy/dev/.env` with random passwords, then asks once for the `postgres` password
   chosen at install and creates the roles and database from `deploy/postgres/roles.sql`.
2. Run the backend checks below. The tests read `deploy/dev/.env` themselves.
3. To use the app: `powershell -ExecutionPolicy Bypass -File deploy\dev\run-api.ps1` (migrates, then starts
   the API), and in a second window `npm run dev` in `apps/web`. Open http://localhost:3000.

Note: the Windows install is Postgres 19; the product image pins 18.7. Tests should pass on both;
anything that needs 19 must not be used.

## One-time setup with WSL 2 and Docker (needed for the packaging trial, M0, and the sandbox, M2)
1. In PowerShell as administrator: `wsl --install -d Ubuntu-24.04`, then restart Windows.
2. Open Ubuntu, choose a user name and password.
3. In Ubuntu: `bash /mnt/c/Users/<you>/remos/deploy/dev/install-docker.sh`. The first run switches on systemd and asks you to run `wsl --shutdown` in Windows; open Ubuntu and run it again.
4. In Ubuntu: `bash deploy/dev/make-env.sh` writes `deploy/dev/.env` with random passwords.
5. `docker compose -f deploy/dev/compose.yaml --env-file deploy/dev/.env up -d`
6. For script tools (M2), gVisor: in PowerShell, `wsl -d Ubuntu-24.04 -u root -- bash` and there
   run the pinned release from docs/decisions/0012 (download `gvisor.tar.zstd` and its `.sha512`
   from `storage.googleapis.com/gvisor/releases/release/20261225/x86_64`, `sha512sum -c`, unpack
   into /usr/local/bin, `runsc install`, `systemctl restart docker`). **Restarting Docker stops
   every running container**: start Postgres, local AI and the API again afterwards.
   `bash deploy/dev/make-env.sh` adds `REM_SANDBOX_SECRET` to an existing `.env`.

## Environment for the API and migrations
The tests do not need these; the API and `alembic` do.
```
REM_MIGRATOR_DATABASE_URL=postgresql+psycopg://rem_migrator:<REM_MIGRATOR_PASSWORD>@127.0.0.1:5432/remfoundry
REM_APP_DATABASE_URL=postgresql+psycopg://rem_app:<REM_APP_PASSWORD>@127.0.0.1:5432/remfoundry
```

## Commands
| What | Where | Command |
|---|---|---|
| Migrate | backend | `.venv/Scripts/python -m alembic upgrade head` |
| API | backend | `.venv/Scripts/python -m uvicorn app.api.main:app --port 8000` |
| Web | apps/web | `npm run dev` (http://localhost:3000) |
| Backend checks in WSL | repo | `wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/test-wsl.sh` (pytest), `CHECK=lint` for ruff; pyright as below |
| API in WSL | repo | `wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/api-wsl.sh` in its own window; keep it open (WSL stops Ubuntu when its last window closes); Ctrl+C stops it |
| Sandbox in WSL | repo | `wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/sandbox-wsl.sh` in its own window, before the API; without it script tools answer "not available" |
| Worker in WSL | repo | `wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/worker-wsl.sh` in its own window, after the API (which migrates). Runs workflows the API queues (M3); without it they wait in the queue |
| Test mailbox | repo | Mailpit in deploy/dev/compose.yaml (`docker compose up -d mailpit` in WSL); approved emails arrive there; read them on http://127.0.0.1:8025. Nothing leaves the computer |
| Sample email to approve (developer tool) | repo | `wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/sample-email-wsl.sh OWNER_EMAIL`: a sample agent proposes a reply to a sample request; it shows under Pending approvals on Home. Needs the worker to send it |
| Document reader in WSL | repo | `wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/reader-wsl.sh` in its own window, before the API; on 127.0.0.1:8110. The first build downloads about 2 GB. Without it documents wait as "not read" |
| Document reader checks in WSL | repo | `wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/reader-test-wsl.sh` (pytest inside the reader image, no network, real Docling), `CHECK=lint` for ruff; pyright: `npx pyright@1.1.414` in doc-reader |
| Sandbox checks in WSL | repo | `wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/sandbox-test-wsl.sh` (pytest with real gVisor), `CHECK=lint` for ruff; pyright: `npx pyright@1.1.414` in sandbox-runner |
| Backend checks | backend | `py -m uv run ruff format --check . && py -m uv run ruff check . && npx pyright@1.1.414 && .venv/Scripts/python -m pytest` |
| Web checks | apps/web | `npm run typecheck && npm run lint && npm run build` |
| Browser tests | apps/web | `npm run test:e2e` (needs API and web running) |
| Trial image | repo, on Linux | `bash installer/build-image.sh` (see docs/packaging-trial.md) |
| Trial installer | repo | `ISCC.exe` from Inno Setup 7.1.1, see docs/packaging-trial.md |

Browser tests, two things to know:
- Run them against a production build (`npm run build`, then `npm run start`). The dev server compiles pages on first visit, which can take longer than the tests wait, and its error badge can cover "Log out".
- Each run has two deliberately wrong logins. After several runs the login lockout (10 failures per address in 15 minutes) answers "Too many attempts". That is the protection working: restart the API to clear it (the counter is kept in memory).

Smart App Control (Windows 11) blocks the unsigned libpq DLL that psycopg loads ("An Application Control policy has blocked this file"). Then the API and database tests cannot run on Windows. Run them in WSL with the two scripts above: Postgres comes from deploy/dev/compose.yaml, Python runs in a container with the versions from uv.lock, uploaded files go to a Docker volume. The web app, pyright and the browser tests still run on Windows; WSL forwards 127.0.0.1:8000.

Document browser tests (e2e/documents.spec.ts) need the document reader (reader-wsl.sh) and the local AI, and take about 2 minutes: run them with `--workers=1`. The reading queue serves every shop in a database, so two APIs that each read documents must not share one: give a second API (for example one for browser tests) its own database, otherwise each takes the other's documents without having their files and marks them "Cannot be read".

Local AI for development: llama-server on 127.0.0.1:8090 with the model from docs/decisions/0008 (Qwen3.5-4B, `--reasoning off --jinja`, `-c 8192`). Without it the AI page says "Not running", and the AI browser tests check that message instead of an answer. On a processor, run the AI browser tests alone or with `--workers=1` if other tests time out: answers take 10 to 60 seconds and keep the cores busy.

If PowerShell says "running scripts is disabled", use `npm.cmd` instead of `npm`, or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

If npm fails with "self-signed certificate", set `NODE_OPTIONS=--use-system-ca` (docs/decisions/0005).

Database tests are skipped, with a message, when Postgres is not reachable.

## Model comparison (M2 step 9, decision 0019)
The example cases in `backend/evals/cases.py` are made up and checked by fixed rules. To compare
a model, start its llama-server on 127.0.0.1:8090 with the same flags as the package (image
reader, context 8192, reasoning off) and the sandbox runner, then:

    wsl -d Ubuntu-24.04 -- bash deploy/dev/evals-wsl.sh --provider local --label "<name>" \
        --size-mb <model + image reader, MB> --out evals/results/<date>-<name>.jsonl
    wsl -d Ubuntu-24.04 -- bash deploy/dev/evals-wsl.sh report evals/results/*.jsonl

The report prints the table and the choice by the decision rules. A results line holds no request
or answer; `--answers .data/<file>` writes the answers separately, for finding out why a rule
failed (git ignores `.data`). An outside provider uses the key a shop added on the AI page:
`--provider anthropic --org <shop id>`.

Only the agent cases: add `--only agent_` (about 4 minutes on a processor). The agent's answer
form is built from its results; a small local AI does best when the job is short and clear.

## Agents (M3 step 3, decision 0022)
"Try it" on the Agents page runs one agent version on example values with the AI the agent uses.
Nothing is saved or sent. It needs the local AI on 127.0.0.1:8090 (or an outside AI the owner
added). Mark a value "From a document or email" to send it as quoted data; with drawings kept on
this computer, such a value cannot go to an outside AI and the run stops with that message.

## Workflows (M3 step 4, decision 0023)
Workflows are built on the Workflows page; every change is checked by the server
(`POST /api/workflows/check`). A saved version is off; switching on needs every tool and agent
it uses to be on.

## Runs (M3 step 5, decision 0024)
Runs are done by the worker (`deploy/dev/worker-wsl.sh`); restart it after changing backend code,
like the API. "Start with a request" on a workflow that is on starts a live run; "Test on an
example" in the builder starts a test run of the saved version, which sends nothing. Questions
appear on Home and on the run's page. A run that seems stuck: check the worker's output, then
`select status, error_code from runs order by created_at desc limit 5;` as the app role.

## Home and the review screen (M3 step 6)

- Home has four views: Overview, Pending approvals, Decisions, Actions. A shop shows the running
  overview only after its first live run; test runs never appear in Decisions or Actions.
- A result to check has a **Review** link (on Home and on the run page). The review screen shows
  the part from the request's STEP file and recalculates the later tool steps as values change.
- The part picture is kept in the file store under `<shop>/derived/<sha256>.partview`. Deleting
  these files is safe; they are made again when needed.
- The API and the worker do not reload code by themselves: restart both after backend changes.

## Describing a job (M3 step 7, decision 0026)

- Home's **Create** and **Describe a job** on Workflows ask the AI for a draft. The AI on this
  computer gets a short form and the app connects the steps (decision 0027): about one to two
  minutes on this processor. If it still runs past the 5-minute limit, the builder opens empty
  with "took too long". That is the intended way out, not a fault. With an outside AI added on the AI page, "Which AI drafts it"
  appears on Workflows; Home's Create always uses the shop's choice.
- A draft lives only in the browser tab until it is opened in the builder; closing the tab
  throws it away. Nothing is created until the person saves each new agent and tool.
- The AI never sees wages. If a draft keeps failing, check the AI page for which AI the shop uses.
