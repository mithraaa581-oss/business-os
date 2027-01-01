# Put BUSINESS OS online

## The quick way: Render and Neon

Render runs the website, and Neon keeps the records. `render.yaml` describes the website and `Dockerfile` builds it into
one program. GitHub builds and opens that program after every upload (`.github/workflows/check.yml`).

1. At https://neon.com, create a project in the Singapore region. Choose **Connect**, turn **Connection pooling** off, and
   copy the connection string. It holds a password, so keep it private.
2. At https://dashboard.render.com, sign in with GitHub. Choose **New**, then **Blueprint**, and pick this repository.
3. When Render asks, paste the connection string as `DATABASE_URL`, and a Gemini API key as `GEMINI_API_KEY`. Demo visitors
   use that key; set `DEMO_AI` to `no` to stop that.
4. Apply, and wait for the build. Render shows the address, ending in `onrender.com`.

On the free plans, when this was written:
- The site sleeps after 15 quiet minutes, and the next visit takes about a minute. Schedules and Autopilot stop meanwhile.
- Render blocks its free plan from sending email directly. Problems by email use the small script below instead.
  Approved messages to customers and suppliers can't be emailed from the site; people send those themselves.
- Neon keeps 1 GB of records with no end date, and can go back 6 hours. For real customers, make your own backups with
  `pg_dump`, or pay for a plan that does.

### Problems by email, online

1. Signed in to Google as the `INBOX_USER` mailbox, open https://script.google.com and choose **New project**.
2. Replace what is there with `backend/scripts/mail_relay.gs`, and save.
3. Choose **Deploy**, **New deployment**, type **Web app**. Execute as **Me**, access **Anyone**. Deploy, and allow it to send email.
4. In Render, open the website, then **Environment**. Add `INBOX_RELAY_URL` (the web app address, ending in `/exec`) and
   `INBOX_PASSWORD` (the mailbox's Gmail app password). Save, and the box appears on the Overview page.

Keep both private: anyone with that address can send email as the mailbox. Gmail allows 100 of these a day.

## On Vercel: doesn't sleep

Vercel runs the website and the backend, and Neon keeps the records. `vercel.json` describes both.

1. In the Vercel project, open **Settings**, then **Build and Deployment**. Set **Root Directory** to empty (the top of the
   repository, not `frontend`).
2. Under **Settings**, **Environment Variables**, add for Production:

   | Setting | Value |
   | --- | --- |
   | `DATABASE_URL` | The Neon connection string, the same one Render uses |
   | `GEMINI_API_KEY` | The same key as on Render |
   | `DEMO_AI` | `yes` if demo visitors may use that key |
   | `CRON_SECRET` | A long random password you make up, for step 5 |

   People stay signed in for 30 days there. To change that, add `SESSION_HOURS`.
   `ENVIRONMENT` and `ALLOWED_ORIGINS` aren't needed there, even with your own domain.
3. Redeploy, then open the address under **Domains** in a private window. If Vercel asks for a login, turn off
   **Settings**, **Deployment Protection**, **Vercel Authentication**.
4. For problems by email, copy `INBOX_USER`, `INBOX_ACCOUNTS`, `INBOX_PASSWORD` and `INBOX_RELAY_URL` from Render, and
   redeploy. While someone has the Overview open, the site looks for emails every 20 seconds.
5. To answer emails when nobody is on the site, and to run schedules and Autopilot: signed in as the `INBOX_USER` mailbox,
   open the mail script at https://script.google.com. Replace its code with the new `backend/scripts/mail_relay.gs`, fill in
   `SITE` and `SECRET` (same as `CRON_SECRET`) at the top, and save. Choose `setUp`, press **Run**, and allow it. It doesn't
   need deploying again. It wakes the site within about a minute of an email, and once an hour for schedules. More often would
   keep the free database awake and use up its month.

Good to know:
- New database tables are added by `python -m alembic upgrade head`. Render does this on every upload. Without Render, run
  it yourself, with `DATABASE_URL` set to Neon, before uploading a version with a new file in `backend/migrations/versions`.
- BIZIQ finishes its work before the page answers, so its steps don't appear one by one. Work over 5 minutes is stopped.
- Limits on failed sign-ins are counted separately in each copy of the program Vercel starts, so they are looser.

## Any other server

This way hasn't been tried, so test each step.

## What you need

- A server or host that keeps one Python process running all the time. Schedules and Autopilot run
  inside the backend, so hosts that put idle apps to sleep will stop them.
- PostgreSQL 16, with backups switched on. `scripts/dev_db.py` is for your own computer only.
- A domain name with HTTPS. Sign-in doesn't work over plain HTTP in production.

## Steps

1. **Settings.** Give the backend these, through the host's secret settings and never in the frontend:

   | Setting | Value |
   | --- | --- |
   | `DATABASE_URL` | `postgresql+psycopg://...` for the new database |
   | `ENVIRONMENT` | `production` |
   | `ALLOWED_ORIGINS` | `https://your-domain` |
   | `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` | A new key, with a spending limit |
   | `SMTP_...`, `EMAIL_FROM`, `EMAIL_ORGANISATIONS` | Only if approved messages should be emailed. Keep `EMAIL_TEST_TO` blank on a public site, or demo visitors can fill that inbox |
   | `DEMO_ENABLED` | `true` to offer the demo to visitors |
   | `DEMO_AI` | `no`, or `yes` if strangers may spend your AI quota |

2. **Backend**, from `backend`:

   ```
   pip install -r requirements.txt
   python -m alembic upgrade head
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1
   ```

   Run one process. The limits on failed sign-ins and new demos are counted in its memory. The proxy
   options let it tell visitors apart; without them, everyone shares one limit.

3. **Frontend**, from `frontend`: `npm ci`, then `npm run build`. Serve `frontend/dist`.

4. **One address for both.** Send `/api` to the backend and everything else to the app. With Caddy, which
   also sets up HTTPS:

   ```
   your-domain {
     handle /api/* {
       reverse_proxy 127.0.0.1:8000
     }
     handle {
       root * /path/to/frontend/dist
       try_files {path} /index.html
       file_server
     }
   }
   ```

## Check it

- `https://your-domain/api/health` answers, and `/api/docs` does not.
- Open the demo in two different browsers. Approve something in one; the other must not change.
- Register an organisation, sign out and sign back in.
- Refresh the page on `/analytics`. It should reload, not show "not found".
- Ask BIZIQ a question, if AI is on.
- Restore a database backup once, before you need it.

## Before real customers use it

Not built: password reset by email, email confirmation, two-step sign-in, and inviting colleagues.
Get advice on privacy law for the countries you serve, especially about staff records and sending records
to an AI provider.
