-- =====================================================
-- KASAM SELECTIONS — Supabase schema (4 tables). Run once in the SQL Editor.
-- RLS is OFF on purpose: only the Streamlit server talks to Supabase, using the
-- service_role key (kept in secrets). All access control is in the Python app.
-- Safe to re-run (IF NOT EXISTS).
-- =====================================================

create table if not exists users (
    id             bigint generated always as identity primary key,
    username       text unique not null,
    password_hash  text not null,
    role           text not null,          -- ADMIN / MANAGEMENT / CLUSTER_MANAGER / STORE_MANAGER / SALE_UPDATE
    store_code     text,
    cluster        text,
    email          text,
    is_active      boolean not null default true,
    page_access    text[] not null default '{}',
    created_at     timestamptz not null default now()
);

create table if not exists stores (
    store_code     text primary key,
    store_name     text not null,
    cluster        text,
    area           text,
    sft            numeric,
    opening_date   date,
    rent           numeric
);

create table if not exists login_logs (
    id            bigint generated always as identity primary key,
    username      text not null,
    login_time    timestamptz,
    logout_time   timestamptz,
    status        text not null            -- SUCCESS / FAILED / DISABLED
);
create index if not exists login_logs_user_time on login_logs (username, login_time desc);

create table if not exists sessions (
    token         text primary key,
    username      text not null,
    role          text,
    store_code    text,
    cluster       text,
    expires       timestamptz not null,
    login_time    timestamptz,
    last_seen     timestamptz
);
create index if not exists sessions_user on sessions (username);
