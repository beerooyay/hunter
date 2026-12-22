create table if not exists public.mech_git_runs (
 id text primary key check(id ~ '^[0-9]+$'), name text not null, branch text, status text not null, conclusion text, created_at timestamptz, updated_at timestamptz, started_at timestamptz, attempt integer, workflow_path text, head_sha text, synced_at timestamptz not null default now()
);
create table if not exists public.mech_archive (
 source text not null, source_row integer not null, expression text not null, gap bigint not null check(gap>0), merit double precision not null, family text, digits int, verification text not null, primary key(source,source_row)
);
create table if not exists public.mech_experiments (
 id uuid primary key default gen_random_uuid(), owner_id uuid not null default auth.uid(), created_at timestamptz not null default now(), label text not null check(length(label) between 1 and 100), duration_min integer not null check(duration_min between 1 and 300), workers integer[] not null check(cardinality(workers) between 1 and 20 and workers <@ ARRAY[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20]), family text not null check(length(family) between 1 and 80), min_digits integer not null check(min_digits between 1 and 1000000), max_digits integer not null check(max_digits between min_digits and 1000000), merit_target numeric not null check(merit_target between 1 and 100), notes text not null default '' check(length(notes)<=1000)
);
alter table public.mech_git_runs enable row level security;
alter table public.mech_archive enable row level security;
alter table public.mech_experiments enable row level security;
revoke all on public.mech_git_runs,public.mech_archive,public.mech_experiments from anon,authenticated;
grant select on public.mech_git_runs,public.mech_archive,public.mech_experiments to authenticated;
grant insert on public.mech_experiments to authenticated;
grant select,insert,update on public.mech_git_runs,public.mech_archive to service_role;
create policy mech_runs_member_read on public.mech_git_runs for select to authenticated using(exists(select 1 from public.mech_dashboard_members where user_id=(select auth.uid())));
create policy mech_archive_member_read on public.mech_archive for select to authenticated using(exists(select 1 from public.mech_dashboard_members where user_id=(select auth.uid())));
create policy mech_experiments_member_read on public.mech_experiments for select to authenticated using(exists(select 1 from public.mech_dashboard_members where user_id=(select auth.uid())));
create policy mech_experiments_member_insert on public.mech_experiments for insert to authenticated with check(owner_id=(select auth.uid()) and exists(select 1 from public.mech_dashboard_members where user_id=(select auth.uid())));
create index if not exists mech_runs_created on public.mech_git_runs(created_at desc);
create index if not exists mech_archive_family on public.mech_archive(family);
alter table public.mech_experiments add column if not exists execution_target text not null default 'github' check(execution_target in ('github','local-m4'));
