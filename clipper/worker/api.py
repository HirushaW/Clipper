"""Talks to the Supabase database through the worker_* functions (see supabase/schema.sql).

The laptop only knows the project's public key and its own device token. The token is checked by
the database on every call, so a stolen public key alone can't touch any job.
"""

from __future__ import annotations

import json
import time

import requests

TIMEOUT = 30


class ApiError(RuntimeError):
    pass


class NotPaired(ApiError):
    pass


class Api:
    def __init__(self, url: str, key: str, token: str | None = None, session=None):
        self.url = url.rstrip("/")
        self.key = key
        self.token = token
        self.http = session or requests.Session()

    def rpc(self, name: str, retries: int = 3, **params):
        headers = {"apikey": self.key, "Authorization": f"Bearer {self.key}",
                   "Content-Type": "application/json"}
        last = None
        for attempt in range(retries):
            try:
                response = self.http.post(f"{self.url}/rest/v1/rpc/{name}", headers=headers,
                                          data=json.dumps(params), timeout=TIMEOUT)
            except requests.RequestException as exc:
                last = ApiError(f"Can't reach the Clipper database ({exc.__class__.__name__}). Is the internet on?")
                time.sleep(2 * (attempt + 1))
                continue
            if response.status_code >= 500:
                last = ApiError(f"The Clipper database had a problem (HTTP {response.status_code}).")
                time.sleep(2 * (attempt + 1))
                continue
            if response.status_code >= 400:
                try:
                    message = response.json().get("message") or response.text
                except ValueError:
                    message = response.text
                if "not paired" in message.lower():
                    raise NotPaired(message)
                if response.status_code in (401, 403) and "pause" in message.lower():
                    raise ApiError("Your Supabase project is paused. Open supabase.com and press Restore.")
                raise ApiError(message[:500])
            if not response.content:
                return None
            return response.json()
        raise last or ApiError("Unknown error")

    # ---- calls
    def pair(self, code: str, name: str) -> str:
        self.token = self.rpc("pair_device", p_code=code, p_name=name)
        return self.token

    def heartbeat(self, status: dict) -> dict:
        return self.rpc("worker_heartbeat", p_token=self.token, p_status=status) or {}

    def claim(self) -> dict | None:
        return self.rpc("worker_claim_job", p_token=self.token)

    def update(self, job_id: str, **fields) -> bool:
        return bool(self.rpc("worker_update_job", p_token=self.token, p_job=job_id, p_fields=fields))

    def add_clip(self, job_id: str, clip: dict) -> str:
        return self.rpc("worker_add_clip", p_token=self.token, p_job=job_id, p_clip=clip)

    def finish(self, job_id: str, status: str, error: str | None = None, **fields) -> None:
        self.rpc("worker_finish_job", p_token=self.token, p_job=job_id, p_status=status,
                 p_error=error, p_fields=fields)

    def trash_list(self) -> list:
        return self.rpc("worker_trash_list", p_token=self.token) or []

    def mark_trashed(self, clip_id: str) -> None:
        self.rpc("worker_mark_trashed", p_token=self.token, p_clip=clip_id)
