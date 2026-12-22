create table public.mech_snapshots (
  run_id text not null, attempt integer not null, shard text not null, seq integer not null,
  received_at timestamptz not null default now(), elapsed_s double precision not null,
  phase text not null, finished boolean not null, lanes jsonb not null,
  primary key(run_id,attempt,shard,seq)
);
create index mech_snapshots_latest on public.mech_snapshots(run_id,attempt,shard,seq desc);
create table public.mech_verified (
  p integer not null,d integer not null,m text not null,left_offset integer not null,right_offset integer not null,
  gap integer not null, merit double precision not null,run_id text not null,shard text not null,
  received_at timestamptz not null default now(),
  primary key(p,d,m,left_offset,right_offset)
);
create table public.mech_dashboard_members (user_id uuid primary key references auth.users(id) on delete cascade);
alter table public.mech_snapshots enable row level security;
alter table public.mech_verified enable row level security;
alter table public.mech_dashboard_members enable row level security;
revoke all on public.mech_snapshots,public.mech_verified,public.mech_dashboard_members from anon,authenticated;
grant select on public.mech_snapshots,public.mech_verified,public.mech_dashboard_members to authenticated;
create policy mech_own_membership on public.mech_dashboard_members for select to authenticated using ((select auth.uid()) = user_id);
create policy mech_member_read_snapshots on public.mech_snapshots for select to authenticated using (exists(select 1 from public.mech_dashboard_members where user_id=(select auth.uid())));
create policy mech_member_read_verified on public.mech_verified for select to authenticated using (exists(select 1 from public.mech_dashboard_members where user_id=(select auth.uid())));
create view public.mech_latest with (security_invoker=true) as
select distinct on (run_id,attempt,shard) * from public.mech_snapshots order by run_id,attempt,shard,seq desc;
revoke all on public.mech_latest from anon,authenticated;
grant select on public.mech_latest to authenticated;
grant select,insert,update on public.mech_snapshots,public.mech_verified to service_role;

create table public.mech_candidates (
  p integer not null,d integer not null,m text not null,left_offset integer not null,right_offset integer not null,
  gap integer not null, merit double precision not null,run_id text not null,shard text not null,
  received_at timestamptz not null default now(),
  primary key(p,d,m,left_offset,right_offset)
);
alter table public.mech_candidates enable row level security;
revoke all on public.mech_candidates from anon,authenticated;
grant select on public.mech_candidates to authenticated;
grant select,insert,update on public.mech_candidates to service_role;
create policy mech_member_read_candidates on public.mech_candidates for select to authenticated using (exists(select 1 from public.mech_dashboard_members where user_id=(select auth.uid())));
