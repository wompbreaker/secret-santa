-- Secret Santa schema for Supabase (Postgres).
-- Run this whole file once in the Supabase SQL editor.
--
-- Security model:
--   * Row level security is on for every table and there are NO policies, and table
--     privileges are revoked from anon/authenticated. The browser (anon key) can't read
--     or write tables directly, so emails and assignments stay private.
--   * The browser only calls four RPCs: create_group, get_group, join_group and
--     confirm_participant.
--   * Joining doesn't count until the participant clicks the link in a confirmation
--     email, so nobody can sign up an address they don't own. Unconfirmed participants
--     get that one email only: they are never drawn or sent anything else.
--   * That email goes out right after joining, from the send-confirmation Edge Function
--     (supabase/functions). The draw job sends it too if the function didn't, a couple
--     of minutes later, so a function that is down or not deployed only costs speed.
--   * Everyone picks a language (Serbian or English) on the site when joining. It is
--     stored with the signup and decides the language of every email they get.
--   * The draw/email job uses the service key and the "service only" functions below.
--
-- Safe to run again on an existing database: it upgrades it in place.

-- ---------------------------------------------------------------------------
-- Tables
-- ---------------------------------------------------------------------------

create table if not exists public.groups (
  id               uuid primary key default gen_random_uuid(),
  name             text not null check (char_length(name) between 1 and 80),
  code             text not null unique
                     check (code ~ '^[a-z0-9_-]{6,40}$'),
  signup_deadline  date not null,  -- last day (UTC, inclusive) people can join
  gift_date        date not null,  -- day the gifts are presented
  status           text not null default 'open'
                     check (status in ('open', 'drawn', 'cancelled')),
  drawn_at         timestamptz,
  created_at       timestamptz not null default now(),
  budget_amount    numeric(10, 2) check (budget_amount > 0),  -- optional gift budget
  budget_currency  text check (char_length(budget_currency) between 1 and 10),
  check (gift_date >= signup_deadline)
);

-- Upgrade databases created before the optional budget existed.
alter table public.groups
  add column if not exists budget_amount numeric(10, 2) check (budget_amount > 0),
  add column if not exists budget_currency text
    check (char_length(budget_currency) between 1 and 10);
do $$
begin
  if not exists (select 1 from pg_constraint
                  where conrelid = 'public.groups'::regclass
                    and conname = 'groups_budget_both_or_neither') then
    alter table public.groups
      add constraint groups_budget_both_or_neither
      check ((budget_amount is null) = (budget_currency is null));
  end if;
end $$;

create table if not exists public.participants (
  id                  uuid primary key default gen_random_uuid(),
  group_id            uuid not null references public.groups (id) on delete cascade,
  username            text not null check (char_length(username) between 1 and 40),
  email               text not null
                        check (char_length(email) <= 254
                               and email ~* '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'),
  confirm_token       text not null default gen_random_uuid()::text,  -- secret, emailed
  confirm_claimed_at  timestamptz,  -- set while a sender is working on the confirmation email
  confirm_sent_at     timestamptz,  -- set once the confirmation email went out
  confirmed_at        timestamptz,  -- set when the link in that email was opened
  cancel_notified_at  timestamptz,  -- set once the "group cancelled" email went out
  language            text not null default 'sr'
                        check (language in ('sr', 'en')),  -- language of their emails
  created_at          timestamptz not null default now()
);

-- Upgrade databases created before email confirmation existed. Participants who
-- joined before then are not confirmed: they get a confirmation email too.
alter table public.participants
  add column if not exists confirm_token text not null default gen_random_uuid()::text,
  add column if not exists confirm_claimed_at timestamptz,
  add column if not exists confirm_sent_at timestamptz,
  add column if not exists confirmed_at timestamptz;

-- Upgrade databases created before the language choice existed. People who joined
-- before then used the English-only site, so their emails stay English; everyone who
-- joins from now on defaults to Serbian unless they pick otherwise.
alter table public.participants
  add column if not exists language text not null default 'en'
    check (language in ('sr', 'en'));
alter table public.participants alter column language set default 'sr';

create unique index if not exists participants_group_username_uq
  on public.participants (group_id, lower(username));
create unique index if not exists participants_group_email_uq
  on public.participants (group_id, lower(email));
create unique index if not exists participants_confirm_token_uq
  on public.participants (confirm_token);

