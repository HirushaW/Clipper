"""supabase/schema.sql on a real Postgres, with Supabase's auth pieces stubbed.

Run with a throwaway database:  CLIPPER_TEST_PG="postgresql://postgres@localhost:5432/postgres" pytest
Skipped when CLIPPER_TEST_PG is not set.
"""

import json
import os
import uuid
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
DSN = os.environ.get("CLIPPER_TEST_PG")
pytestmark = pytest.mark.skipif(not DSN, reason="set CLIPPER_TEST_PG to run the database tests")
SCHEMA = Path(__file__).resolve().parent.parent / "supabase" / "schema.sql"

STUB = """
drop schema if exists public cascade; create schema public;
grant usage on schema public to public;
drop schema if exists auth cascade; create schema auth;
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
end $$;
grant usage on schema auth to anon, authenticated;
create function auth.uid() returns uuid language sql stable as
  $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
grant execute on function auth.uid() to anon, authenticated;
"""
GRANTS = """
grant usage on schema public to anon, authenticated;
grant all on all tables in schema public to anon, authenticated;
"""


@pytest.fixture
def db():
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute(STUB)
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
        conn.execute(SCHEMA.read_text(encoding="utf-8"))   # running it twice must work
        conn.execute(GRANTS)                                # Supabase grants these by default
        yield conn


def as_user(conn, user=None, role="authenticated"):
    conn.execute(f"set role {role}")
    conn.execute("select set_config('request.jwt.claim.sub', %s, false)", (str(user) if user else "",))


def reset(conn):
    conn.execute("reset role")


def call(conn, sql, *args):
    return conn.execute(sql, args).fetchone()[0]


def test_first_user_becomes_owner_and_only_owner_sees_data(db):
    owner, stranger = uuid.uuid4(), uuid.uuid4()
    as_user(db, owner)
    assert call(db, "select public.claim_ownership()") is True
    db.execute("insert into public.jobs (source, permission_confirmed) values ('https://youtu.be/x', true)")
    as_user(db, stranger)
    assert call(db, "select public.claim_ownership()") is False
    assert db.execute("select count(*) from public.jobs").fetchone()[0] == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute("insert into public.jobs (source, permission_confirmed) values ('x', true)")
    as_user(db, None, "anon")
    assert db.execute("select count(*) from public.jobs").fetchone()[0] == 0
    with pytest.raises(psycopg.Error):
        call(db, "select public.create_pairing_code()")


def test_permission_tick_is_required(db):
    as_user(db, uuid.uuid4())
    call(db, "select public.claim_ownership()")
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("insert into public.jobs (source) values ('https://youtu.be/x')")


def paired(db):
    owner = uuid.uuid4()
    as_user(db, owner)
    call(db, "select public.claim_ownership()")
    code = call(db, "select public.create_pairing_code()")
    assert len(code) == 6
    as_user(db, None, "anon")
    token = call(db, "select public.pair_device(%s, %s)", code.lower(), "Hirusha laptop")
    with pytest.raises(psycopg.Error):
        call(db, "select public.pair_device(%s, %s)", code, "again")         # one use only
    return owner, token


