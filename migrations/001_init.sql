create table if not exists devices (
  id serial primary key,
  ip text not null,
  mac text not null,
  vendor text not null default 'Unknown',
  hostname text,
  device_type text not null default 'Unknown',
  vlan integer,
  health_status text not null default 'unknown',
  latency_ms double precision,
  packet_loss double precision,
  zabbix_status text not null default 'pending',
  zabbix_hostid text,
  snmp_sysname text,
  snmp_sysdescr text,
  switch_port text,
  open_ports text not null default '[]',
  collector_id text,
  is_demo boolean not null default false,
  first_seen timestamptz not null default now(),
  last_seen timestamptz not null default now(),
  unique (ip, mac)
);

create table if not exists ip_conflicts (
  id serial primary key,
  ip text not null,
  status text not null default 'active',
  notes text,
  claims_json text not null default '[]',
  is_demo boolean not null default false,
  first_seen timestamptz not null default now(),
  last_seen timestamptz not null default now(),
  resolved_at timestamptz
);

create table if not exists collectors (
  id text primary key,
  name text not null,
  site text not null default '',
  status text not null default 'unknown',
  hostname text,
  version text,
  subnets_json text not null default '[]',
  vlans_json text not null default '[]',
  snmp_version text not null default '2c',
  snmp_community text,
  snmp_v3_user text,
  snmp_v3_auth text,
  snmp_v3_priv text,
  scan_requested boolean not null default false,
  is_demo boolean not null default false,
  last_seen timestamptz,
  last_scan_at timestamptz
);

create table if not exists alerts (
  id serial primary key,
  severity text not null default 'info',
  title text not null,
  message text not null,
  device_ip text,
  is_demo boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists settings (
  key text primary key,
  value text not null default ''
);

create index if not exists idx_devices_ip on devices (ip);
create index if not exists idx_conflicts_ip on ip_conflicts (ip);
