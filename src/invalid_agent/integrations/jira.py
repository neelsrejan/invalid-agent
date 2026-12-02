"""Jira Cloud Free adapter.

No credentials → dry-run JSON on disk. The graph never opens a socket in
that mode. With ``JIRA_BASE_URL`` (or ``JIRA_SITE``), ``JIRA_EMAIL``, and
``JIRA_API_TOKEN`` set, ``LiveJira`` posts to ``/rest/api/3/issue``. A
transport failure is recorded on the payload and does not raise, so the
rest of the case still finishes. The token is not part of ``__repr__``.

``TicketBoard`` is the guided-page client: create, search, comment,
transition, and link. The page calls it only from an explicit button.
Comments carry an ``[inv-sync:ticket:step]`` marker so a repeat click does
not post or transition again.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from pathlib import Path
from typing import Any, Protocol

from invalid_agent.config import Settings
from invalid_agent.integrations.jira_constants import POINTS_PROPERTY, SPRINT_NAME, points_label


class Transport(Protocol):
    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]: ...


def _adf(text: str) -> dict[str, Any]:
    return {
        "type": "doc",
        "version": 1,
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
    }


def _adf_lines(text: str) -> dict[str, Any]:
    """One paragraph per line. Jira Cloud rejects a raw newline inside a text node."""
    rows = str(text or "").split("\n") or [" "]
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": line if line else " "}]}
            for line in rows
        ],
    }


class HttpxTransport:
    def __init__(self, base_url: str, email: str, token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._email = email
        self._token = token

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        import httpx

        response = httpx.request(
            method,
            f"{self.base_url}{path}",
            json=body,
            auth=(self._email, self._token),
            headers={"Accept": "application/json"},
            timeout=10.0,
        )
        response.raise_for_status()
        if not response.content:
            return {}
        return response.json()


class DryRunJira:
    """Local mirror of the epic and the stories. Keys are SIM-* so they cannot be confused with a real board."""

    mode = "dry-run"

    def __init__(self, path: Path, project: str = "INV") -> None:
        self.path = path
        self.project = project

    def __repr__(self) -> str:
        return f"DryRunJira(path={str(self.path)!r}, project={self.project!r})"

    def sync(self, plan: dict[str, Any]) -> dict[str, Any]:
        existing = _read(self.path)
        return _upsert(existing, plan, self.project, self.mode, creator=_local_creator(existing), path=self.path)


def source_label(plan: dict[str, Any]) -> str:
    """openfda for the public MAUDE cases, simulation for the synthetic file."""
    if plan.get("data_backend") == "openfda" or plan.get("denominator") == "reported_events":
        return "openfda"
    return "simulation"


def case_label(plan: dict[str, Any]) -> str:
    raw = str(plan.get("scenario_id") or "case")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in raw)
    return f"case-{safe}"


def _search_jql(project: str, plan: dict[str, Any]) -> str:
    return f'project = {jql_project(project)} AND labels = "{case_label(plan)}"'


class LiveJira:
    mode = "live"

    def __init__(self, settings: Settings, path: Path, transport: Transport | None = None) -> None:
        self.project = settings.jira_project_key
        self.path = path
        self._email = settings.jira_email
        self._transport = transport or HttpxTransport(
            settings.jira_base_url, settings.jira_email, settings.jira_api_token
        )

    def __repr__(self) -> str:
        return f"LiveJira(project={self.project!r}, email={self._email!r})"

    def search(self, jql: str) -> list[dict[str, Any]]:
        payload = self._transport.request(
            "POST",
            "/rest/api/3/search/jql",
            {"jql": jql, "maxResults": 50, "fields": ["summary", "labels", "status"]},
        )
        issues = payload.get("issues") or []
        return list(issues) if isinstance(issues, list) else []

    def sync(self, plan: dict[str, Any]) -> dict[str, Any]:
        existing = _read(self.path)
        source = source_label(plan)
        label = case_label(plan)
        try:
            found = self.search(_search_jql(self.project, plan))
        except Exception as exc:
            return _record_failure(existing, self.path, self.project, self.mode, exc, self._email)
        if found:
            payload = _from_remote(found, plan, self.project, self.mode, source, label)
            _write(self.path, payload)
            return payload

        def creator(kind: str, summary: str, body: str, parent_key: str = "") -> dict[str, Any]:
            fields: dict[str, Any] = {
                "project": {"key": self.project},
                "summary": summary[:255],
                "issuetype": {"name": "Epic" if kind == "epic" else "Task"},
                "labels": ["invalid-bot", source, label],
                "description": _adf(body),
            }
            # Team-managed Jira Cloud parents a task to an epic with this field.
            if parent_key and kind != "epic":
                fields["parent"] = {"key": parent_key}
            payload = {"fields": fields}
            created = self._transport.request("POST", "/rest/api/3/issue", payload)
            return {"id": str(created.get("id", "")), "key": str(created.get("key", ""))}

        try:
            return _upsert(existing, plan, self.project, self.mode, creator=creator, path=self.path)
        except Exception as exc:  # the demo still has the local file
            return _record_failure(existing, self.path, self.project, self.mode, exc, self._email)


class ReadOnlyJira:
    """Public-page client. Search and link. Never creates an issue."""

    mode = "live-read"

    def __init__(self, settings: Settings, path: Path, transport: Transport | None = None) -> None:
        self.project = settings.jira_project_key
        self.path = path
        self._email = settings.jira_email
        self._transport = transport or HttpxTransport(
            settings.jira_base_url, settings.jira_email, settings.jira_api_token
        )

    def __repr__(self) -> str:
        return f"ReadOnlyJira(project={self.project!r}, email={self._email!r})"

    def sync(self, plan: dict[str, Any]) -> dict[str, Any]:
        source = source_label(plan)
        label = case_label(plan)
        try:
            payload = self._transport.request(
                "POST",
                "/rest/api/3/search/jql",
                {"jql": _search_jql(self.project, plan), "maxResults": 50, "fields": ["summary", "labels", "status"]},
            )
            found = list(payload.get("issues") or [])
        except Exception as exc:
            existing = _read(self.path)
            return _record_failure(existing, self.path, self.project, self.mode, exc, self._email)
        record = _from_remote(found, plan, self.project, self.mode, source, label)
        if not found:
            record["note"] = "No live issues yet. The owner runs: python -m invalid_agent.integrations.jira seed"
        _write(self.path, record)
        return record


EPIC_SUMMARY = "Manufacturer complaint tickets (independent review)"
COMPLAINT_LABEL = "manufacturer-complaint"
CREATE_LIMIT = 25
# A walk is about 13 creates. 150 leaves room for several visitors and our own
# QA walks. The session cap stays 25.
DAILY_CREATE_LIMIT = 150
# One four-week walk is about 84 HTTP writes. 120 stops a runaway session
# without blocking the story. The daily cap is shared by every visitor.
SESSION_WRITE_LIMIT = 120
DAILY_WRITE_LIMIT = 600
# Creates and syncs stop this many writes before the daily cap. Closing a
# ticket this session created does not draw on that budget at all.
CLOSE_RESERVE = 120
VISITOR_LABEL = "inv-visitor"
CLEANED_LABEL = "inv-cleaned"
CLEANUP_AGE = "-7d"
CLEANUP_DELETE_LIMIT = 200
_PROTECTED_ISSUE_MAX = 39
_STATUS_RANK = {"to do": 0, "in progress": 1, "done": 2}

_FIELD_MAPS: dict[str, dict[str, str]] = {}
_RELATES: dict[str, str] = {}
_EPICS: dict[str, str] = {}


def clear_board_caches() -> None:
    _FIELD_MAPS.clear()
    _RELATES.clear()
    _EPICS.clear()


def _forget_epic(key: str) -> None:
    for cache_key, cached in list(_EPICS.items()):
        if cached == key:
            del _EPICS[cache_key]


def _exception_is_gone(exc: Exception) -> bool:
    """A read that finds nothing left is success, not a failure."""
    if isinstance(exc, KeyError):
        return True
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status == 404:
        return True
    return bool(re.search(r"\b404\b", f"{type(exc).__name__}: {exc}"))


def review_marker(ticket_id: str, step: str) -> str:
    """Hidden comment tag. A later sync skips the step when this text is already there."""
    return f"[inv-sync:{ticket_id}:{step}]"


def ticket_label(ticket_id: str, case_id: str) -> str:
    """One Jira label per in-app ticket and case, so a search can reuse the issue."""
    def safe(value: str) -> str:
        return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in value)

    return f"inv-ticket-{safe(str(ticket_id))}-{safe(str(case_id or 'case'))}"


def _points_match(value: Any, points: int) -> bool:
    try:
        return float(value) == float(points)
    except (TypeError, ValueError):
        return False


def jql_project(project: str) -> str:
    """Keep only Jira project-key characters so the key is safe in JQL."""
    return re.sub(r"[^A-Za-z0-9]+", "", str(project or "")) or "INV"


def visitor_cleanup_jql(project: str = "INV") -> str:
    """Only visitor issues older than 7 days. Owner tickets are not in this query."""
    return (
        f'project = {jql_project(project)} AND labels = "{VISITOR_LABEL}" '
        f'AND labels not in ("{CLEANED_LABEL}") AND created <= {CLEANUP_AGE}'
    )


def utc_day() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).date().isoformat()


def protected_issue(key: str) -> bool:
    """INV-1 through INV-39 are the owner's seeded issues. Cleanup never deletes them."""
    match = re.fullmatch(r"INV-(\d+)", str(key or ""))
    if not match:
        return False
    number = int(match.group(1))
    return 1 <= number <= _PROTECTED_ISSUE_MAX


