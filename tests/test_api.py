"""Offline checks against a tiny fake Real-Debrid server. Run: python -m pytest -q tests (needs aiohttp)."""

import asyncio
from datetime import date, datetime, timezone
from pathlib import Path
import sys

from aiohttp import ClientSession, web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "real_debrid"))
from api import (  # noqa: E402
    ApiError, AuthError, RealDebridClient, expiring_soon, format_files, merge_torrents, missing_active,
    parse_downloads_today, parse_hosts_down, parse_traffic, parse_traffic_today, parse_user, torrent_events,
)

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
    calls.append(("list", dict(request.query)))
    if request.query.get("filter") == "active":
        return web.json_response([t for t in TORRENTS if t["status"] == "downloading"])
    return web.json_response(TORRENTS)


async def torrent_info(request: web.Request) -> web.Response:
    t = next((t for t in TORRENTS if t["id"] == request.match_info["id"]), None)
    return web.json_response(t) if t else web.json_response({"error": "unknown_ressource"}, status=404)


async def ok_empty(request: web.Request) -> web.Response:
    calls.append((request.method, request.path))
    return web.Response(status=204)


async def traffic(request: web.Request) -> web.Response:
    return web.json_response({"1fichier.com": {"left": 5, "bytes": 1, "links": 2, "limit": 100,
                                               "type": "gigabytes", "extra": 0, "reset": "daily"}})


async def traffic_details(request: web.Request) -> web.Response:
    calls.append(("details", dict(request.query)))
    return web.json_response({"2026-12-23": {"host": {"a.com": 40}, "bytes": 123}})


async def hosts(request: web.Request) -> web.Response:
    return web.json_response({"a.com": {"status": "up", "supported": 1}, "b.com": {"status": "down", "supported": 1}, "c.com": {"status": "down", "supported": 0}})


async def downloads(request: web.Request) -> web.Response:
    calls.append(("downloads", dict(request.query)))
    return web.json_response([{"id": "1", "generated": "2026-12-23T01:00:00.000Z"}, {"id": "2", "generated": "2026-12-22T23:00:00.000Z"}])


async def check(request: web.Request) -> web.Response:
    if (await request.post()).get("link") == "dead":
        return web.json_response({"error": "file_unavailable"}, status=503)
    return web.json_response({"host": "a.com", "supported": 1})


async def folder(request: web.Request) -> web.Response:
    return web.json_response(["https://h/1", "https://h/2"])


async def select_fails(request: web.Request) -> web.Response:
    return web.json_response({"error": "permission_denied"}, status=403)