create table if not exists public.assignments (
  giver_id     uuid primary key references public.participants (id) on delete cascade,
  receiver_id  uuid not null unique references public.participants (id) on delete cascade,
  notified_at  timestamptz,  -- set once the giver has been emailed
  check (giver_id <> receiver_id)
);

-- ---------------------------------------------------------------------------
-- Lock the tables down
-- ---------------------------------------------------------------------------

alter table public.groups       enable row level security;
alter table public.participants enable row level security;
alter table public.assignments  enable row level security;

revoke all on public.groups, public.participants, public.assignments
  from anon, authenticated;

-- ---------------------------------------------------------------------------
-- Public RPCs (callable from the browser with the anon key)
-- ---------------------------------------------------------------------------

-- The signature gained the optional budget, so the old function has to go first.
drop function if exists public.create_group(text, text, date, date);
drop function if exists public.create_group(text, text, date, date, numeric, text);
create function public.create_group(
  p_name             text,
  p_code             text,
  p_signup_deadline  date,
  p_gift_date        date,
  p_budget_amount    numeric default null,
  p_budget_currency  text default null
) returns text
language plpgsql
security definer
set search_path = public
as $$
declare
  v_name text := btrim(coalesce(p_name, ''));
  v_code text := lower(btrim(coalesce(p_code, '')));
  v_today date := (now() at time zone 'utc')::date;
  v_currency text := nullif(btrim(regexp_replace(coalesce(p_budget_currency, ''),
                                                  '\s+', ' ', 'g')), '');
begin
  if char_length(v_name) not between 1 and 80 then
    raise exception 'Group name must be 1 to 80 characters.';
  end if;
  if v_code !~ '^[a-z0-9_-]{6,40}$' then
    raise exception 'Code must be 6 to 40 characters: letters, digits, "-" or "_".';
  end if;
  if p_signup_deadline is null or p_gift_date is null then
    raise exception 'Both dates are required.';
  end if;
  if p_signup_deadline < v_today then
    raise exception 'The signup deadline cannot be in the past.';
  end if;
  if p_gift_date < p_signup_deadline then
    raise exception 'The gift date must be on or after the signup deadline.';
  end if;

  if (p_budget_amount is null) <> (v_currency is null) then
    raise exception 'Enter both a budget amount and a currency, or leave both empty.';
  end if;
  if p_budget_amount is not null
     and (round(p_budget_amount, 2) <= 0 or p_budget_amount >= 100000000) then
    raise exception 'The budget must be greater than 0 and less than 100,000,000.';
  end if;
  if char_length(v_currency) > 10 then
    raise exception 'The currency must be 10 characters or fewer.';
  end if;

  insert into groups (name, code, signup_deadline, gift_date,
                      budget_amount, budget_currency)
  values (v_name, v_code, p_signup_deadline, p_gift_date,
          round(p_budget_amount, 2), v_currency);

  return v_code;
exception
  when unique_violation then
    raise exception 'That code is already taken. Please choose another one.';
end;
$$;

-- Returns nothing for an unknown code. Never exposes participant details.
-- participant_count only counts confirmed participants.
-- The return type gained the budget columns, so the old function has to go first.
drop function if exists public.get_group(text);
create function public.get_group(p_code text)
returns table (
  name               text,
  signup_deadline    date,
  gift_date          date,
  status             text,
  participant_count  integer,
  budget_amount      numeric,
  budget_currency    text
)
language sql
stable
security definer
set search_path = public
as $$
  select g.name,
         g.signup_deadline,
         g.gift_date,
         g.status,
         (select count(*)::integer from participants p
           where p.group_id = g.id and p.confirmed_at is not null),
         g.budget_amount,
         g.budget_currency
  from groups g
  where g.code = lower(btrim(coalesce(p_code, '')));
$$;

