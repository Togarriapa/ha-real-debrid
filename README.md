# Real-Debrid for Home Assistant

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Togarriapa/ha-real-debrid/main/custom_components/real_debrid/brand/dark_logo.png">
  <img src="https://raw.githubusercontent.com/Togarriapa/ha-real-debrid/main/custom_components/real_debrid/brand/logo.png" alt="Real-Debrid logo" height="96">
</picture>

[![Add to my Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Togarriapa&repository=ha-real-debrid&category=integration)

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-togarriapa-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/togarriapa)

Unofficial custom integration that shows your [Real-Debrid](https://real-debrid.com) account in Home Assistant. One device, `Real-Debrid <username>`, with:

| Entity | What it shows |
|---|---|
| Premium | On while the account is premium |
| Premium expiration | When premium ends (empty when not premium) |
| Premium days left | Days of premium left, one decimal |
| Fidelity points | Your points |
| Premium expiring soon | On while premium has less than 7 days left. A Repairs issue (warning) is also raised and clears when you renew |
| Active torrents | Torrents running now; the plan's limit is the `limit` attribute, `torrents` lists up to 10 running ones and `recent` the 10 newest, as `{id, filename, progress, status, speed}` |
| Traffic used today | Bytes downloaded today (data size sensor) |
| Traffic left `<hoster>` | One sensor per hoster with a traffic limit, only if Real-Debrid reports any. State is the amount left; `limit`, `type` (links, gigabytes or bytes), `reset` and `extra` are attributes |
| Hosters down | Number of hosters whose status is not up; the `hosts` attribute lists them |
| Downloads today | Links generated today, counted within your 50 newest downloads |
| Torrent | Event entity: `finished` or `failed` (error, magnet_error, virus, dead), with `id`, `filename`, `bytes`. Nothing fires on the first check after a restart |
| Convert points | Button: turns fidelity points into premium days. Available from 1000 points (1000 points = 30 days) |

Torrents are checked every 15 minutes, or every minute while one is active. Traffic, hoster status and download counts refresh at most once an hour. The integration also offers diagnostics (token and account details removed), a re-authenticate prompt, and a reconfigure option to swap the token.

## Services

Every service takes an optional `config_entry_id`, needed only if you set up more than one account. Real-Debrid's error message is shown when it refuses a request.

- `real_debrid.add_magnet` (`magnet`, `select_all` default true): adds the magnet and, with `select_all`, selects all files so it starts. Returns `{id, uri}`. If the magnet was added but selecting files failed, the error names the torrent id so you can use `select_files` or `delete_torrent`.
- `real_debrid.unrestrict_link` (`link`): returns `{download, filename, filesize}`.
- `real_debrid.check_link` (`link`): returns Real-Debrid's check of a hoster link.
- `real_debrid.unrestrict_folder` (`link`): returns `{links: [...]}`.
- `real_debrid.select_files` (`torrent_id`, `file_ids`: `all` or a list of ids).
- `real_debrid.delete_torrent` (`torrent_id`) and `real_debrid.delete_download` (`download_id`): permanent, only run when you call them.

```yaml
action: real_debrid.add_magnet
data:
  magnet: "magnet:?xt=urn:btih:..."
response_variable: added
---
action: real_debrid.select_files
data:
  torrent_id: "ABCDEFGHIJKLM"
  file_ids: [1, 3]
---
action: real_debrid.unrestrict_folder
data:
  link: "https://example.com/folder/abc"
response_variable: folder   # folder.links
---
action: real_debrid.delete_torrent
data:
  torrent_id: "ABCDEFGHIJKLM"
```

(The `---` lines only separate the examples.)

## Install

**HACS:** click **Add to my Home Assistant** above (or add `https://github.com/Togarriapa/ha-real-debrid` as a custom repository, type *Integration*), install **Real-Debrid**, restart Home Assistant.

**By hand:** copy `custom_components/real_debrid` into your Home Assistant `config/custom_components/` folder and restart.

Then: *Settings → Devices & services → Add integration → Real-Debrid*. It asks for your private API token: sign in and copy it from https://real-debrid.com/apitoken.

## How it works and its limits

- Uses the official REST API (`/user`, `/torrents`, `/torrents/activeCount`, `/torrents/info`, `/traffic`, `/traffic/details`, `/hosts/status`, `/downloads`, `/settings/convertPoints`, and the ones behind the services) with your token as a Bearer header. The token is stored in Home Assistant's config entry like any integration login and is never logged; anyone with it can use your account, so treat it like a password.
- Premium expiry is worked out from the seconds of premium left, because the API's `expiration` text is off by an hour.
- If Real-Debrid answers 429 (rate limited), the check is skipped and retried at the next interval.
- If Real-Debrid stops accepting the token (you reset it), Home Assistant shows a re-authenticate prompt.
- The API allows 250 requests per minute; a check uses four requests (plus one per torrent that just left the active list), and the hourly refresh four more. Free accounts skip torrents; any other request Real-Debrid refuses leaves its sensors unknown.
- Torrent finished/failed events work from the active list plus the newest 10; a torrent that disappears from the active list is looked up by id.
- Converting points cannot be undone. When Real-Debrid refuses (for example too few points), Home Assistant shows its message.

## Test

```
python -m pytest -q tests
```

Checks the client offline against a tiny fake server (needs `aiohttp` and `pytest`).

## Support

If this integration saves you time, you can [buy me a coffee](https://buymeacoffee.com/togarriapa). Thank you!

## License

MIT, see [LICENSE](LICENSE).