def test_pairing_and_worker_flow(db):
    owner, token = paired(db)
    as_user(db, None, "anon")
    with pytest.raises(psycopg.Error):
        call(db, "select public.worker_claim_job(%s)", "wrong-token")
    assert call(db, "select public.worker_claim_job(%s)", token) is None

    as_user(db, owner)
    db.execute("update public.app_settings set llm_provider = 'groq', llm_key = 'k'")
    job_id = call(db, "insert into public.jobs (source, permission_confirmed, settings) "
                      "values ('https://youtu.be/abc', true, '{\"clips\": 3}') returning id")

    as_user(db, None, "anon")
    job = call(db, "select public.worker_claim_job(%s)", token)
    assert job["id"] == str(job_id) and job["status"] == "running" and job["llm_key"] == "k"
    assert call(db, "select public.worker_claim_job(%s)", token) is None      # not handed out twice
    fields = json.dumps({"progress": 0.5, "stage": "Finding moments", "video": {"title": "T"},
                         "checkpoints": {"steps": [{"key": "read", "state": "done"}], "clips": []}})
    assert call(db, "select public.worker_update_job(%s, %s, %s::jsonb)", token, job_id, fields) is False
    reset(db)
    assert call(db, "select checkpoints->'steps'->0->>'state' from public.jobs where id = %s", job_id) == "done"
    as_user(db, None, "anon")
    clip = json.dumps({"number": 1, "title": "Wow", "reasons": ["chat burst"], "start": 10, "end": 40,
                       "score": 0.9, "drive_file_id": "f1", "drive_link": "https://drive/f1"})
    clip_id = call(db, "select public.worker_add_clip(%s, %s, %s::jsonb)", token, job_id, clip)
    db.execute("select public.worker_finish_job(%s, %s, 'done', null, '{}'::jsonb)", (token, job_id))
    status = call(db, "select public.worker_heartbeat(%s, '{\"cpu\": 12}'::jsonb)", token)
    assert status["name"] == "Hirusha laptop" and status["cancel"] == []

    as_user(db, owner)
    row = db.execute("select status, progress, video->>'title' from public.jobs where id = %s", (job_id,)).fetchone()
    assert row == ("done", 1.0, "T")
    db.execute("update public.clips set status = 'skipped' where id = %s", (clip_id,))
    as_user(db, None, "anon")
    trash = call(db, "select public.worker_trash_list(%s)", token)
    assert trash == [{"id": str(clip_id), "drive_file_id": "f1", "saved_path": None}]
    db.execute("select public.worker_mark_trashed(%s, %s)", (token, clip_id))
    assert call(db, "select public.worker_trash_list(%s)", token) == []


def test_cancel_and_lease_failover(db):
    owner, token = paired(db)
    as_user(db, owner)
    job_id = call(db, "insert into public.jobs (source, permission_confirmed) values ('x', true) returning id")
    as_user(db, None, "anon")
    call(db, "select public.worker_claim_job(%s)", token)
    as_user(db, owner)
    db.execute("update public.jobs set cancel_requested = true where id = %s", (job_id,))
    as_user(db, None, "anon")
    assert call(db, "select public.worker_update_job(%s, %s, '{}'::jsonb)", token, job_id) is True
    assert call(db, "select public.worker_heartbeat(%s, '{}'::jsonb)", token)["cancel"] == [str(job_id)]

    # a laptop that went to sleep: its lease runs out and the job is handed out again
    reset(db)
    job2 = call(db, "insert into public.jobs (source, permission_confirmed) values ('y', true) returning id")
    db.execute("update public.jobs set status = 'running', lease_until = now() - interval '1 minute', attempts = 1 "
               "where id = %s", (job2,))
    as_user(db, None, "anon")
    again = call(db, "select public.worker_claim_job(%s)", token)
    assert again["id"] == str(job2) and again["attempts"] == 2
    reset(db)
    db.execute("update public.jobs set lease_until = now() - interval '1 minute', attempts = 3 where id = %s", (job2,))
    as_user(db, None, "anon")
    call(db, "select public.worker_claim_job(%s)", token)
    reset(db)
    assert db.execute("select status from public.jobs where id = %s", (job2,)).fetchone()[0] == "failed"


def test_recut_replaces_the_old_clip(db):
    owner, token = paired(db)
    as_user(db, owner)
    job_id = call(db, "insert into public.jobs (source, permission_confirmed) values ('x', true) returning id")
    as_user(db, None, "anon")
    call(db, "select public.worker_claim_job(%s)", token)
    old = call(db, "select public.worker_add_clip(%s, %s, %s::jsonb)", token, job_id,
               json.dumps({"number": 4, "start": 10, "end": 30, "drive_file_id": "old"}))
    db.execute("select public.worker_finish_job(%s, %s, 'done', null, '{}'::jsonb)", (token, job_id))
    as_user(db, owner)
    recut = call(db, "insert into public.jobs (kind, source, permission_confirmed, parent_clip) "
                     "values ('recut', 'x', true, %s) returning id", old)
    as_user(db, None, "anon")
    job = call(db, "select public.worker_claim_job(%s)", token)
    assert job["kind"] == "recut" and job["parent"]["start_s"] == 10
    new = call(db, "select public.worker_add_clip(%s, %s, %s::jsonb)", token, recut,
               json.dumps({"number": 1, "start": 8, "end": 30, "drive_file_id": "new"}))
    reset(db)
    rows = {r[0]: r[1:] for r in db.execute(
        "select drive_file_id, job_id::text, number, status, replaced_by::text from public.clips").fetchall()}
    assert rows["new"][0] == str(job_id) and rows["new"][1] == 4          # stays in the original video
    assert rows["old"][2] == "skipped" and rows["old"][3] == str(new)
