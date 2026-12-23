"""Small async client for the Real-Debrid REST API (api.real-debrid.com/rest/1.0).

No Home Assistant imports, so it can be tested on its own. Fields checked against the
docs 2026-12. Never logs or puts the token in an error message.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import aiohttp

API = "https://api.real-debrid.com/rest/1.0"
TIMEOUT = aiohttp.ClientTimeout(total=30)


class ApiError(Exception):
    """Real-Debrid could not be read, or refused a request."""


class AuthError(ApiError):
    """The API token is bad or expired (HTTP 401)."""


ACTIVE = {"magnet_conversion", "queued", "downloading", "compressing", "uploading"}
FAILED = {"error", "magnet_error", "virus", "dead"}
MAX_LISTED = 10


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


def torrent_summary(t: dict) -> dict:
    return {k: t.get(k) for k in ("id", "filename", "progress", "status", "speed")}


class RealDebridClient:
    def __init__(self, session: aiohttp.ClientSession, token: str, base: str = API) -> None:
        self._session = session
        self._token = token.strip()
        self._base = base

    async def _request(self, method: str, path: str, data: dict | None = None) -> dict | list | None:
        try:
            async with self._session.request(
                method,
                self._base + path,
                headers={"Authorization": f"Bearer {self._token}"},
                data=data,
                timeout=TIMEOUT,
            ) as resp:
                if resp.status == 204:
                    return None
                try:
                    body = await resp.json(content_type=None)
                except ValueError:
                    body = None
                if resp.status == 401:
                    raise AuthError("Real-Debrid did not accept the API token")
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
        """User and active-torrent count in one dict."""
        user = await self.fetch_user()
        torrents: dict = {}
        listing = None
        if user["premium"]:  # torrents need premium; a free account has nothing to count
            try:
                torrents = await self._request("GET", "/torrents/activeCount") or {}
                # Not filter=active: a finished torrent leaves that list, so we'd never see it as `downloaded`.
                listing = await self._request("GET", "/torrents?limit=50")
            except AuthError:
                raise
            except ApiError:
                pass  # keep the account sensors working; the count shows as unknown
        return {
            **user,
            "torrents": torrents.get("nb"),
            "torrents_limit": torrents.get("limit"),
            "all_torrents": listing if isinstance(listing, list) else None,
        }

    async def add_magnet(self, magnet: str, select_all: bool = True) -> dict:
        """Add a magnet link; returns {id, uri}. Optionally selects all files so it starts."""
        added = await self._request("POST", "/torrents/addMagnet", {"magnet": magnet})
        try:
            result = {"id": added["id"], "uri": added.get("uri")}
        except (KeyError, TypeError, AttributeError) as err:
            raise ApiError("Unexpected addMagnet answer") from err
        if select_all:
            await self._request("POST", f"/torrents/selectFiles/{result['id']}", {"files": "all"})
        return result

    async def unrestrict_link(self, link: str) -> dict:
        body = await self._request("POST", "/unrestrict/link", {"link": link})
        try:
            return {"download": body["download"], "filename": body.get("filename"), "filesize": body.get("filesize")}
        except (KeyError, TypeError, AttributeError) as err:
            raise ApiError("Unexpected unrestrict answer") from err

    async def convert_points(self) -> None:
        """Turn fidelity points into premium days; raises ApiError with the API's message."""
        await self._request("POST", "/settings/convertPoints")
