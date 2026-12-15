-- Secret Santa schema for Supabase (Postgres).
-- Run this whole file once in the Supabase SQL editor.
--
-- Security model:
--   * Row level security is on for every table and there are NO policies, and table
--     privileges are revoked from anon/authenticated. The browser (anon key) can't read
--     or write tables directly, so emails and assignments stay private.
--   * The browser only calls three RPCs: create_group, get_group, join_group.
--   * The draw/email job uses the service key and the "service only" functions below.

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
  check (gift_date >= signup_deadline)
);

create table if not exists public.participants (
  id                  uuid primary key default gen_random_uuid(),
  group_id            uuid not null references public.groups (id) on delete cascade,
  username            text not null check (char_length(username) between 1 and 40),
  email               text not null
                        check (char_length(email) <= 254
                               and email ~* '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'),
  cancel_notified_at  timestamptz,  -- set once the "group cancelled" email went out
  created_at          timestamptz not null default now()
);

create unique index if not exists participants_group_username_uq
  on public.participants (group_id, lower(username));
create unique index if not exists participants_group_email_uq
  on public.participants (group_id, lower(email));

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

create or replace function public.create_group(
  p_name             text,
  p_code             text,
  p_signup_deadline  date,
  p_gift_date        date
) returns text
language plpgsql
security definer
set search_path = public
as $$
declare
  v_name text := btrim(coalesce(p_name, ''));
  v_code text := lower(btrim(coalesce(p_code, '')));
  v_today date := (now() at time zone 'utc')::date;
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

  insert into groups (name, code, signup_deadline, gift_date)
  values (v_name, v_code, p_signup_deadline, p_gift_date);

  return v_code;
exception
  when unique_violation then
    raise exception 'That code is already taken. Please choose another one.';
end;
$$;

-- Returns nothing for an unknown code. Never exposes participant details.
create or replace function public.get_group(p_code text)
returns table (
  name               text,
  signup_deadline    date,
  gift_date          date,
  status             text,
  participant_count  integer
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
         (select count(*)::integer from participants p where p.group_id = g.id)
  from groups g
  where g.code = lower(btrim(coalesce(p_code, '')));
$$;

create or replace function public.join_group(
  p_code      text,
  p_username  text,
  p_email     text
) returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  v_group groups%rowtype;
  v_username text := btrim(coalesce(p_username, ''));
  v_email text := btrim(coalesce(p_email, ''));
  v_today date := (now() at time zone 'utc')::date;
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

  insert into participants (group_id, username, email)
  values (v_group.id, v_username, v_email);
exception
  when unique_violation then
    raise exception 'That username or email has already joined this group.';
end;
$$;

revoke execute on function public.create_group(text, text, date, date) from public;
revoke execute on function public.get_group(text) from public;
revoke execute on function public.join_group(text, text, text) from public;
grant execute on function public.create_group(text, text, date, date) to anon, authenticated;
grant execute on function public.get_group(text) to anon, authenticated;
grant execute on function public.join_group(text, text, text) to anon, authenticated;

-- ---------------------------------------------------------------------------
-- Service-only functions (used by the Python draw job with the service key)
-- ---------------------------------------------------------------------------

-- Stores a whole draw atomically: all assignments plus status = 'drawn', or nothing.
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

  select count(*) into v_expected from participants where group_id = p_group_id;

  insert into assignments (giver_id, receiver_id)
  select x.giver, x.receiver
  from jsonb_to_recordset(p_pairs) as x(giver uuid, receiver uuid)
  where exists (select 1 from participants p where p.id = x.giver and p.group_id = p_group_id)
    and exists (select 1 from participants p where p.id = x.receiver and p.group_id = p_group_id);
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

-- Emails still to be sent: assignment mails and "group cancelled" mails.
create or replace function public.pending_notifications()
returns table (
  kind           text,
  ref_id         uuid,
  to_email       text,
  to_name        text,
  group_name     text,
  gift_date      date,
  receiver_name  text
)
language sql
stable
security definer
set search_path = public
as $$
  select 'assignment', a.giver_id, giver.email, giver.username,
         g.name, g.gift_date, receiver.username
  from assignments a
  join participants giver    on giver.id = a.giver_id
  join participants receiver on receiver.id = a.receiver_id
  join groups g              on g.id = giver.group_id
  where a.notified_at is null
  union all
  select 'cancelled', p.id, p.email, p.username, g.name, g.gift_date, null
  from participants p
  join groups g on g.id = p.group_id
  where g.status = 'cancelled' and p.cancel_notified_at is null;
$$;

-- p_kind is 'assignment' (p_ref_id = giver id) or 'cancelled' (p_ref_id = participant id).
create or replace function public.mark_notified(p_kind text, p_ref_id uuid)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  if p_kind = 'assignment' then
    update assignments set notified_at = now() where giver_id = p_ref_id;
  elsif p_kind = 'cancelled' then
    update participants set cancel_notified_at = now() where id = p_ref_id;
  else
    raise exception 'Unknown notification kind: %', p_kind;
  end if;
end;
$$;

revoke execute on function public.draw_group(uuid, jsonb) from public, anon, authenticated;
revoke execute on function public.cancel_group(uuid) from public, anon, authenticated;
revoke execute on function public.pending_notifications() from public, anon, authenticated;
revoke execute on function public.mark_notified(text, uuid) from public, anon, authenticated;
grant execute on function public.draw_group(uuid, jsonb) to service_role;
grant execute on function public.cancel_group(uuid) to service_role;
grant execute on function public.pending_notifications() to service_role;
grant execute on function public.mark_notified(text, uuid) to service_role;