def session_label(session_id: str) -> str:
    """Session label, or empty when the id is missing.

    An empty id must not become the shared label ``inv-session-session``.
    """
    safe = "".join(ch for ch in str(session_id or "") if ch.isalnum())[:16]
    if not safe:
        return ""
    return f"inv-session-{safe}"


def visitor_comment_marker(session_id: str) -> str:
    return f"[inv-visitor:{session_label(session_id)}]"


class WriteCapReached(Exception):
    def __init__(self, result: dict[str, Any]) -> None:
        self.result = result


class DailyWriteLedger:
    """Site-wide write count for one UTC date."""

    def __init__(self, path: Path | None, today: str, limit: int = DAILY_WRITE_LIMIT) -> None:
        self.path = path
        self.today = today
        self.limit = limit
        self.count = 0
        self._load()

    def _load(self) -> None:
        if self.path is None or not self.path.is_file():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if str(payload.get("date") or "") != self.today:
            return
        self.count = int(payload.get("writes") or 0)

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({"date": self.today, "writes": self.count}),
            encoding="utf-8",
        )

    def allow(self) -> bool:
        """True when a create or a sync may still write.

        The last ``CLOSE_RESERVE`` writes are not available to creates or
        syncs. Closing this session's issues does not call this.
        """
        reserve = CLOSE_RESERVE if self.limit > CLOSE_RESERVE else 0
        return self.count < self.limit - reserve

    def add(self) -> None:
        self._load()
        self.count += 1
        self._save()


def owner_passcode_matches(entered: str, expected: str) -> bool:
    """Compare UTF-8 passcodes without leaking length through timing."""
    if not expected:
        return False
    left = hashlib.sha256((entered or "").encode("utf-8")).digest()
    right = hashlib.sha256(str(expected).encode("utf-8")).digest()
    return hmac.compare_digest(left, right)


def _transition_id(options: list[Any], status_name: str) -> str:
    target = status_name.casefold()
    for item in options:
        if not isinstance(item, dict):
            continue
        dest = str((item.get("to") or {}).get("name") or "")
        label = str(item.get("name") or "")
        if dest.casefold() == target or label.casefold() == target:
            return str(item.get("id") or "")
    return ""


def _adf_text(node: Any) -> str:
    if isinstance(node, dict):
        if node.get("type") == "text":
            return str(node.get("text") or "")
        return "".join(_adf_text(child) for child in node.get("content") or [])
    if isinstance(node, list):
        return "".join(_adf_text(child) for child in node)
    return ""


class _MeteredTransport:
    """Count POST, PUT, and DELETE. Search is a POST and does not count."""

    def __init__(self, inner: Transport, board: TicketBoard) -> None:
        self._inner = inner
        self._board = board

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        writing = str(method or "").upper() in {"POST", "PUT", "DELETE"} and "/search/jql" not in str(path or "")
        if writing:
            blocked = self._board._write_block()
            if blocked is not None:
                raise WriteCapReached(blocked)
        result = self._inner.request(method, path, body)
        if writing:
            self._board._write_commit()
        return result


