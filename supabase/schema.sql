-- Clipper database (Supabase Free). Paste this whole file into Supabase > SQL Editor > Run.
-- Safe to run again: it only creates what is missing and replaces the functions.
--
-- Who can do what
--   owner (you, signed in on the website)  -> read/write everything through Row Level Security
--   laptop worker (anon key + device token) -> only the worker_* functions below, only its own jobs
--   anyone else                             -> nothing

create table if not exists public.owners (
  user_id uuid primary key,
  created_at timestamptz not null default now()
);

create table if not exists public.devices (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  token_hash text not null unique,
  created_at timestamptz not null default now(),
  last_seen timestamptz,
  status jsonb not null default '{}'::jsonb,   -- cpu, ram, disk, versions, drive, busy
  enabled boolean not null default true
);

create table if not exists public.pairing_codes (
  code text primary key,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  used_at timestamptz
);

create table if not exists public.jobs (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  kind text not null default 'clips' check (kind in ('clips', 'recut')),
  source text not null check (length(source) between 1 and 2000),
  settings jsonb not null default '{}'::jsonb,
  permission_confirmed boolean not null default false,
  status text not null default 'queued' check (status in ('queued', 'running', 'done', 'failed', 'cancelled')),
  stage text,
  progress real not null default 0,
  message text,
  device_id uuid references public.devices(id) on delete set null,
  lease_until timestamptz,
  attempts int not null default 0,
  cancel_requested boolean not null default false,
  video jsonb,            -- title, thumbnail, duration, url, channel
  moment_map jsonb,       -- signal lines for the website
  notes jsonb,
  error text,
  drive_folder_link text,
  parent_clip uuid,       -- for recut jobs: the clip being re-cut
  started_at timestamptz,
  finished_at timestamptz,
  constraint permission_needed check (permission_confirmed)
);
create index if not exists jobs_status_created on public.jobs (status, created_at);

create table if not exists public.clips (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null references public.jobs(id) on delete cascade,
  created_at timestamptz not null default now(),
  number int not null,
  title text,
  reasons jsonb not null default '[]'::jsonb,
  start_s real not null,
  end_s real not null,
  score real,
  transcript text,
  link text,                -- YouTube link at the clip's start
  drive_file_id text,
  drive_link text,
  saved_path text,          -- sync-folder mode
  status text not null default 'new' check (status in ('new', 'kept', 'skipped')),
  trashed boolean not null default false,
  replaced_by uuid
);
create index if not exists clips_job on public.clips (job_id, number);

create table if not exists public.app_settings (
  id int primary key default 1 check (id = 1),
  defaults jsonb not null default '{}'::jsonb,   -- default clip settings for the New clips screen
  llm_provider text not null default 'none',
  llm_key text,                                  -- your free Groq/Gemini key (owner and your laptop only)
  updated_at timestamptz not null default now()
);
insert into public.app_settings (id) values (1) on conflict do nothing;

-- ------------------------------------------------------------------ owner check

create or replace function public.is_owner() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.owners where user_id = auth.uid());
$$;

-- The first person to sign in and call this becomes the owner. After that nobody else can.
create or replace function public.claim_ownership() returns boolean
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null then
    return false;
  end if;
  lock table public.owners in exclusive mode;
  if not exists (select 1 from public.owners) then
    insert into public.owners (user_id) values (auth.uid());
  end if;
  return public.is_owner();
end $$;

alter table public.jobs add column if not exists checkpoints jsonb;

alter table public.owners enable row level security;
alter table public.devices enable row level security;
alter table public.pairing_codes enable row level security;
alter table public.jobs enable row level security;
alter table public.clips enable row level security;
alter table public.app_settings enable row level security;

drop policy if exists owner_read on public.owners;
create policy owner_read on public.owners for select to authenticated using (user_id = auth.uid());

do $$
declare t text;
begin
  foreach t in array array['devices', 'pairing_codes', 'jobs', 'clips', 'app_settings'] loop
    execute format('drop policy if exists owner_all on public.%I', t);
    execute format('create policy owner_all on public.%I for all to authenticated using (public.is_owner()) with check (public.is_owner())', t);
  end loop;
end $$;

-- Table access for the signed-in owner (the website). Written out in full so it also works when
-- Supabase's "grant API access to new tables automatically" option is off. Row-level security
-- above still decides which rows; nothing here is granted to anon.
grant usage on schema public to anon, authenticated;
revoke all on public.owners, public.devices, public.pairing_codes, public.jobs, public.clips, public.app_settings from anon;
grant select on public.owners to authenticated;
grant select, update on public.devices to authenticated;
grant select, insert, update on public.jobs to authenticated;
grant select, update on public.clips to authenticated;
grant select, update on public.app_settings to authenticated;

