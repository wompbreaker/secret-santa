# Secret Santa

A tiny Secret Santa website for friends and colleagues, hosted for free.

- **Create a group:** pick a name and a code, a signup deadline and the date the gifts are presented. You can also set an optional suggested budget (an amount and a currency, e.g. `20 EUR`); it is shown to people who look the group up and included in their match email.
- **Join a group:** enter the code, your name and your email, then click the confirmation link that gets emailed to you.
- **After the deadline** everyone gets an email telling them who they are buying a gift for.
- **Language:** the site is in Serbian (Latin script) by default, with an SR / EN switch in the top-right corner. The language selected when someone joins is stored with their signup, and all their emails (confirmation, match, cancellation) are sent in it. It can't be changed afterwards.

## How it works

GitHub Pages can only serve static files, so three free services share the work:

| Part | Where | What it does |
|---|---|---|
| Website | `site/` on GitHub Pages | Plain HTML/JS forms to create and join groups, in Serbian or English |
| Database | Supabase (free plan) | Stores groups and participants. `supabase/schema.sql` locks it down so the browser can only call four functions and can never read emails |
| Confirmation email | `supabase/functions/send-confirmation`, an Edge Function | Emails the confirmation link right after someone joins |
| Draw + email | `src/secret_santa/`, run every 15 minutes by GitHub Actions | Draws names for groups whose deadline has passed, sends the match emails over SMTP, and sends any confirmation links the function didn't |

The deadline day is inclusive and uses **UTC**. Signups stay open all day, and the draw runs at 06:00 UTC the next morning. A group with fewer than 3 confirmed people is cancelled and its participants are told.

**Email confirmation.** Joining only counts once the participant opens the link in a confirmation email. It is sent within seconds by a Supabase Edge Function; if that function is down or not deployed, the job below sends it within about 15 minutes instead. That email has fixed text (in Serbian or English, per the participant's language): it never contains anything typed in by whoever signed the address up. People who never confirm aren't drawn and get no other email, so nobody can use the site to send mail to addresses they don't own. Confirming works until the draw at 06:00 UTC, so people who join late on the deadline day still have time.

## Setup (one time, about 15 minutes)

### 1. Database (Supabase)

1. Create a free project at [supabase.com](https://supabase.com).
2. Open **SQL Editor**, paste in all of `supabase/schema.sql` and run it.

   Already set up from an older version? Run the file again: it upgrades the database in place (for example, it adds the optional group budget). Do this before the new site goes live, or creating a group or joining one will fail (joining sends the chosen language, which needs the new `join_group`). People who joined before the language choice existed keep getting English emails. Participants who joined before confirmation existed will get a confirmation email and must confirm before the draw.
3. Under **Project Settings → API** copy the **Project URL**, the **anon / publishable key** and the **service_role / secret key**.

### 2. Website config

Put the Project URL and the *anon/publishable* key into `site/config.js` and commit it. These are meant to be public. **Never** put the service key there.

### 3. Email

The job sends mail over any SMTP server. With Gmail: turn on 2-step verification, create an [app password](https://myaccount.google.com/apppasswords), then use:

| Secret | Gmail value |
|---|---|
| `SMTP_HOST` | `smtp.gmail.com` |
| `SMTP_PORT` | `465` (the Edge Function can't use `587`, see step 5) |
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

### 5. Instant confirmation emails (optional but recommended)

Without this step confirmation emails still work, but they only arrive when the 15-minute job next runs. With it they arrive in seconds. Re-run `supabase/schema.sql` first (it adds what the function needs, including the participant's language), then deploy the function from `supabase/functions/send-confirmation/index.ts` in either of these ways.

**Option A: the Supabase dashboard (nothing to install)**

1. **Edge Functions → Secrets:** add `SITE_URL` (the same address as the GitHub variable), `SMTP_HOST`, `SMTP_PORT` (use `465`, see below), `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM`. Don't add any `SUPABASE_*` secrets: Supabase provides those to functions itself.
2. **Edge Functions → Deploy a new function → Via Editor:** paste in the whole of `supabase/functions/send-confirmation/index.ts` and name the function exactly `send-confirmation`. The site calls it by that name. Click **Deploy**.
3. Open the function's settings and switch **Verify JWT** off (see below).

**Option B: the Supabase CLI**

Install the [Supabase CLI](https://supabase.com/docs/guides/cli), then from this folder:

```bash
supabase login
supabase link --project-ref <your project ref>
supabase secrets set SITE_URL=https://<user>.github.io/<repo>/ \
  SMTP_HOST=... SMTP_PORT=465 SMTP_USER=... SMTP_PASSWORD=... SMTP_FROM=...
supabase functions deploy send-confirmation --no-verify-jwt
```

**Notes for both**

- Use the same SMTP values as the GitHub secrets, but with port `465`: as far as I know Supabase blocks outgoing SMTP on ports 25 and 587 from Edge Functions.
- Verify JWT must be off (`--no-verify-jwt` in the CLI). The site's publishable key isn't a JWT, so with it on, every request is rejected and confirmation emails fall back to the 15-minute job. The function only ever mails the address stored with a signup, and only once, so it needs no other authentication.
- Check that it's live (this sends no email):

  ```bash
  curl -X POST https://<your project ref>.supabase.co/functions/v1/send-confirmation \
    -H 'content-type: application/json' \
    -d '{"participant_id":"00000000-0000-0000-0000-000000000000"}'
  ```

  `{"sent":false}` means the function is up and reaches the database. `401` means Verify JWT is still on, and `404` means the function name is wrong. To test the SMTP settings, join a group with your own address: the email should arrive within seconds.
- If you change the SMTP settings later, update them in both places: the GitHub secrets and the Supabase function secrets. The function can't read the GitHub ones.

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

- **Email texts:** they live in `src/secret_santa/mailer.py` (`TEXTS`), and the confirmation email is duplicated in `supabase/functions/send-confirmation/index.ts`. A test fails if the two drift apart, so change both together and redeploy the function. Site text lives in `site/i18n.js`.
- **Privacy:** emails and who-drew-whom are only readable with the service key. The Actions logs of a public repo are public, so the job never logs names or addresses.
- **The group code is the only thing protecting a group.** Use a hard-to-guess one (the *Generate* button does). There's no rate limiting on the free setup, so this is built for friendly groups, not for the open internet.
- **Spam:** mail sent through a personal Gmail account can land in spam. Tell people to check.
- **Actions minutes:** the job runs every 15 minutes to send confirmation emails the Edge Function couldn't. That's free on a public repository. On a private one it would use up the free minutes, so lower the schedule there.
- **Inactivity:** GitHub pauses scheduled workflows after 60 days without repo activity, and Supabase's free plan pauses a project after about a week with no traffic. The daily job's requests should count as activity for Supabase, but check your project's dashboard if it ever shows as paused. Before an event, trigger the workflow by hand if the schedule has been paused.
- **Changing the draw time:** change `DRAW_HOUR_UTC` in `src/secret_santa/runner.py`. The `cron` line in `.github/workflows/draw.yml` sets how often the job checks for work.