class TicketBoard:
    """Jira Cloud REST v3 board for the guided-week tickets.

    Methods are create, search, comment, transition, and link. Nothing here
    runs until one of those is called. Transition ids come from
    ``GET /issue/{key}/transitions``. The link type is the site's "relates"
    type, discovered from ``/issueLinkType``.
    """

    def __init__(
        self,
        settings: Settings,
        transport: Transport | None = None,
        create_limit: int = CREATE_LIMIT,
        daily_limit: int = DAILY_CREATE_LIMIT,
        *,
        owner: bool = False,
        visitor: bool = False,
        session_id: str = "",
        session_writes: int = 0,
        session_write_limit: int = SESSION_WRITE_LIMIT,
        daily_write_limit: int = DAILY_WRITE_LIMIT,
        ledger: DailyWriteLedger | None = None,
    ) -> None:
        self.project = settings.jira_project_key or "INV"
        self.site = (settings.jira_base_url or "").rstrip("/")
        self.create_limit = create_limit
        self.daily_limit = daily_limit
        self.owner = owner
        self.visitor = visitor and not owner
        self.session_id = str(session_id or "")
        if self.visitor and not session_label(self.session_id):
            import secrets

            self.session_id = secrets.token_hex(4)
        self.session_writes = int(session_writes)
        self.session_write_limit = session_write_limit
        self.daily_write_limit = daily_write_limit
        self.ledger = ledger
        self._meter_close = False
        self._email = settings.jira_email
        self._token = settings.jira_api_token
        raw = transport or HttpxTransport(self.site, self._email, self._token)
        self._transport = _MeteredTransport(raw, self)
        self._fields: dict[str, str] | None = None
        self._relates: str = ""
        self._issue_cache: dict[str, dict[str, Any]] = {}

    def _write_block(self) -> dict[str, Any] | None:
        if self.owner:
            return None
        if self.session_writes >= self.session_write_limit:
            return self._rate_limited(self.session_write_limit, scope="session-writes")
        # Any visitor move to Done, including the hop it needs, and a cleanup
        # delete, stay outside the daily budget. The session cap above still applies.
        if self._meter_close:
            return None
        if self.ledger is not None and not self.ledger.allow():
            limited = self._rate_limited(self.ledger.limit, scope="daily-writes")
            return limited
        return None

    def _write_commit(self) -> None:
        if self.owner:
            return
        self.session_writes += 1
        if self._meter_close or self.ledger is None:
            return
        self.ledger.add()

    def __repr__(self) -> str:
        return f"TicketBoard(project={self.project!r}, site={self.site!r})"

    def browse(self, key: str) -> str:
        if not key or not self.site:
            return ""
        return f"{self.site}/browse/{key}"

    def search(self, jql: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        token = ""
        for _page in range(40):
            body: dict[str, Any] = {
                "jql": jql,
                "maxResults": 50,
                "fields": ["summary", "labels", "status", "issuetype"],
            }
            if token:
                body["nextPageToken"] = token
            payload = self._transport.request("POST", "/rest/api/3/search/jql", body)
            issues = payload.get("issues") if isinstance(payload, dict) else None
            if isinstance(issues, list):
                found.extend(item for item in issues if isinstance(item, dict))
            token = str((payload or {}).get("nextPageToken") or "") if isinstance(payload, dict) else ""
            if not token:
                break
        return found

    def create(self, fields: dict[str, Any]) -> dict[str, str]:
        payload = self._transport.request("POST", "/rest/api/3/issue", {"fields": fields})
        if not isinstance(payload, dict) or not payload.get("key"):
            raise RuntimeError("Jira returned no issue key")
        return {"id": str(payload.get("id") or ""), "key": str(payload.get("key") or "")}

    def comment(self, key: str, text: str) -> None:
        if not self._visitor_may_write(key):
            return
        self._transport.request("POST", f"/rest/api/3/issue/{key}/comment", {"body": _adf_lines(text)})

    def transition(self, key: str, status_name: str) -> dict[str, Any]:
        """Move to ``status_name`` using a transition id returned by the site.

        A visitor move to Done does not use the daily write budget. That is
        every Done move this session is allowed to make, not only
        ``close_session_issues``, and it includes the In Progress hop Done
        sometimes needs. Creates, comments, labels, and any other status
        still use the daily budget. The session write cap still applies.
        """
        if not self._visitor_may_write(key):
            return self._visitor_refused(key)
        close = self.visitor and str(status_name or "").casefold() == "done"
        previous = self._meter_close
        if close:
            self._meter_close = True
        try:
            return self._transition(key, status_name, hop=True)
        except WriteCapReached as cap:
            return cap.result
        finally:
            self._meter_close = previous

    def delete_issue(self, key: str) -> dict[str, Any]:
        if protected_issue(key):
            return {"ok": False, "action": "skipped", "key": key, "error": "protected", "creates": 0}
        if not self._visitor_may_write(key):
            if self._issue_is_gone(key):
                return self._ok("already", key, creates=0)
            return self._visitor_refused(key)
        # A delete of this session's issue is a close. It uses the close
        # reserve, not the create budget. The session write cap still applies.
        previous = self._meter_close
        self._meter_close = True
        try:
            self._transport.request("DELETE", f"/rest/api/3/issue/{key}", None)
            _forget_epic(key)
            self._issue_cache.pop(key, None)
            return self._ok("deleted", key, creates=0)
        except WriteCapReached as cap:
            return cap.result
        except Exception as exc:
            if self._issue_is_gone(key):
                self._issue_cache.pop(key, None)
                return self._ok("already", key, creates=0)
            return self._failure(exc, key=key)
        finally:
            self._meter_close = previous

    def _issue_is_gone(self, key: str) -> bool:
        """True only when a fresh read says this key is not on the site."""
        try:
            self._transport.request("GET", f"/rest/api/3/issue/{key}?fields=status", None)
        except Exception as exc:
            return _exception_is_gone(exc)
        return False

    def _transition(self, key: str, status_name: str, *, hop: bool) -> dict[str, Any]:
        current = self._transport.request("GET", f"/rest/api/3/issue/{key}?fields=status", None)
        status = ""
        if isinstance(current, dict):
            status = str(((current.get("fields") or {}).get("status") or {}).get("name") or "")
        if status:
            self._remember_issue(key, status=status)
        have = status.casefold()
        want = status_name.casefold()
        if have in _STATUS_RANK and want in _STATUS_RANK and _STATUS_RANK[have] > _STATUS_RANK[want]:
            return {"ok": True, "action": "skipped", "key": key}
        if have == want:
            return {"ok": True, "action": "already", "key": key}
        listed = self._transport.request("GET", f"/rest/api/3/issue/{key}/transitions", None)
        options = (listed.get("transitions") if isinstance(listed, dict) else None) or []
        chosen = _transition_id(options, status_name)
        if not chosen and hop and status_name.casefold() == "done":
            via = _transition_id(options, "In Progress")
            if via:
                self._transport.request(
                    "POST",
                    f"/rest/api/3/issue/{key}/transitions",
                    {"transition": {"id": via}},
                )
                moved: dict[str, Any] = {"ok": False, "action": "error", "key": key, "error": "NoTransition"}
                for _attempt in range(2):
                    moved = self._transition(key, status_name, hop=False)
                    if moved.get("action") != "error":
                        return moved
                return moved
        if not chosen:
            return {"ok": False, "action": "error", "key": key, "error": "NoTransition"}
        self._transport.request(
            "POST",
            f"/rest/api/3/issue/{key}/transitions",
            {"transition": {"id": chosen}},
        )
        self._remember_issue(key, status=status_name)
        return {"ok": True, "action": "transitioned", "key": key, "to": status_name}

    def link(self, left: str, right: str) -> dict[str, Any]:
        """Relate two issues. A second call for the same pair does not post."""
        if not self._visitor_may_write(left) or not self._visitor_may_write(right):
            return self._visitor_refused(left)
        try:
            return self._link(left, right)
        except WriteCapReached as cap:
            return cap.result
        except Exception as exc:
            return self._failure(exc, key=left)

    def _link(self, left: str, right: str) -> dict[str, Any]:
        if not left or not right or left == right:
            return {"ok": True, "action": "skipped", "key": left}
        current = self._transport.request("GET", f"/rest/api/3/issue/{left}?fields=issuelinks", None)
        links = ((current.get("fields") or {}).get("issuelinks") if isinstance(current, dict) else None) or []
        for row in links:
            if not isinstance(row, dict):
                continue
            for side in ("inwardIssue", "outwardIssue"):
                if str((row.get(side) or {}).get("key") or "") == right:
                    return {"ok": True, "action": "skipped", "key": left}
        self._transport.request(
            "POST",
            "/rest/api/3/issueLink",
            {
                "type": {"name": self._relates_name()},
                "inwardIssue": {"key": left},
                "outwardIssue": {"key": right},
            },
        )
        return {"ok": True, "action": "linked", "key": left}

    def add_labels(self, key: str, labels: list[str]) -> dict[str, Any]:
        if not self._visitor_may_write(key):
            return self._visitor_refused(key)
        wanted = [label for label in labels if label]
        if not wanted:
            return {"ok": True, "action": "skipped", "key": key}
        self._transport.request(
            "PUT",
            f"/rest/api/3/issue/{key}",
            {"update": {"labels": [{"add": label} for label in wanted]}},
        )
        return {"ok": True, "action": "labeled", "key": key}

    def file_ticket(
        self,
        *,
        ticket_id: str,
        case_id: str,
        summary: str,
        description: str,
        creates_used: int,
        extra_labels: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a Task under the complaint epic, or reuse the issue with this ticket's label."""
        try:
            return self._file_ticket(
                ticket_id=ticket_id,
                case_id=case_id,
                summary=summary,
                description=description,
                creates_used=creates_used,
                extra_labels=extra_labels or [],
            )
        except WriteCapReached as cap:
            return cap.result
        except Exception as exc:
            return self._failure(exc)

    def sync_step(
        self,
        *,
        ticket_id: str,
        key: str,
        step: str,
        body: str,
        status: str = "",
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        """Comment, label, and maybe transition. Skip all three when the marker is already on the issue."""
        try:
            return self._sync_step(
                ticket_id=ticket_id,
                key=key,
                step=step,
                body=body,
                status=status,
                labels=labels or [],
            )
        except WriteCapReached as cap:
            return cap.result
        except Exception as exc:
            return self._failure(exc, key=key)

    def ensure_points(self, key: str, points: int) -> dict[str, Any]:
        """Set story points on the discovered field, or the property and a points-N label."""
        try:
            return self._ensure_points(key, int(points))
        except WriteCapReached as cap:
            return cap.result
        except Exception as exc:
            return self._failure(exc, key=key)

    def issue_status(self, key: str) -> dict[str, Any]:
        try:
            payload = self._transport.request("GET", f"/rest/api/3/issue/{key}?fields=status", None)
            name = ""
            if isinstance(payload, dict):
                name = str(((payload.get("fields") or {}).get("status") or {}).get("name") or "")
            return {"ok": True, "action": "status", "key": key, "status": name, "creates": 0, "url": self.browse(key)}
        except Exception as exc:
            return self._failure(exc, key=key)

    def ensure_sprint(self, keys: list[str], *, creates_used: int) -> dict[str, Any]:
        """Assign keys to the investigation sprint when the Agile API allows it."""
        try:
            return self._ensure_sprint(keys, creates_used=creates_used)
        except WriteCapReached as cap:
            return cap.result
        except Exception as exc:
            failed = self._failure(exc)
            failed["supported"] = False
            failed["reason"] = failed.get("error") or "error"
            return failed

    def _story_points_field(self) -> str:
        found = self._field_map()
        for name in ("Story Points", "Story point estimate"):
            if found.get(name):
                return found[name]
        return ""

    def _ensure_points(self, key: str, points: int) -> dict[str, Any]:
        if not self._visitor_may_write(key):
            return self._visitor_refused(key)
        field = self._story_points_field()
        if field:
            try:
                current = self._transport.request("GET", f"/rest/api/3/issue/{key}?fields={field}", None)
                value = ((current.get("fields") or {}) if isinstance(current, dict) else {}).get(field)
                wrote = False
                if not _points_match(value, points):
                    self._transport.request("PUT", f"/rest/api/3/issue/{key}", {"fields": {field: points}})
                    wrote = True
                cleaned = self._reconcile_points_labels(key, None)
                if not wrote and not cleaned:
                    return self._ok("skipped", key, creates=0)
                return {**self._ok("points-field", key, creates=0), "field": field}
            except Exception:
                pass
        stored = self._read_points_property(key)
        label = points_label(points)
        wrote = False
        if not _points_match(stored, points):
            self._transport.request(
                "PUT",
                f"/rest/api/3/issue/{key}/properties/{POINTS_PROPERTY}",
                {"points": points},
            )
            wrote = True
        cleaned = self._reconcile_points_labels(key, label)
        if not wrote and not cleaned:
            return self._ok("skipped", key, creates=0)
        return {**self._ok("points-property", key, creates=0), "label": label}

    def _reconcile_points_labels(self, key: str, wanted: str | None) -> bool:
        """Drop points-N labels that are not the current count. Return whether a label changed."""
        payload = self._transport.request("GET", f"/rest/api/3/issue/{key}?fields=labels", None)
        current = ((payload.get("fields") or {}) if isinstance(payload, dict) else {}).get("labels") or []
        labels = [str(item) for item in current]
        stale = [label for label in labels if label.startswith("points-") and label != wanted]
        missing = bool(wanted) and wanted not in labels
        if not stale and not missing:
            return False
        update = [{"remove": label} for label in stale]
        if missing and wanted:
            update.append({"add": wanted})
        self._transport.request("PUT", f"/rest/api/3/issue/{key}", {"update": {"labels": update}})
        return True

    def _read_points_property(self, key: str) -> int | None:
        try:
            payload = self._transport.request(
                "GET",
                f"/rest/api/3/issue/{key}/properties/{POINTS_PROPERTY}",
                None,
            )
        except Exception:
            return None
        value = payload.get("value") if isinstance(payload, dict) else None
        if isinstance(value, dict) and "points" in value:
            return int(value["points"])
        return None

    def _ensure_sprint(self, keys: list[str], *, creates_used: int) -> dict[str, Any]:
        probe = self._sprint_probe()
        if not probe.get("supported"):
            return probe
        sprint_id = probe.get("sprint_id")
        creates = 0
        if not sprint_id:
            if creates_used + 1 > self.create_limit:
                limited = self._rate_limited(self.create_limit, scope="session")
                limited["supported"] = True
                return limited
            created = self._transport.request(
                "POST",
                "/rest/agile/1.0/sprint",
                {"name": SPRINT_NAME, "originBoardId": probe["board_id"]},
            )
            sprint_id = created.get("id") if isinstance(created, dict) else None
            if not sprint_id:
                return {**self._failure(RuntimeError("Jira returned no sprint")), "supported": False, "reason": "no sprint"}
            creates = 1
            probe["sprint_id"] = sprint_id
        wanted = [key for key in keys if key]
        if wanted:
            present = self._sprint_issue_keys(int(sprint_id))
            missing = [key for key in wanted if key not in present]
            if missing:
                self._transport.request(
                    "POST",
                    f"/rest/agile/1.0/sprint/{sprint_id}/issue",
                    {"issues": missing},
                )
        return {
            "ok": True,
            "action": "sprint" if creates or wanted else "skipped",
            "supported": True,
            "reason": "sprint",
            "board_id": probe.get("board_id"),
            "sprint_id": sprint_id,
            "sprint_name": SPRINT_NAME,
            "creates": creates,
            "key": wanted[0] if wanted else "",
            "url": "",
            "error": "",
        }

    def _sprint_probe(self) -> dict[str, Any]:
        try:
            payload = self._transport.request(
                "GET",
                f"/rest/agile/1.0/board?projectKeyOrId={jql_project(self.project)}",
                None,
            )
        except Exception as exc:
            return {"ok": True, "supported": False, "reason": type(exc).__name__, "creates": 0, "action": "no-sprint"}
        values = payload.get("values") if isinstance(payload, dict) else None
        if not values:
            return {"ok": True, "supported": False, "reason": "no board", "creates": 0, "action": "no-sprint"}
        board_id = values[0].get("id")
        try:
            listed = self._transport.request(
                "GET",
                f"/rest/agile/1.0/board/{board_id}/sprint?state=active,future",
                None,
            )
        except Exception as exc:
            return {
                "ok": True,
                "supported": False,
                "reason": type(exc).__name__,
                "board_id": board_id,
                "creates": 0,
                "action": "no-sprint",
            }
        sprints = listed.get("values") if isinstance(listed, dict) else None
        sprint_id = None
        for sprint in sprints or []:
            if not isinstance(sprint, dict):
                continue
            if str(sprint.get("state") or "").casefold() == "closed":
                continue
            if str(sprint.get("name") or "") == SPRINT_NAME:
                sprint_id = sprint.get("id")
                break
        return {
            "ok": True,
            "supported": True,
            "reason": "sprint",
            "board_id": board_id,
            "sprint_id": sprint_id,
            "creates": 0,
            "action": "sprint",
        }

    def _sprint_issue_keys(self, sprint_id: int) -> set[str]:
        payload = self._transport.request("GET", f"/rest/agile/1.0/sprint/{sprint_id}/issue", None)
        issues = payload.get("issues") if isinstance(payload, dict) else None
        return {str(issue.get("key") or "") for issue in issues or [] if isinstance(issue, dict)}

    def _file_ticket(
        self,
        *,
        ticket_id: str,
        case_id: str,
        summary: str,
        description: str,
        creates_used: int,
        extra_labels: list[str],
    ) -> dict[str, Any]:
        label = ticket_label(ticket_id, case_id)
        # The ticket label includes this session, so a prior visitor's issue
        # with the same task id cannot be reused.
        if self.visitor:
            suffix = session_label(self.session_id).removeprefix("inv-session-")
            if suffix:
                label = f"{label}-{suffix}"
        clauses = [f"project = {jql_project(self.project)}", f'labels = "{label}"']
        if self.visitor:
            clauses.append(f'labels = "{session_label(self.session_id)}"')
        else:
            clauses.append(f'labels not in ("{VISITOR_LABEL}")')
        found = self.search(" AND ".join(clauses))
        for issue in found:
            labels = (issue.get("fields") or {}).get("labels") or []
            issue_key = str(issue.get("key") or "")
            if label not in labels or not issue_key:
                continue
            if self.visitor and (
                VISITOR_LABEL not in labels or session_label(self.session_id) not in labels
            ):
                continue
            if not self.visitor and VISITOR_LABEL in labels:
                continue
            reused = self._ok("reused", issue_key, creates=0)
            reused["epic_key"] = self._find_epic()
            return reused
        epic_key = self._find_epic()
        needed = 1 if epic_key else 2
        if creates_used + needed > self.create_limit:
            return self._rate_limited(self.create_limit, scope="session")
        today = self._created_today()
        if today + needed > self.daily_limit:
            return self._rate_limited(self.daily_limit, scope="daily")
        creates = 0
        if not epic_key:
            epic_key = self._create_epic()
            if not epic_key:
                return self._failure(RuntimeError("Jira returned no issue key"))
            creates += 1
            if not self.visitor:
                _EPICS[self._cache_key()] = epic_key
        labels = [COMPLAINT_LABEL, label, *extra_labels]
        if self.visitor:
            labels.extend([VISITOR_LABEL, session_label(self.session_id)])
        fields: dict[str, Any] = {
            "project": {"key": self.project},
            "summary": summary[:255],
            "issuetype": {"name": "Task"},
            "labels": labels,
            "description": _adf_lines(description),
        }
        fields.update(self._epic_link(epic_key))
        created = self.create(fields)
        creates += 1
        created_key = str(created.get("key") or "")
        self._remember_issue(created_key, labels=labels, issue_type="Task", status="To Do")
        filed = self._ok("created", created_key, creates=creates)
        filed["epic_key"] = epic_key
        return filed

    def _sync_step(
        self,
        *,
        ticket_id: str,
        key: str,
        step: str,
        body: str,
        status: str,
        labels: list[str],
    ) -> dict[str, Any]:
        if not self._visitor_may_write(key):
            return self._visitor_refused(key)
        marker = review_marker(ticket_id, step)
        if any(marker in text for text in self._comment_texts(key)):
            return self._ok("skipped", key, creates=0)
        moved = ""
        if status:
            result = self.transition(key, status)
            if not result.get("ok"):
                result["creates"] = 0
                result["url"] = self.browse(key)
                return result
            if result.get("action") == "transitioned":
                moved = status
        if labels:
            self.add_labels(key, labels)
        text = body.strip()
        if self.visitor:
            stamp = visitor_comment_marker(self.session_id)
            text = f"{text}\n{stamp}" if text else stamp
        self.comment(key, f"{text}\n{marker}" if text else marker)
        action = "commented" if not moved else f"commented and moved to {moved}"
        return self._ok(action, key, creates=0)

    def _cache_key(self) -> str:
        key = f"{self.site}|{self.project}"
        if self.visitor:
            return f"{key}|{session_label(self.session_id)}"
        return key

    def _remember_issue(
        self,
        key: str,
        *,
        labels: list[str] | None = None,
        issue_type: str = "",
        status: str = "",
    ) -> None:
        if not key:
            return
        current = dict(self._issue_cache.get(key) or {})
        if labels is not None:
            current["labels"] = [str(item) for item in labels]
        if issue_type:
            current["type"] = issue_type
        if status:
            current["status"] = status
        self._issue_cache[key] = current

    def _load_issue(self, key: str) -> dict[str, Any] | None:
        if not key:
            return None
        cached = self._issue_cache.get(key)
        if cached and "labels" in cached and cached.get("type"):
            return cached
        try:
            payload = self._transport.request(
                "GET",
                f"/rest/api/3/issue/{key}?fields=labels,issuetype,status",
                None,
            )
        except Exception:
            return cached
        if not isinstance(payload, dict):
            return cached
        fields = payload.get("fields") or {}
        labels = fields.get("labels") or []
        issue_type = str((fields.get("issuetype") or {}).get("name") or (cached or {}).get("type") or "")
        status = str((fields.get("status") or {}).get("name") or (cached or {}).get("status") or "")
        view = {
            "labels": [str(item) for item in labels],
            "type": issue_type,
            "status": status,
        }
        self._issue_cache[key] = view
        return view

    def _issue_type(self, key: str) -> str:
        view = self._load_issue(key) or {}
        return str(view.get("type") or "")

    def _issue_labels(self, key: str) -> list[str] | None:
        """Labels on the issue, or None when the issue cannot be read."""
        view = self._load_issue(key)
        if not view or "labels" not in view:
            return None
        return list(view.get("labels") or [])

    def _visitor_may_write(self, key: str) -> bool:
        """Visitors may only change issues that carry inv-visitor and their session label."""
        if not self.visitor:
            return True
        if not session_label(self.session_id):
            return False
        labels = self._issue_labels(key)
        if not labels:
            return False
        return VISITOR_LABEL in labels and session_label(self.session_id) in labels

    def _visitor_refused(self, key: str) -> dict[str, Any]:
        return {
            "ok": False,
            "action": "skipped",
            "key": key,
            "creates": 0,
            "error": "visitor-scope",
            "url": self.browse(key),
        }

    def close_session_issues(
        self,
        *,
        skip_keys: set[str] | None = None,
        also_keys: list[str] | None = None,
        on_progress: Any | None = None,
    ) -> list[dict[str, Any]]:
        """Move every issue this visitor session created to Done.

        ``also_keys`` are keys this session recorded when it created them.
        The session-label search is the fallback. A key is closed only after
        a fresh read shows this session's label. A search row that omits
        labels is not trusted. A key that is ours and does not reach Done is
        returned as ``still-open``.
        """
        label = session_label(self.session_id)
        if not self.visitor or not label:
            return []
        skip = {str(key) for key in (skip_keys or set()) if key}
        pending: list[str] = []
        seen: set[str] = set()

        def consider(key: str) -> None:
            if not key or key in skip or key in seen:
                return
            seen.add(key)
            if not self._visitor_may_write(key):
                return
            # The epic is created beside the first ticket and later only
            # commented on. The session's epic is a container, not a work
            # ticket, so Resolve leaves it open even though it carries this
            # session's labels.
            if self._issue_type(key).casefold() == "epic":
                return
            pending.append(key)

        for key in also_keys or []:
            consider(str(key))
        jql = f'project = {jql_project(self.project)} AND labels = "{label}"'
        for issue in self.search(jql):
            key = str(issue.get("key") or "")
            labels = (issue.get("fields") or {}).get("labels")
            owned = isinstance(labels, list) and label in [str(item) for item in labels]
            if not owned or VISITOR_LABEL not in [str(item) for item in labels or []]:
                continue
            consider(key)
        results: list[dict[str, Any]] = []
        total = len(pending)
        for index, key in enumerate(pending, start=1):
            if on_progress:
                on_progress(index, total)
            moved = self.transition(key, "Done")
            action = str(moved.get("action") or "")
            reached = action in {"already", "transitioned"} or moved.get("to") == "Done" or "moved to Done" in action
            if action == "already":
                continue
            if reached and moved.get("ok"):
                moved.setdefault("url", self.browse(key))
                results.append(moved)
                continue
            held = {
                "ok": False,
                "action": "still-open",
                "key": key,
                "creates": 0,
                "error": moved.get("error") or "open",
                "url": self.browse(key),
            }
            if moved.get("scope"):
                held["scope"] = moved.get("scope")
            if moved.get("limit"):
                held["limit"] = moved.get("limit")
            results.append(held)
        return results

    def _rate_limited(self, limit: int, *, scope: str) -> dict[str, Any]:
        return {
            "ok": False,
            "action": "rate-limited",
            "key": "",
            "creates": 0,
            "error": "RateLimit",
            "limit": limit,
            "scope": scope,
            "url": "",
        }

    def _created_today(self) -> int:
        jql = (
            f'project = {jql_project(self.project)} AND labels = "{COMPLAINT_LABEL}" '
            f"AND created >= -1d"
        )
        return len(self.search(jql))

    def _find_epic(self) -> str:
        if not self.visitor:
            cached = _EPICS.get(self._cache_key()) or ""
            if cached:
                return cached
        if self.visitor:
            jql = (
                f'project = {jql_project(self.project)} AND issuetype = Epic '
                f'AND labels = "{VISITOR_LABEL}" AND labels = "{session_label(self.session_id)}"'
            )
        else:
            jql = (
                f'project = {jql_project(self.project)} AND issuetype = Epic '
                f'AND summary ~ "Manufacturer complaint tickets"'
            )
        for issue in self.search(jql):
            fields = issue.get("fields") or {}
            summary = str(fields.get("summary") or "")
            labels = fields.get("labels") or []
            key = str(issue.get("key") or "")
            if not key:
                continue
            if self.visitor:
                if VISITOR_LABEL in labels and session_label(self.session_id) in labels:
                    return key
            elif summary == EPIC_SUMMARY and VISITOR_LABEL not in labels:
                _EPICS[self._cache_key()] = key
                return key
        return ""

    def _create_epic(self) -> str:
        labels = [COMPLAINT_LABEL]
        if self.visitor:
            labels.extend([VISITOR_LABEL, session_label(self.session_id)])
        fields: dict[str, Any] = {
            "project": {"key": self.project},
            "summary": EPIC_SUMMARY,
            "issuetype": {"name": "Epic"},
            "labels": labels,
            "description": _adf_lines("Independent review tickets for manufacturer complaint data."),
        }
        epic_name = self._field_map().get("Epic Name")
        if epic_name:
            fields[epic_name] = EPIC_SUMMARY
        created = self.create(fields)
        key = str(created.get("key") or "")
        self._remember_issue(key, labels=labels, issue_type="Epic", status="To Do")
        return key

    def _epic_link(self, epic_key: str) -> dict[str, Any]:
        if not epic_key:
            return {}
        epic_link = self._field_map().get("Epic Link")
        if epic_link:
            return {epic_link: epic_key}
        return {"parent": {"key": epic_key}}

    def _field_map(self) -> dict[str, str]:
        if self._fields is not None:
            return self._fields
        cached = _FIELD_MAPS.get(self._cache_key())
        if cached is not None:
            self._fields = cached
            return self._fields
        try:
            payload = self._transport.request("GET", "/rest/api/3/field", None)
        except Exception:
            self._fields = {}
            _FIELD_MAPS[self._cache_key()] = self._fields
            return self._fields
        found: dict[str, str] = {}
        if isinstance(payload, list):
            for item in payload:
                if isinstance(item, dict) and item.get("name") and item.get("id"):
                    found[str(item["name"])] = str(item["id"])
        self._fields = found
        _FIELD_MAPS[self._cache_key()] = found
        return found

    def _relates_name(self) -> str:
        if self._relates:
            return self._relates
        cached = _RELATES.get(self._cache_key())
        if cached:
            self._relates = cached
            return self._relates
        try:
            payload = self._transport.request("GET", "/rest/api/3/issueLinkType", None)
        except Exception:
            self._relates = "Relates"
            _RELATES[self._cache_key()] = self._relates
            return self._relates
        types = payload.get("issueLinkTypes") if isinstance(payload, dict) else None
        for item in types or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "")
            if "relat" in name.casefold():
                self._relates = name
                _RELATES[self._cache_key()] = name
                return name
        self._relates = "Relates"
        _RELATES[self._cache_key()] = self._relates
        return self._relates

    def _comment_texts(self, key: str) -> list[str]:
        payload = self._transport.request("GET", f"/rest/api/3/issue/{key}/comment?maxResults=100", None)
        rows = payload.get("comments") if isinstance(payload, dict) else None
        texts = []
        for row in rows or []:
            if isinstance(row, dict):
                texts.append(_adf_text(row.get("body")))
        return texts

    def _ok(self, action: str, key: str, *, creates: int) -> dict[str, Any]:
        return {
            "ok": True,
            "action": action,
            "key": key,
            "creates": creates,
            "url": self.browse(key),
            "error": "",
        }

    def _failure(self, exc: Exception, key: str = "") -> dict[str, Any]:
        detail = f"{type(exc).__name__}: {exc}"
        for secret in (self._email, self._token):
            if secret:
                detail = detail.replace(str(secret), "***")
        return {
            "ok": False,
            "action": "error",
            "key": key,
            "creates": 0,
            "error": type(exc).__name__,
            "detail": detail[:300],
            "url": self.browse(key),
        }


def doctor(settings: Settings, transport: Transport | None = None) -> dict[str, Any]:
    """Check a Jira Cloud Free site. Does nothing when the three secrets are absent."""
    if not settings.jira_enabled:
        return {
            "ok": False,
            "reason": "Set JIRA_BASE_URL, JIRA_EMAIL, and JIRA_API_TOKEN. Two out of three stays a dry run.",
        }
    client = transport or HttpxTransport(settings.jira_base_url, settings.jira_email, settings.jira_api_token)
    myself = client.request("GET", "/rest/api/3/myself")
    project = client.request("GET", f"/rest/api/3/project/{settings.jira_project_key}")
    meta = client.request("GET", f"/rest/api/3/issue/createmeta/{settings.jira_project_key}/issuetypes")
    raw_types = meta.get("issueTypes") if isinstance(meta, dict) else meta
    if isinstance(meta, dict) and "values" in meta:
        raw_types = meta["values"]
    names = sorted({str(item.get("name", "")) for item in (raw_types or []) if isinstance(item, dict)})
    missing = [name for name in ("Epic", "Task") if name not in names]
    return {
        "ok": not missing,
        "account": str(myself.get("emailAddress") or myself.get("displayName") or ""),
        "project": str(project.get("key") or settings.jira_project_key),
        "issue_types": names,
        "missing_issue_types": missing,
        "hint": ""
        if not missing
        else "Create a team-managed Jira software project so Epic and Task exist by those names.",
    }


def make_client(settings: Settings, path: Path, transport: Transport | None = None):
    """The investigation loop never creates issues.

    With credentials this is a read of issues the owner already seeded.
    Without credentials it is the SIM-* dry run.
    """
    if settings.jira_enabled:
        return ReadOnlyJira(settings, path, transport=transport)
    return DryRunJira(path, project=settings.jira_project_key)


def seed_cases(settings: Settings, transport: Transport | None = None) -> list[dict[str, Any]]:
    """Create the public-case issues once. A second run finds them and does not post."""
    from invalid_agent.nodes.planner import build_plan
    from invalid_agent.sim.generate import load_scenario

    if not settings.jira_enabled:
        raise SystemExit(
            "Refusing to seed Jira. Set JIRA_BASE_URL, JIRA_EMAIL, and JIRA_API_TOKEN. "
            "The public page does not create issues."
        )
    results = []
    for name in ("openfda_ooi", "openfda_jje"):
        scenario = load_scenario(settings.repo_root / "cases" / f"{name}.yaml")
        plan = build_plan(scenario, {"cause": "no_single_cause", "level": "none"}, 0)
        client = LiveJira(settings, settings.out_dir / f"jira_seed_{name}.json", transport=transport)
        results.append({"scenario_id": name, "result": client.sync(plan)})
    return results


def cleanup_visitor_issues(
    board: TicketBoard,
    *,
    dry_run: bool = False,
    max_delete: int = CLEANUP_DELETE_LIMIT,
) -> dict[str, Any]:
    """Delete visitor issues older than 7 days. Issues without inv-visitor are skipped."""
    jql = visitor_cleanup_jql(board.project)
    found = board.search(jql)
    matched: list[str] = []
    deleted: list[str] = []
    closed: list[str] = []
    skipped: list[str] = []
    for issue in found:
        if not isinstance(issue, dict):
            continue
        labels = [str(item) for item in ((issue.get("fields") or {}).get("labels") or [])]
        key = str(issue.get("key") or "")
        if (
            not key
            or VISITOR_LABEL not in labels
            or CLEANED_LABEL in labels
            or protected_issue(key)
        ):
            if key:
                skipped.append(key)
            continue
        matched.append(key)
    if len(matched) > max_delete:
        return {
            "ok": False,
            "action": "aborted",
            "jql": jql,
            "matched": matched,
            "deleted": [],
            "closed": [],
            "skipped": skipped,
            "dry_run": dry_run,
            "error": "delete-bound",
        }
    if not dry_run:
        previous = getattr(board, "_meter_close", False)
        board._meter_close = True
        try:
            for key in matched:
                removed = board.delete_issue(key)
                if removed.get("ok"):
                    deleted.append(key)
                    continue
                board.transition(key, "Done")
                board.add_labels(key, [CLEANED_LABEL])
                closed.append(key)
        finally:
            board._meter_close = previous
    return {
        "ok": True,
        "jql": jql,
        "matched": matched,
        "deleted": deleted,
        "closed": closed,
        "skipped": skipped,
        "dry_run": dry_run,
    }


def main(argv: list[str] | None = None) -> None:
    import argparse
    import json

    from invalid_agent.config import load_dotenv, load_settings

    load_dotenv()
    parser = argparse.ArgumentParser(description="Check Jira, or seed the public cases once.")
    parser.add_argument("command", nargs="?", choices=["doctor", "seed", "cleanup"], default="doctor")
    args = parser.parse_args(argv)
    settings = load_settings()
    if args.command == "cleanup":
        if not settings.jira_enabled:
            print(json.dumps({"ok": True, "skipped": "jira secrets are not set"}))
            return
        report = cleanup_visitor_issues(TicketBoard(settings, owner=True))
        print(json.dumps(report, indent=2))
        if not report.get("ok"):
            raise SystemExit(1)
        return
    if args.command == "seed":
        seeded = seed_cases(settings)
        print(json.dumps({"ok": True, "cases": [row["scenario_id"] for row in seeded]}, indent=2))
        return
    report = doctor(settings)
    print(json.dumps(report, indent=2))
    if not report.get("ok"):
        raise SystemExit(1)


def _read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _local_creator(existing: dict[str, Any]):
    used = 0
    if existing.get("epic", {}).get("key", "").startswith("SIM-"):
        used = max(used, int(existing["epic"]["key"].split("-")[1]))
    for issue in existing.get("issues") or []:
        if str(issue.get("key", "")).startswith("SIM-"):
            used = max(used, int(issue["key"].split("-")[1]))
    counter = {"n": used}

    def creator(kind: str, summary: str, body: str, parent_key: str = "") -> dict[str, Any]:
        del kind, summary, body, parent_key
        counter["n"] += 1
        number = counter["n"]
        return {"id": str(number), "key": f"SIM-{number}"}

    return creator


def _upsert(
    existing: dict[str, Any],
    plan: dict[str, Any],
    project: str,
    mode: str,
    creator,
    path: Path,
) -> dict[str, Any]:
    epic = existing.get("epic")
    if not epic:
        minted = creator(
            "epic",
            f"Investigation {plan.get('scenario_id', '')}: {plan.get('top_cause', '')}".strip(),
            str(plan.get("disclaimer") or "Not for clinical use."),
        )
        epic = {
            "task_id": "EPIC",
            "key": minted.get("key", ""),
            "id": minted.get("id", ""),
            "summary": f"Investigation {plan.get('scenario_id', '')}",
        }
    by_task = {issue["task_id"]: issue for issue in existing.get("issues") or []}
    issues = list(existing.get("issues") or [])
    for task in plan["tasks"]:
        if task["id"] in by_task:
            by_task[task["id"]]["status"] = task["status"]
            by_task[task["id"]]["summary"] = task["name"]
            by_task[task["id"]]["owner"] = task["owner"]
            continue
        minted = creator(
            "task",
            task["name"],
            f"Owner: {task['owner']}. Depends on: {', '.join(task['depends_on']) or 'nothing'}.",
            parent_key=str(epic.get("key") or ""),
        )
        created = {
            "task_id": task["id"],
            "key": minted.get("key", ""),
            "id": minted.get("id", ""),
            "summary": task["name"],
            "status": task["status"],
            "owner": task["owner"],
            "sprint": "Investigation",
            "sim_week": task["sim_week"],
        }
        issues.append(created)
        by_task[task["id"]] = created
    payload = {
        "mode": mode,
        "project": project,
        "source": source_label(plan),
        "labels": ["invalid-bot", source_label(plan), case_label(plan)],
        "epic": epic,
        "issues": issues,
        "disclaimer": str(plan.get("disclaimer") or "Simulation. Not a live customer escalation."),
    }
    _write(path, payload)
    return payload


def _from_remote(
    found: list[dict[str, Any]],
    plan: dict[str, Any],
    project: str,
    mode: str,
    source: str,
    label: str,
) -> dict[str, Any]:
    epic = None
    issues: list[dict[str, Any]] = []
    for item in found:
        fields = item.get("fields") or {}
        summary = str(fields.get("summary") or "")
        row = {
            "key": str(item.get("key") or ""),
            "id": str(item.get("id") or ""),
            "summary": summary,
            "task_id": str(item.get("key") or ""),
        }
        if epic is None and summary.startswith("Investigation "):
            epic = {"task_id": "EPIC", "key": row["key"], "id": row["id"], "summary": summary}
        else:
            issues.append(row)
    return {
        "mode": mode,
        "project": project,
        "source": source,
        "labels": ["invalid-bot", source, label],
        "epic": epic or {},
        "issues": issues,
        "disclaimer": str(plan.get("disclaimer") or "Not for clinical use."),
    }


def _record_failure(existing: dict[str, Any], path: Path, project: str, mode: str, exc: Exception, email: str) -> dict[str, Any]:
    detail = str(exc)
    if email:
        detail = detail.replace(email, "***")
    existing["mode"] = mode
    existing["error"] = type(exc).__name__
    existing["error_detail"] = detail[:300]
    existing.setdefault("issues", [])
    existing.setdefault("project", project)
    _write(path, existing)
    return existing


if __name__ == "__main__":
    main()