-- ------------------------------------------------------------------ pairing

create or replace function public.create_pairing_code() returns text
language plpgsql security definer set search_path = public as $$
declare
  alphabet constant text := 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  new_code text := '';
  i int;
begin
  if not public.is_owner() then
    raise exception 'Only the owner can add a laptop';
  end if;
  delete from public.pairing_codes where expires_at < now() - interval '1 day';
  for i in 1..6 loop
    new_code := new_code || substr(alphabet, 1 + floor(random() * length(alphabet))::int, 1);
  end loop;
  insert into public.pairing_codes (code, expires_at) values (new_code, now() + interval '10 minutes');
  return new_code;
end $$;

-- Called by the laptop with the code shown on the website. Returns the laptop's secret token once.
create or replace function public.pair_device(p_code text, p_name text) returns text
language plpgsql security definer set search_path = public as $$
declare
  token text;
  updated int;
begin
  update public.pairing_codes set used_at = now()
   where code = upper(trim(p_code)) and used_at is null and expires_at > now();
  get diagnostics updated = row_count;
  if updated = 0 then
    raise exception 'That pairing code is wrong or older than 10 minutes. Make a new one on the website.';
  end if;
  token := replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '');
  insert into public.devices (name, token_hash)
  values (left(coalesce(nullif(trim(p_name), ''), 'Laptop'), 60), encode(sha256(convert_to(token, 'UTF8')), 'hex'));
  return token;
end $$;

create or replace function public._device(p_token text) returns public.devices
language plpgsql security definer set search_path = public as $$
declare d public.devices;
begin
  select * into d from public.devices
   where token_hash = encode(sha256(convert_to(coalesce(p_token, ''), 'UTF8')), 'hex') and enabled;
  if not found then
    raise exception 'This laptop is not paired (or was removed). Pair it again from the website.';
  end if;
  return d;
end $$;

-- ------------------------------------------------------------------ worker functions

create or replace function public.worker_heartbeat(p_token text, p_status jsonb) returns jsonb
language plpgsql security definer set search_path = public as $$
declare d public.devices;
begin
  d := public._device(p_token);
  update public.devices set last_seen = now(), status = coalesce(p_status, '{}'::jsonb) where id = d.id;
  -- give back what the laptop needs to know: its name and the cancel requests for its jobs
  return jsonb_build_object(
    'name', d.name,
    'cancel', coalesce((select jsonb_agg(id) from public.jobs
                         where device_id = d.id and status = 'running' and cancel_requested), '[]'::jsonb));
end $$;