-- Returns the new participant's id. It isn't a secret worth guarding (it never leaves
-- the joiner's browser and only lets them ask for their own confirmation email once),
-- and it lets the browser tell send-confirmation which signup to mail. p_language is
-- the language of their emails ('sr' or 'en'; anything else becomes 'sr'). The return
-- type used to be void and the language was added later, so the old functions go first.
drop function if exists public.join_group(text, text, text);
drop function if exists public.join_group(text, text, text, text);
create function public.join_group(
  p_code      text,
  p_username  text,
  p_email     text,
  p_language  text default 'sr'
) returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  v_group groups%rowtype;
  v_username text := btrim(coalesce(p_username, ''));
  v_email text := btrim(coalesce(p_email, ''));
  v_language text := case when p_language = 'en' then 'en' else 'sr' end;
  v_today date := (now() at time zone 'utc')::date;
  v_id uuid;
begin
  select * into v_group from groups where code = lower(btrim(coalesce(p_code, '')));
  if not found then
    raise exception 'No group found with that code.';
  end if;
  if v_group.status <> 'open' or v_today > v_group.signup_deadline then
    raise exception 'Signups for this group have closed.';
  end if;
  if char_length(v_username) not between 1 and 40 then
    raise exception 'Username must be 1 to 40 characters.';
  end if;
  if char_length(v_email) > 254
     or v_email !~* '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$' then
    raise exception 'Please enter a valid email address.';
  end if;

  insert into participants (group_id, username, email, language)
  values (v_group.id, v_username, v_email, v_language)
  returning id into v_id;

  return v_id;
exception
  when unique_violation then
    raise exception 'That username or email has already joined this group. '
                    'If you haven''t confirmed yet, look for the confirmation email.';
end;
$$;

-- Called from the link in the confirmation email. Confirming works until the group is
-- drawn (the morning after the signup deadline), and doing it twice is harmless.
create or replace function public.confirm_participant(p_token text)
returns table (
  name             text,
  signup_deadline  date,
  gift_date        date
)
language plpgsql
security definer
set search_path = public
as $$
declare
  v_participant participants%rowtype;
  v_group groups%rowtype;
begin
  select * into v_participant
    from participants
   where confirm_token = lower(btrim(coalesce(p_token, '')));
  if not found then
    raise exception 'This confirmation link is not valid.';
  end if;

  -- Same lock as draw_group, so a confirmation can't slip in while a draw is stored.
  select * into v_group from groups where id = v_participant.group_id for update;
  if v_participant.confirmed_at is null then
    if v_group.status <> 'open' then
      raise exception 'Too late: names for this group have already been drawn.';
    end if;
    update participants set confirmed_at = now() where id = v_participant.id;
  end if;

  return query select v_group.name, v_group.signup_deadline, v_group.gift_date;
end;
$$;

revoke execute on function public.create_group(text, text, date, date, numeric, text) from public;
revoke execute on function public.get_group(text) from public;
revoke execute on function public.join_group(text, text, text, text) from public;
revoke execute on function public.confirm_participant(text) from public;
grant execute on function public.create_group(text, text, date, date, numeric, text)
  to anon, authenticated;
grant execute on function public.get_group(text) to anon, authenticated;
grant execute on function public.join_group(text, text, text, text) to anon, authenticated;
grant execute on function public.confirm_participant(text) to anon, authenticated;

-- ---------------------------------------------------------------------------
-- Service-only functions (used by the Python draw job with the service key)
-- ---------------------------------------------------------------------------

-- Stores a whole draw atomically: all assignments plus status = 'drawn', or nothing.
-- Every confirmed participant must be in it, and nobody else.
-- p_pairs: [{"giver": "<participant uuid>", "receiver": "<participant uuid>"}, ...]
create or replace function public.draw_group(p_group_id uuid, p_pairs jsonb)
returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  v_group groups%rowtype;
  v_expected integer;
  v_inserted integer;
begin
  select * into v_group from groups where id = p_group_id for update;
  if not found then
    raise exception 'Unknown group.';
  end if;
  if v_group.status <> 'open' then
    raise exception 'Group has already been processed.';
  end if;
  if v_group.signup_deadline >= (now() at time zone 'utc')::date then
    raise exception 'Signups are still open.';
  end if;

  select count(*) into v_expected
    from participants
   where group_id = p_group_id and confirmed_at is not null;

  insert into assignments (giver_id, receiver_id)
  select x.giver, x.receiver
  from jsonb_to_recordset(p_pairs) as x(giver uuid, receiver uuid)
  where exists (select 1 from participants p
                 where p.id = x.giver and p.group_id = p_group_id
                   and p.confirmed_at is not null)
    and exists (select 1 from participants p
                 where p.id = x.receiver and p.group_id = p_group_id
                   and p.confirmed_at is not null);
  get diagnostics v_inserted = row_count;

  if v_expected < 3 or v_inserted <> v_expected then
    raise exception 'Invalid draw: expected % assignments (at least 3), got %.',
      v_expected, v_inserted;
  end if;

  update groups set status = 'drawn', drawn_at = now() where id = p_group_id;
end;
$$;

-- Marks a group as cancelled (too few participants).
create or replace function public.cancel_group(p_group_id uuid)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  update groups
     set status = 'cancelled'
   where id = p_group_id
     and status = 'open'
     and signup_deadline < (now() at time zone 'utc')::date;
  if not found then
    raise exception 'Group cannot be cancelled.';
  end if;
end;
$$;

-- Called by the send-confirmation Edge Function right after someone joins: takes the
-- job of mailing that participant's confirmation link and returns where to send it.
-- Returns nothing if the email already went out, the participant already confirmed,
-- the group is no longer open, or someone else claimed it in the last 2 minutes.
-- A claim that is never completed (the function died) expires, and the draw job then
-- sends the email instead (see pending_notifications). Also returns the language to
-- write it in. The return type gained that column, so the old function has to go first.
drop function if exists public.claim_confirmation(uuid);
create function public.claim_confirmation(p_participant_id uuid)
returns table (
  email          text,
  confirm_token  text,
  language       text
)
language sql
security definer
set search_path = public
as $$
  update participants p
     set confirm_claimed_at = now()
    from groups g
   where p.id = p_participant_id
     and g.id = p.group_id
     and g.status = 'open'
     and p.confirmed_at is null
     and p.confirm_sent_at is null
     and (p.confirm_claimed_at is null
          or p.confirm_claimed_at < now() - interval '2 minutes')
  returning p.email, p.confirm_token, p.language;
$$;

-- Emails still to be sent: confirmation, assignment and "group cancelled" mails.
-- Each row carries the language of the person it is for. The return type changed when
-- confirmations and languages were added, so replace it outright.
-- Confirmation mails wait 2 minutes after signup (or after the last claim) so the
-- Edge Function gets to send them first and nobody receives two.
drop function if exists public.pending_notifications();
create function public.pending_notifications()
returns table (
  kind           text,
  ref_id         uuid,
  to_email       text,
  to_name        text,
  group_name     text,
  gift_date      date,
  receiver_name  text,
  confirm_token  text,
  budget         text,
  language       text
)
language sql
stable
security definer
set search_path = public
as $$
  select 'confirm', p.id, p.email, p.username, g.name, g.gift_date, null, p.confirm_token, null,
         p.language
  from participants p
  join groups g on g.id = p.group_id
  where g.status = 'open' and p.confirmed_at is null and p.confirm_sent_at is null
    and coalesce(p.confirm_claimed_at, p.created_at) < now() - interval '2 minutes'
  union all
  select 'assignment', a.giver_id, giver.email, giver.username,
         g.name, g.gift_date, receiver.username, null,
         case when g.budget_amount is not null
              then trim_scale(g.budget_amount)::text || ' ' || g.budget_currency
         end,
         giver.language
  from assignments a
  join participants giver    on giver.id = a.giver_id
  join participants receiver on receiver.id = a.receiver_id
  join groups g              on g.id = giver.group_id
  where a.notified_at is null
  union all
  select 'cancelled', p.id, p.email, p.username, g.name, g.gift_date, null, null, null,
         p.language
  from participants p
  join groups g on g.id = p.group_id
  where g.status = 'cancelled' and p.confirmed_at is not null
    and p.cancel_notified_at is null;
$$;

-- p_kind is 'assignment' (p_ref_id = giver id), or 'confirm' or 'cancelled'
-- (p_ref_id = participant id).
create or replace function public.mark_notified(p_kind text, p_ref_id uuid)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  if p_kind = 'assignment' then
    update assignments set notified_at = now() where giver_id = p_ref_id;
  elsif p_kind = 'confirm' then
    update participants set confirm_sent_at = now() where id = p_ref_id;
  elsif p_kind = 'cancelled' then
    update participants set cancel_notified_at = now() where id = p_ref_id;
  else
    raise exception 'Unknown notification kind: %', p_kind;
  end if;
end;
$$;

revoke execute on function public.draw_group(uuid, jsonb) from public, anon, authenticated;
revoke execute on function public.cancel_group(uuid) from public, anon, authenticated;
revoke execute on function public.claim_confirmation(uuid) from public, anon, authenticated;
revoke execute on function public.pending_notifications() from public, anon, authenticated;
revoke execute on function public.mark_notified(text, uuid) from public, anon, authenticated;
grant execute on function public.draw_group(uuid, jsonb) to service_role;
grant execute on function public.cancel_group(uuid) to service_role;
grant execute on function public.claim_confirmation(uuid) to service_role;
grant execute on function public.pending_notifications() to service_role;
grant execute on function public.mark_notified(text, uuid) to service_role;