async def add_for_fail(request: web.Request) -> web.Response:
    return web.json_response({"id": "HALF", "uri": "u"}, status=201)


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
    app.router.add_get("/rest/torrents/info/{id}", torrent_info)
    app.router.add_delete("/rest/torrents/delete/{id}", ok_empty)
    app.router.add_delete("/rest/downloads/delete/{id}", ok_empty)
    app.router.add_get("/rest/traffic", traffic)
    app.router.add_get("/rest/traffic/details", traffic_details)
    app.router.add_get("/rest/hosts/status", hosts)
    app.router.add_get("/rest/downloads", downloads)
    app.router.add_post("/rest/unrestrict/check", check)
    app.router.add_post("/rest/unrestrict/folder", folder)
    app.router.add_post("/half/torrents/addMagnet", add_for_fail)
    app.router.add_post("/half/torrents/selectFiles/{id}", select_fails)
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
            "torrents": 3, "torrents_limit": 100, "active_listing": TORRENTS[:1], "recent_listing": TORRENTS,
        }, data
        # Active set uses filter=active with a big page; the recent page is small and unfiltered
        assert ("list", {"filter": "active", "limit": "100"}) in calls and ("list", {"limit": "10"}) in calls, calls
        calls.clear()
        assert data["expiration"].second == 0  # derived from seconds left, floored to the minute

        assert await client.add_magnet("magnet:?xt=urn:btih:x") == {"id": "NEW", "uri": "https://x/torrents/NEW"}
        assert calls == [("add", {"magnet": "magnet:?xt=urn:btih:x"}), ("select", "NEW", {"files": "all"})], calls
        calls.clear()
        await client.add_magnet("magnet:?xt=urn:btih:y", select_all=False)
        assert [c[0] for c in calls] == ["add"], calls
        assert (await client.unrestrict_link("https://h/f")) == {"download": "https://d/x", "filename": "x", "filesize": 7}

        # New endpoints
        assert (await client.fetch_torrent("A"))["id"] == "A"
        assert await client.fetch_torrent("GONE") is None  # 404
        await client.select_files("A", [1, 3])
        await client.delete_torrent("A")
        await client.delete_download("D1")
        assert ("select", "A", {"files": "1,3"}) in calls and ("DELETE", "/rest/downloads/delete/D1") in calls, calls
        assert await client.check_link("ok") == {"host": "a.com", "supported": 1}
        try:
            await client.check_link("dead")
            raise AssertionError("expected ApiError")
        except ApiError as err:
            assert str(err) == "file_unavailable", err
        assert await client.unrestrict_folder("f") == ["https://h/1", "https://h/2"]
        calls.clear()
        slow = await client.fetch_slow(date(2026, 12, 23))
        assert slow == {
            "traffic": {"1fichier.com": {"left": 5, "limit": 100, "type": "gigabytes", "reset": "daily", "extra": 0}},
            "traffic_today": 123, "hosts_down": ["b.com"], "downloads_today": 1,
        }, slow
        assert ("details", {"start": "2026-12-23", "end": "2026-12-23"}) in calls
        assert ("downloads", {"limit": "50"}) in calls

        # selectFiles failing after addMagnet: the error names the torrent id
        try:
            await RealDebridClient(session, GOOD, base + "/half").add_magnet("magnet:?xt=urn:btih:z")
            raise AssertionError("expected ApiError")
        except ApiError as err:
            assert "HALF" in str(err) and "permission_denied" in str(err), err
        # a failing slow endpoint gives None for that value only, not an exception
        broken_slow = await RealDebridClient(session, GOOD, base + "/bad").fetch_slow(date(2026, 12, 23))
        assert broken_slow == {"traffic": None, "traffic_today": None, "hosts_down": None, "downloads_today": None}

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


def test_client() -> None:
    asyncio.run(main())


def test_parsers() -> None:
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

    # Merge, missing and expiry helpers
    act = [{"id": "A", "status": "downloading"}]
    assert merge_torrents(act, [{"id": "A", "status": "x"}, {"id": "B", "status": "downloaded"}]) == [act[0], {"id": "B", "status": "downloaded"}]
    assert missing_active(None, act) == [] and missing_active({"A": "downloading", "C": "downloading", "D": "downloaded"}, act) == ["C"]
    assert expiring_soon({"premium": True, "premium_seconds": 6.9 * 86400}) and not expiring_soon({"premium": True, "premium_seconds": 7 * 86400})
    assert not expiring_soon({"premium": False, "premium_seconds": 0})
    # finished torrent that left the active list is announced once (status from the info lookup), then forgotten
    seen = {"A": "downloading"}
    assert torrent_events(seen, [{"id": "A", "filename": "a", "bytes": 1, "status": "downloaded"}])[0][0] == "finished"
    # select_files formatting
    assert format_files("all") == "all" and format_files([2, 5]) == "2,5"
    for bad in ([], [0], ["1"], "1,2", None):
        try:
            format_files(bad)
            raise AssertionError(bad)
        except ApiError:
            pass
    # Parsers
    day = date(2026, 12, 23)
    assert parse_traffic({}) == {} and parse_traffic_today({}, day) == 0 and parse_traffic_today({"2026-12-23": {"bytes": None}}, day) == 0
    assert parse_hosts_down({
        "a": {"status": "up", "supported": 1}, "b": {"status": "down", "supported": 1},
        "c": {"status": "unsupported", "supported": 0}, "d": {"status": "down", "supported": 0}, "e": {},
    }) == ["b"]
    assert parse_downloads_today([{"generated": "2026-12-23T00:00:00.000Z"}, {}, "x"], day) == 1
    for fn, arg in ((parse_traffic, []), (parse_hosts_down, []), (parse_downloads_today, {})):
        try:
            fn(arg, day) if fn is parse_downloads_today else fn(arg)
            raise AssertionError(fn)
        except TypeError:
            pass