create or replace function public.worker_claim_job(p_token text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  d public.devices;
  j public.jobs;
  s public.app_settings;
begin
  d := public._device(p_token);
  update public.devices set last_seen = now() where id = d.id;
  -- a job whose laptop stopped renewing its lease is free again (after 3 tries it fails)
  update public.jobs set status = 'failed', error = 'The laptop stopped 3 times while making this. Try again.',
         finished_at = now()
   where status = 'running' and lease_until < now() and attempts >= 3;
  select * into j from public.jobs
   where (status = 'queued' or (status = 'running' and lease_until < now()))
     and not cancel_requested
   order by created_at
   limit 1
   for update skip locked;
  if not found then
    return null;
  end if;
  update public.jobs
     set status = 'running', device_id = d.id, lease_until = now() + interval '3 minutes',
         attempts = attempts + 1, started_at = coalesce(started_at, now()), stage = 'Starting',
         message = 'Your laptop took this job'
   where id = j.id
  returning * into j;
  select * into s from public.app_settings where id = 1;
  return to_jsonb(j) || jsonb_build_object(
    'llm_provider', coalesce(s.llm_provider, 'none'), 'llm_key', s.llm_key,
    'parent', (select to_jsonb(c) from public.clips c where c.id = j.parent_clip));
end $$;

-- progress, stage, message, video, moment_map, notes. Also renews the lease. Returns cancel_requested.
create or replace function public.worker_update_job(p_token text, p_job uuid, p_fields jsonb) returns boolean
language plpgsql security definer set search_path = public as $$
declare
  d public.devices;
  cancel boolean;
begin
  d := public._device(p_token);
  update public.jobs set
    lease_until = now() + interval '3 minutes',
    progress = coalesce((p_fields->>'progress')::real, progress),
    stage = coalesce(p_fields->>'stage', stage),
    message = coalesce(p_fields->>'message', message),
    video = coalesce(p_fields->'video', video),
    moment_map = coalesce(p_fields->'moment_map', moment_map),
    notes = coalesce(p_fields->'notes', notes),
    checkpoints = coalesce(p_fields->'checkpoints', checkpoints),
    drive_folder_link = coalesce(p_fields->>'drive_folder_link', drive_folder_link)
   where id = p_job and device_id = d.id and status = 'running'
  returning cancel_requested into cancel;
  if not found then
    raise exception 'This job is no longer assigned to this laptop';
  end if;
  update public.devices set last_seen = now() where id = d.id;
  return cancel;
end $$;

create or replace function public.worker_add_clip(p_token text, p_job uuid, p_clip jsonb) returns uuid
language plpgsql security definer set search_path = public as $$
declare
  d public.devices;
  new_id uuid;
  parent uuid;
begin
  d := public._device(p_token);
  select parent_clip into parent from public.jobs where id = p_job and device_id = d.id and status = 'running';
  if not found then
    raise exception 'This job is no longer assigned to this laptop';
  end if;
  insert into public.clips (job_id, number, title, reasons, start_s, end_s, score, transcript, link,
                            drive_file_id, drive_link, saved_path)
  values (coalesce((select job_id from public.clips where id = parent), p_job),
          coalesce((p_clip->>'number')::int, 1), left(p_clip->>'title', 200),
          coalesce(p_clip->'reasons', '[]'::jsonb), (p_clip->>'start')::real, (p_clip->>'end')::real,
          (p_clip->>'score')::real, left(p_clip->>'transcript', 4000), p_clip->>'link',
          p_clip->>'drive_file_id', p_clip->>'drive_link', p_clip->>'saved_path')
  returning id into new_id;
  if parent is not null then
    -- a re-cut replaces the old clip: hide the old one and send its file to the bin
    update public.clips set replaced_by = new_id, status = 'skipped' where id = parent;
    update public.clips set number = (select number from public.clips where id = parent) where id = new_id;
  end if;
  return new_id;
end $$;

create or replace function public.worker_finish_job(p_token text, p_job uuid, p_status text, p_error text,
                                                    p_fields jsonb) returns void
language plpgsql security definer set search_path = public as $$
declare d public.devices;
begin
  d := public._device(p_token);
  if p_status not in ('done', 'failed', 'cancelled') then
    raise exception 'Bad status %', p_status;
  end if;
  update public.jobs set
    status = p_status, error = left(p_error, 2000), finished_at = now(), lease_until = null,
    progress = case when p_status = 'done' then 1 else progress end,
    stage = case p_status when 'done' then 'Done' when 'cancelled' then 'Stopped' else 'Failed' end,
    message = coalesce(p_fields->>'message', message),
    video = coalesce(p_fields->'video', video),
    moment_map = coalesce(p_fields->'moment_map', moment_map),
    notes = coalesce(p_fields->'notes', notes),
    checkpoints = coalesce(p_fields->'checkpoints', checkpoints),
    drive_folder_link = coalesce(p_fields->>'drive_folder_link', drive_folder_link)
   where id = p_job and device_id = d.id;
end $$;

-- Clips you skipped on the website whose Drive file this laptop should move to the bin.
create or replace function public.worker_trash_list(p_token text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare d public.devices;
begin
  d := public._device(p_token);
  return coalesce((select jsonb_agg(jsonb_build_object('id', c.id, 'drive_file_id', c.drive_file_id,
                                                       'saved_path', c.saved_path))
                     from public.clips c
                    where c.status = 'skipped' and not c.trashed
                      and (c.drive_file_id is not null or c.saved_path is not null)), '[]'::jsonb);
end $$;

create or replace function public.worker_mark_trashed(p_token text, p_clip uuid) returns void
language plpgsql security definer set search_path = public as $$
declare d public.devices;
begin
  d := public._device(p_token);
  update public.clips set trashed = true where id = p_clip and status = 'skipped';
end $$;

-- ------------------------------------------------------------------ who may call what

revoke all on function public.is_owner() from public;
revoke all on function public._device(text) from public;
revoke all on function public.claim_ownership() from public;
revoke all on function public.create_pairing_code() from public;
grant execute on function public.is_owner() to authenticated;
grant execute on function public.claim_ownership() to authenticated;
grant execute on function public.create_pairing_code() to authenticated;

do $$
declare f text;
begin
  foreach f in array array[
    'pair_device(text, text)', 'worker_heartbeat(text, jsonb)', 'worker_claim_job(text)',
    'worker_update_job(text, uuid, jsonb)', 'worker_add_clip(text, uuid, jsonb)',
    'worker_finish_job(text, uuid, text, text, jsonb)', 'worker_trash_list(text)',
    'worker_mark_trashed(text, uuid)'] loop
    execute format('revoke all on function public.%s from public', f);
    execute format('grant execute on function public.%s to anon, authenticated', f);
  end loop;
end $$;

-- the website gets live updates for these tables
do $$
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    begin
      alter publication supabase_realtime add table public.jobs, public.clips, public.devices;
    exception when duplicate_object then null;
    end;
  end if;
end $$;
