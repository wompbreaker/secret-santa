# Secret Santa

A tiny Secret Santa website for friends and colleagues, hosted for free.

- **Create a group:** pick a name and a code, a signup deadline and the date the gifts are presented.
- **Join a group:** enter the code, your name and your email, then click the confirmation link that gets emailed to you.
- **After the deadline** everyone gets an email telling them who they are buying a gift for.

## How it works

GitHub Pages can only serve static files, so three free services share the work:

| Part | Where | What it does |
|---|---|---|
| Website | `site/` on GitHub Pages | Plain HTML/JS forms to create and join groups |
| Database | Supabase (free plan) | Stores groups and participants. `supabase/schema.sql` locks it down so the browser can only call four functions and can never read emails |
| Draw + email | `src/secret_santa/`, run every 15 minutes by GitHub Actions | Emails confirmation links, draws names for groups whose deadline has passed, and sends the emails over SMTP |

The deadline day is inclusive and uses **UTC**. Signups stay open all day, and the draw runs at 06:00 UTC the next morning. A group with fewer than 3 confirmed people is cancelled and its participants are told.

**Email confirmation.** Joining only counts once the participant opens the link in a confirmation email, which arrives within about 15 minutes. That email has fixed text: it never contains anything typed in by whoever signed the address up. People who never confirm aren't drawn and get no other email, so nobody can use the site to send mail to addresses they don't own. Confirming works until the draw at 06:00 UTC, so people who join late on the deadline day still have time.

## Setup (one time, about 15 minutes)

### 1. Database (Supabase)

1. Create a free project at [supabase.com](https://supabase.com).
2. Open **SQL Editor**, paste in all of `supabase/schema.sql` and run it.

   Already set up from an older version? Run the file again: it upgrades the database in place. Participants who joined before confirmation existed will get a confirmation email and must confirm before the draw.
3. Under **Project Settings → API** copy the **Project URL**, the **anon / publishable key** and the **service_role / secret key**.

### 2. Website config

Put the Project URL and the *anon/publishable* key into `site/config.js` and commit it. These are meant to be public. **Never** put the service key there.

### 3. Email

The job sends mail over any SMTP server. With Gmail: turn on 2-step verification, create an [app password](https://myaccount.google.com/apppasswords), then use:

| Secret | Gmail value |
|---|---|
| `SMTP_HOST` | `smtp.gmail.com` |
| `SMTP_PORT` | `465` (or `587`) |
| `SMTP_USER` | your Gmail address |
| `SMTP_PASSWORD` | the app password |
| `SMTP_FROM` | your Gmail address, or `Secret Santa <you@gmail.com>` |

### 4. GitHub

1. Push this repo to GitHub. It must be **public** for free Pages hosting.
2. **Settings → Pages → Source: GitHub Actions**. The *Deploy site* workflow then publishes `site/`.
3. **Settings → Secrets and variables → Actions**:
   - On the **Secrets** tab, add `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` and the five `SMTP_*` secrets above.
   - On the **Variables** tab, add `SITE_URL` set to your site's address, e.g. `https://<user>.github.io/<repo>/`. Confirmation links point there.

If the *Deploy site* workflow ran before you switched Pages to GitHub Actions it will have failed. Re-run it from the **Actions** tab. Your site is then at `https://<user>.github.io/<repo>/`.

## Trying it out

1. Open the site, create a group with a deadline of today, and join with 3 or more different names and emails (use your own addresses).
2. Run **Actions → Draw and email → Run workflow** (or wait for the next scheduled run), then open the confirmation link in each email.
3. In the Supabase SQL editor, move the deadline into the past:
   `update groups set signup_deadline = current_date - 2 where code = 'your-code';`
4. Run the workflow again. The three match emails should arrive.

To preview locally without sending anything (the draw is still stored, but emails are printed and stay pending):

```bash
export SUPABASE_URL=... SUPABASE_SERVICE_KEY=... SITE_URL=https://<user>.github.io/<repo>/
uv run secret-santa --dry-run
```

`--dry-run` prints names and addresses, so only run it on your own machine.

## Development

```bash
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
python -m http.server -d site   # preview the site at http://localhost:8000
```

## Good to know

- **Privacy:** emails and who-drew-whom are only readable with the service key. The Actions logs of a public repo are public, so the job never logs names or addresses.
- **The group code is the only thing protecting a group.** Use a hard-to-guess one (the *Generate* button does). There's no rate limiting on the free setup, so this is built for friendly groups, not for the open internet.
- **Spam:** mail sent through a personal Gmail account can land in spam. Tell people to check.
- **Actions minutes:** the job runs every 15 minutes so confirmation emails arrive quickly. That's free on a public repository. On a private one it would use up the free minutes, so lower the schedule there.
- **Inactivity:** GitHub pauses scheduled workflows after 60 days without repo activity, and Supabase's free plan pauses a project after about a week with no traffic. The daily job's requests should count as activity for Supabase, but check your project's dashboard if it ever shows as paused. Before an event, trigger the workflow by hand if the schedule has been paused.
- **Changing the draw time:** change `DRAW_HOUR_UTC` in `src/secret_santa/runner.py`. The `cron` line in `.github/workflows/draw.yml` sets how often the job checks for work.
