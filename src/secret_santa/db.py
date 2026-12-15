"""Thin Supabase (PostgREST) client for the draw job. Uses the service key."""

from datetime import date

import httpx

from .models import DEFAULT_LANGUAGE, Group, Notification, Participant


class DbError(RuntimeError):
    """A failed Supabase request. The message never contains credentials."""


class SupabaseDb:
    def __init__(self, url: str, service_key: str, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(
            base_url=url.rstrip("/") + "/rest/v1",
            headers={"apikey": service_key, "Authorization": f"Bearer {service_key}"},
            timeout=30,
        )

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        response = self._client.request(method, path, **kwargs)
        if response.is_error:
            try:
                detail = response.json().get("message", "")
            except ValueError:
                detail = ""
            raise DbError(f"{method} {path} failed with {response.status_code}: {detail}")
        return response

    def due_groups(self, today: date) -> list[Group]:
        """Open groups whose signup deadline is before `today`."""
        rows = self._request(
            "GET",
            "/groups",
            params={
                "select": "id,name,gift_date",
                "status": "eq.open",
                "signup_deadline": f"lt.{today.isoformat()}",
                "order": "signup_deadline",
            },
        ).json()
        return [Group(r["id"], r["name"], date.fromisoformat(r["gift_date"])) for r in rows]

    def participants(self, group_id: str) -> list[Participant]:
        """Confirmed participants only: the others never take part in the draw."""
        rows = self._request(
            "GET",
            "/participants",
            params={
                "select": "id,username,email",
                "group_id": f"eq.{group_id}",
                "confirmed_at": "not.is.null",
                "order": "created_at",
            },
        ).json()
        return [Participant(r["id"], r["username"], r["email"]) for r in rows]

    def draw_group(self, group_id: str, pairs: list[tuple[str, str]]) -> None:
        self._request(
            "POST",
            "/rpc/draw_group",
            json={
                "p_group_id": group_id,
                "p_pairs": [{"giver": giver, "receiver": receiver} for giver, receiver in pairs],
            },
        )

    def cancel_group(self, group_id: str) -> None:
        self._request("POST", "/rpc/cancel_group", json={"p_group_id": group_id})

    def pending_notifications(self) -> list[Notification]:
        rows = self._request("POST", "/rpc/pending_notifications", json={}).json()
        return [
            Notification(
                kind=r["kind"],
                ref_id=r["ref_id"],
                to_email=r["to_email"],
                to_name=r["to_name"],
                group_name=r["group_name"],
                gift_date=date.fromisoformat(r["gift_date"]),
                receiver_name=r["receiver_name"],
                confirm_token=r.get("confirm_token"),
                budget=r.get("budget"),
                language=r.get("language") or DEFAULT_LANGUAGE,
            )
            for r in rows
        ]

    def mark_notified(self, kind: str, ref_id: str) -> None:
        self._request("POST", "/rpc/mark_notified", json={"p_kind": kind, "p_ref_id": ref_id})
