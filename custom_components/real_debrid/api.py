"""Small async client for the Real-Debrid REST API (api.real-debrid.com/rest/1.0).

No Home Assistant imports, so it can be tested on its own. Fields checked against the
docs 2026-12. Never logs or puts the token in an error message.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import aiohttp

API = "https://api.real-debrid.com/rest/1.0"
TIMEOUT = aiohttp.ClientTimeout(total=30)


class ApiError(Exception):
    """Real-Debrid could not be read, or refused a request."""


class AuthError(ApiError):
    """The API token is bad or expired (HTTP 401)."""


class NotFoundError(ApiError):
    """Unknown resource (HTTP 404)."""


ACTIVE = {"magnet_conversion", "queued", "downloading", "compressing", "uploading"}
FAILED = {"error", "magnet_error", "virus", "dead"}
MAX_LISTED = 10
MAX_ACTIVE = 100  # filter=active page size; the plan's active-torrent limit is at most this
RECENT_LIMIT = 10  # newest torrents, for the attribute list and for catching status changes
MAX_LOOKUPS = 10  # per poll: torrents that left the active list and need a /torrents/info lookup
DOWNLOADS_LIMIT = 50  # "downloads today" counts within the newest 50
EXPIRY_DAYS = 7


def parse_user(data: dict, now: datetime | None = None) -> dict:
    expiration = None
    if data.get("type") == "premium":
        if "premium" in data:
            # The API's `expiration` is CET labelled as Z (shows 1 h off), so count from seconds left.
            end = (now or datetime.now(timezone.utc)) + timedelta(seconds=data["premium"])
            expiration = end.replace(second=0, microsecond=0)
        elif data.get("expiration"):
            try:
                expiration = datetime.fromisoformat(data["expiration"].replace("Z", "+00:00"))
            except ValueError:
                pass
    return {
        "id": data["id"],
        "username": data["username"],
        "points": data.get("points", 0),
        "premium": data.get("type") == "premium",
        "premium_seconds": data.get("premium", 0),
        "expiration": expiration,
    }


def torrent_events(seen: dict[str, str] | None, torrents: list[dict]) -> list[tuple[str, dict]]:
    """(event_type, data) for torrents whose status changed to finished/failed since `seen`."""
    if seen is None:  # first poll after start: nothing to compare with
        return []
    events = []
    for t in torrents:
        old = seen.get(t["id"])
        if old is None or old == t["status"]:
            continue
        kind = "finished" if t["status"] == "downloaded" else "failed" if t["status"] in FAILED else None
        if kind:
            events.append((kind, {"id": t["id"], "filename": t.get("filename"), "bytes": t.get("bytes")}))
    return events


def expiring_soon(user: dict) -> bool:
    """Premium account with less than EXPIRY_DAYS left."""
    return bool(user["premium"]) and user["premium_seconds"] < EXPIRY_DAYS * 86400


def merge_torrents(active: list[dict], recent: list[dict]) -> list[dict]:
    """Active torrents plus the recent ones not already in it (by id); active entries win."""
    ids = {t["id"] for t in active}
    return [*active, *(t for t in recent if t["id"] not in ids)]


def missing_active(seen: dict[str, str] | None, current: list[dict]) -> list[str]:
    """Ids that were active at the last poll but are in neither list now (finished, failed or deleted)."""
    if not seen:
        return []
    ids = {t["id"] for t in current}
    return [i for i, status in seen.items() if status in ACTIVE and i not in ids]


def format_files(files: str | list[int]) -> str:
    """The `files` parameter of selectFiles: "all" or comma-separated ids."""
    if files == "all":
        return "all"
    if not isinstance(files, list) or not files or not all(isinstance(f, int) and f > 0 for f in files):
        raise ApiError('file_ids must be "all" or a list of positive file ids')
    return ",".join(str(f) for f in files)


def parse_traffic(data: dict) -> dict[str, dict]:
    """Limited hosters from GET /traffic: {host: {left, limit, type, reset, extra}}."""
    if not isinstance(data, dict):
        raise TypeError("traffic is not an object")
    keys = ("left", "limit", "type", "reset", "extra")
    return {host: {k: e.get(k) for k in keys} for host, e in data.items() if isinstance(e, dict)}


def parse_traffic_today(data: dict, day: date) -> int:
    """Bytes used on `day` from GET /traffic/details (keyed by YYYY-MM-DD); 0 when the day is absent."""
    if not isinstance(data, dict):
        raise TypeError("traffic details is not an object")
    entry = data.get(day.isoformat())
    return int(entry.get("bytes") or 0) if isinstance(entry, dict) else 0


def parse_hosts_down(data: dict) -> list[str]:
    """Hosts Real-Debrid supports (`supported` 1) whose status from GET /hosts/status is not "up".

    Unsupported hosts are left out: most are dead sites that stay "down" forever.
    """
    if not isinstance(data, dict):
        raise TypeError("hosts is not an object")
    return sorted(
        host for host, e in data.items()
        if isinstance(e, dict) and e.get("supported") == 1 and e.get("status") != "up"
    )


def parse_downloads_today(data: list, day: date) -> int:
    """Items from GET /downloads whose `generated` timestamp falls on `day` (date prefix, API's own clock)."""
    if not isinstance(data, list):
        raise TypeError("downloads is not a list")
    return sum(1 for d in data if isinstance(d, dict) and str(d.get("generated", ""))[:10] == day.isoformat())


def torrent_summary(t: dict) -> dict:
    return {k: t.get(k) for k in ("id", "filename", "progress", "status", "speed")}


class RealDebridClient:
    def __init__(self, session: aiohttp.ClientSession, token: str, base: str = API) -> None:
        self._session = session
        self._token = token.strip()
        self._base = base

    async def _request(
        self, method: str, path: str, data: dict | None = None, params: dict | None = None
    ) -> dict | list | None:
        try:
            async with self._session.request(
                method,
                self._base + path,
                headers={"Authorization": f"Bearer {self._token}"},
                data=data,
                params=params,
                timeout=TIMEOUT,
            ) as resp:
                if resp.status in (202, 204):  # 202 on selectFiles: "action already done"
                    return None
                try:
                    body = await resp.json(content_type=None)
                except ValueError:
                    body = None
                if resp.status == 401:
                    raise AuthError("Real-Debrid did not accept the API token")
                if resp.status == 404:
                    raise NotFoundError("Real-Debrid does not know that item")
                if resp.status == 429:
                    raise ApiError("Real-Debrid rate limited this request (HTTP 429)")
                if resp.status >= 300:
                    message = body.get("error") if isinstance(body, dict) else None
                    raise ApiError(message or f"Real-Debrid answered HTTP {resp.status} for {path}")
                if not isinstance(body, (dict, list)):
                    raise ApiError(f"Real-Debrid sent an unexpected answer for {path}")
                return body
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ApiError(f"Could not reach Real-Debrid: {err}") from err

    async def fetch_user(self) -> dict:
        try:
            return parse_user(await self._request("GET", "/user"))
        except (KeyError, TypeError, AttributeError) as err:
            raise ApiError(f"Unexpected /user answer: {err}") from err

    async def fetch_data(self) -> dict:
        """User, torrent counts, the active torrents and a small recent page, in one dict."""
        user = await self.fetch_user()
        counts: dict = {}
        active = recent = None
        if user["premium"]:  # torrents need premium; a free account has nothing to count
            try:
                counts = await self._request("GET", "/torrents/activeCount") or {}
                active = await self._request("GET", "/torrents", params={"filter": "active", "limit": MAX_ACTIVE})
                # A finished torrent leaves the active list; the recent page shows how it ended.
                recent = await self._request("GET", "/torrents", params={"limit": RECENT_LIMIT})
            except AuthError:
                raise
            except ApiError:
                pass  # keep the account sensors working; the count shows as unknown
        ok = isinstance(active, list) and isinstance(recent, list)
        return {
            **user,
            "torrents": counts.get("nb"),
            "torrents_limit": counts.get("limit"),
            "active_listing": active if ok else None,
            "recent_listing": recent if ok else None,
        }

    async def fetch_torrent(self, torrent_id: str) -> dict | None:
        """One torrent's info, or None when it no longer exists."""
        try:
            body = await self._request("GET", f"/torrents/info/{quote(torrent_id, safe='')}")
        except NotFoundError:
            return None
        if not isinstance(body, dict) or "id" not in body or "status" not in body:
            raise ApiError("Unexpected torrent info answer")
        return body

    async def _try(self, parse, path: str, params: dict | None = None):
        """parse(GET path), or None when this one request fails (only a bad token is raised)."""
        try:
            return parse(await self._request("GET", path, params=params))
        except AuthError:
            raise
        except (ApiError, KeyError, TypeError, AttributeError, ValueError):
            return None

    async def fetch_slow(self, today: date) -> dict:
        """Traffic, hoster status and today's downloads; a value is None when its request failed."""
        day = today.isoformat()
        return {
            "traffic": await self._try(parse_traffic, "/traffic"),
            "traffic_today": await self._try(
                lambda b: parse_traffic_today(b, today), "/traffic/details", {"start": day, "end": day}
            ),
            "hosts_down": await self._try(parse_hosts_down, "/hosts/status"),
            "downloads_today": await self._try(
                lambda b: parse_downloads_today(b, today), "/downloads", {"limit": DOWNLOADS_LIMIT}
            ),
        }

    async def add_magnet(self, magnet: str, select_all: bool = True) -> dict:
        """Add a magnet link; returns {id, uri}. Optionally selects all files so it starts."""
        added = await self._request("POST", "/torrents/addMagnet", {"magnet": magnet})
        try:
            result = {"id": added["id"], "uri": added.get("uri")}
        except (KeyError, TypeError, AttributeError) as err:
            raise ApiError("Unexpected addMagnet answer") from err
        if select_all:
            try:
                await self.select_files(result["id"], "all")
            except ApiError as err:
                raise ApiError(
                    f"Magnet added as torrent {result['id']}, but selecting its files failed ({err}). "
                    "Use select_files or delete_torrent with that id."
                ) from err
        return result

    async def select_files(self, torrent_id: str, files: str | list[int]) -> None:
        await self._request("POST", f"/torrents/selectFiles/{quote(torrent_id, safe='')}", {"files": format_files(files)})

    async def delete_torrent(self, torrent_id: str) -> None:
        await self._request("DELETE", f"/torrents/delete/{quote(torrent_id, safe='')}")

    async def delete_download(self, download_id: str) -> None:
        await self._request("DELETE", f"/downloads/delete/{quote(download_id, safe='')}")

    async def check_link(self, link: str) -> dict:
        body = await self._request("POST", "/unrestrict/check", {"link": link})
        if not isinstance(body, dict):
            raise ApiError("Unexpected check answer")
        return body

    async def unrestrict_folder(self, link: str) -> list[str]:
        body = await self._request("POST", "/unrestrict/folder", {"link": link})
        if not isinstance(body, list):
            raise ApiError("Unexpected folder answer")
        return [str(x) for x in body]

    async def unrestrict_link(self, link: str) -> dict:
        body = await self._request("POST", "/unrestrict/link", {"link": link})
        try:
            return {"download": body["download"], "filename": body.get("filename"), "filesize": body.get("filesize")}
        except (KeyError, TypeError, AttributeError) as err:
            raise ApiError("Unexpected unrestrict answer") from err

    async def convert_points(self) -> None:
        """Turn fidelity points into premium days; raises ApiError with the API's message."""
        await self._request("POST", "/settings/convertPoints")
