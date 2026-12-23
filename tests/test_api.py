"""Offline checks against a tiny fake Real-Debrid server. Run: python tests/test_api.py (needs aiohttp)."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sys

from aiohttp import ClientSession, web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "real_debrid"))
from api import ApiError, AuthError, RealDebridClient, parse_user, torrent_events  # noqa: E402

GOOD = "good-token"
USER = {
    "id": 42, "username": "tomas", "email": "t@example.com", "points": 1500, "locale": "en",
    "avatar": "https://x/a.png", "type": "premium", "premium": 864000,
    "expiration": "2032-06-06T04:42:42.000Z",
}
state = {"points": 1500}


def authed(request: web.Request) -> bool:
    return request.headers.get("Authorization") == f"Bearer {GOOD}"


async def user(request: web.Request) -> web.Response:
    if not authed(request):
        return web.json_response({"error": "bad_token", "error_code": 8}, status=401)
    return web.json_response({**USER, "points": state["points"]})


async def active(request: web.Request) -> web.Response:
    if not authed(request):
        return web.json_response({"error": "bad_token", "error_code": 8}, status=401)
    return web.json_response({"nb": 3, "limit": 100})


async def convert(request: web.Request) -> web.Response:
    if not authed(request):
        return web.json_response({"error": "bad_token", "error_code": 8}, status=401)
    if state["points"] < 1000:
        return web.json_response({"error": "not_enough_fidelity_points"}, status=503)
    state["points"] -= 1000
    return web.Response(status=204)


TORRENTS = [
    {"id": "A", "filename": "a.mkv", "bytes": 10, "progress": 50, "status": "downloading", "speed": 5},
    {"id": "B", "filename": "b.mkv", "bytes": 20, "progress": 100, "status": "downloaded"},
]
calls: list = []


async def torrents(request: web.Request) -> web.Response:
    return web.json_response(TORRENTS)


async def add_magnet(request: web.Request) -> web.Response:
    calls.append(("add", dict(await request.post())))
    return web.json_response({"id": "NEW", "uri": "https://x/torrents/NEW"}, status=201)


async def select_files(request: web.Request) -> web.Response:
    calls.append(("select", request.match_info["id"], dict(await request.post())))
    return web.Response(status=204)


async def unrestrict(request: web.Request) -> web.Response:
    return web.json_response({"download": "https://d/x", "filename": "x", "filesize": 7, "id": "Z"})


async def limited(request: web.Request) -> web.Response:
    return web.json_response({"error": "too_many_requests"}, status=429)


async def broken(request: web.Request) -> web.Response:
    return web.Response(status=500, text="oops")


async def main() -> None:
    app = web.Application()
    app.router.add_get("/rest/user", user)
    app.router.add_get("/rest/torrents/activeCount", active)
    app.router.add_post("/rest/settings/convertPoints", convert)
    app.router.add_get("/rest/torrents", torrents)
    app.router.add_post("/rest/torrents/addMagnet", add_magnet)
    app.router.add_post("/rest/torrents/selectFiles/{id}", select_files)
    app.router.add_post("/rest/unrestrict/link", unrestrict)
    app.router.add_get("/limited/user", limited)
    app.router.add_get("/bad/user", broken)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"

    async with ClientSession() as session:
        client = RealDebridClient(session, f" {GOOD} ", base + "/rest")  # token is stripped
        data = await client.fetch_data()
        assert data == {
            "id": 42, "username": "tomas", "points": 1500, "premium": True,
            "premium_seconds": 864000, "expiration": data["expiration"],
            "torrents": 3, "torrents_limit": 100, "all_torrents": TORRENTS,
        }, data
        assert data["expiration"].second == 0  # derived from seconds left, floored to the minute

        assert await client.add_magnet("magnet:?xt=urn:btih:x") == {"id": "NEW", "uri": "https://x/torrents/NEW"}
        assert calls == [("add", {"magnet": "magnet:?xt=urn:btih:x"}), ("select", "NEW", {"files": "all"})], calls
        calls.clear()
        await client.add_magnet("magnet:?xt=urn:btih:y", select_all=False)
        assert [c[0] for c in calls] == ["add"], calls
        assert (await client.unrestrict_link("https://h/f")) == {"download": "https://d/x", "filename": "x", "filesize": 7}

        await client.convert_points()  # 204, no body
        assert (await client.fetch_user())["points"] == 500
        try:
            await client.convert_points()
            raise AssertionError("expected ApiError")
        except AuthError:
            raise AssertionError("503 is not an auth error")
        except ApiError as err:
            assert str(err) == "not_enough_fidelity_points", err

        try:
            await RealDebridClient(session, "wrong", base + "/rest").fetch_data()
            raise AssertionError("expected AuthError")
        except AuthError:
            pass
        try:
            await RealDebridClient(session, GOOD, base + "/limited").fetch_user()
            raise AssertionError("expected ApiError")
        except AuthError:
            raise AssertionError("429 is not an auth error")
        except ApiError as err:
            assert "rate limited" in str(err), err
        try:
            await RealDebridClient(session, GOOD, base + "/bad").fetch_user()
            raise AssertionError("expected ApiError")
        except AuthError:
            raise AssertionError("500 is not an auth error")
        except ApiError:
            pass
        try:
            await RealDebridClient(session, GOOD, "http://127.0.0.1:1").fetch_user()
            raise AssertionError("expected ApiError")
        except ApiError:
            pass

    await runner.cleanup()


asyncio.run(main())

# Parsing: free account and an unparsable date give no expiration
assert parse_user({**USER, "type": "free", "premium": 0})["expiration"] is None
assert parse_user({**USER, "type": "free", "premium": 0})["expiration"] is None
# Expiry: now + seconds left, floored to the minute; the CET-as-Z `expiration` is only a fallback
NOW = datetime(2026, 12, 1, 10, 0, 45, tzinfo=timezone.utc)
assert parse_user({**USER, "premium": 3600 + 30}, NOW)["expiration"] == datetime(2026, 12, 1, 11, 1, tzinfo=timezone.utc)
no_secs = {k: v for k, v in USER.items() if k != "premium"}
assert parse_user(no_secs, NOW)["expiration"] == datetime(2032, 6, 6, 4, 42, 42, tzinfo=timezone.utc)
assert parse_user({**no_secs, "expiration": "garbage"}, NOW)["expiration"] is None

# Torrent events: nothing on the first poll, then finished/failed on a status change only
t = lambda i, st: {"id": i, "filename": i + ".mkv", "bytes": 1, "status": st}  # noqa: E731
assert torrent_events(None, [t("A", "downloaded")]) == []
seen = {"A": "downloading", "B": "downloading", "C": "downloading", "D": "downloaded", "E": "queued"}
got = torrent_events(seen, [t("A", "downloaded"), t("B", "dead"), t("C", "downloading"), t("D", "downloaded"),
                            t("E", "downloading"), t("F", "downloaded")])
assert got == [("finished", {"id": "A", "filename": "A.mkv", "bytes": 1}),
               ("failed", {"id": "B", "filename": "B.mkv", "bytes": 1})], got

print("ok")
