-- SepSight cloud schema (Supabase / Postgres). Run once in the Supabase SQL editor.
-- The edge gateway writes with the service_role key (bypasses RLS). Browsers use the public anon key
-- and may only READ (RLS select policies). Only pseudonymised, hourly data is stored here; raw monitor
-- data and HL7 messages stay in the gateway's local SQLite. Demo data: PhysioNet 2019 (CC BY 4.0).

create table if not exists patients (
  pid text primary key, bed text, gender real, age real, mode text,
  first_ts timestamp, next_due timestamp, discharged timestamp, updated_at timestamptz default now());

create table if not exists vitals_hourly (
  pid text references patients(pid) on delete cascade, hour int, ts timestamp, vals jsonb,
  primary key (pid, hour));

create table if not exists scores (
  pid text references patients(pid) on delete cascade, hour int, ts timestamp, risk double precision,
  news2 int, level text, news jsonb, drivers jsonb, model text, primary key (pid, hour));

create table if not exists alerts (
  id bigint primary key, pid text references patients(pid) on delete cascade, hour int, ts timestamp,
  kind text, level text, message text, status text, ack_ts timestamp);

create table if not exists explanations (
  pid text references patients(pid) on delete cascade, hour int, kb_version text, created timestamp,
  payload jsonb, primary key (pid, hour, kb_version));

create table if not exists meta (key text primary key, value jsonb);

create index if not exists scores_pid_hour on scores (pid, hour desc);
create index if not exists alerts_status on alerts (status);

-- latest state per active patient (same shape as the gateway's GET /api/patients)
create or replace view patient_status with (security_invoker = true) as
select p.pid, p.bed, p.age, p.gender, p.mode, p.next_due,
       (select count(*) from alerts a where a.pid = p.pid and a.status = 'open') as open_alerts,
       v.vals as latest, s.hour, s.ts, s.risk, s.news2, s.level, s.news, s.drivers
from patients p
left join lateral (select * from scores x where x.pid = p.pid order by x.hour desc limit 1) s on true
left join lateral (select y.vals from vitals_hourly y where y.pid = p.pid order by y.hour desc limit 1) v on true
where p.discharged is null;

alter table patients enable row level security;
alter table vitals_hourly enable row level security;
alter table scores enable row level security;
alter table alerts enable row level security;
alter table explanations enable row level security;
alter table meta enable row level security;

do $$ declare t text; begin
  foreach t in array array['patients','vitals_hourly','scores','alerts','explanations','meta'] loop
    execute format('drop policy if exists "read %1$s" on %1$I', t);
    execute format('create policy "read %1$s" on %1$I for select to anon, authenticated using (true)', t);
  end loop;
end $$;

-- explicit Data API grants (needed when "Grant API access to new tables automatically" is OFF)
grant usage on schema public to anon, authenticated, service_role;
grant select on patients, vitals_hourly, scores, alerts, explanations, meta, patient_status to anon, authenticated;
grant select, insert, update, delete on patients, vitals_hourly, scores, alerts, explanations, meta to service_role;

-- live updates for the cloud dashboard
do $$ declare t text; begin
  foreach t in array array['patients','scores','alerts','explanations','meta'] loop
    begin execute format('alter publication supabase_realtime add table %I', t);
    exception when duplicate_object then null; end;
  end loop;
end $$;
