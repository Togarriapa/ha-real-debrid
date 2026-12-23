# Real-Debrid for Home Assistant

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-togarriapa-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/togarriapa)

Unofficial custom integration that shows your [Real-Debrid](https://real-debrid.com) account in Home Assistant. One device, `Real-Debrid <username>`, with:

| Entity | What it shows |
|---|---|
| Premium | On while the account is premium |
| Premium expiration | When premium ends (empty when not premium) |
| Premium days left | Days of premium left, one decimal |
| Fidelity points | Your points |
| Active torrents | Torrents running now; the plan's limit is the `limit` attribute, and `torrents` lists up to 10 as `{id, filename, progress, status, speed}` |
| Torrent | Event entity: `finished` or `failed` (error, magnet_error, virus, dead), with `id`, `filename`, `bytes`. Nothing fires on the first check after a restart |
| Convert points | Button: turns fidelity points into premium days. Available from 1000 points (1000 points = 30 days) |

It checks every 15 minutes, or every minute while a torrent is active.

## Services

- `real_debrid.add_magnet` (`magnet`, `select_all` default true): adds the magnet and, with `select_all`, selects all files so it starts. Returns `{id, uri}`.
- `real_debrid.unrestrict_link` (`link`): returns `{download, filename, filesize}`.

Both take an optional `config_entry_id`, needed only if you set up more than one account. Real-Debrid's error message is shown when it refuses a request.

## Install

**HACS:** add `https://github.com/Togarriapa/ha-real-debrid` as a custom repository (type *Integration*), install **Real-Debrid**, restart Home Assistant.

**By hand:** copy `custom_components/real_debrid` into your Home Assistant `config/custom_components/` folder and restart.

Then: *Settings → Devices & services → Add integration → Real-Debrid*. It asks for your private API token: sign in and copy it from https://real-debrid.com/apitoken.

## How it works and its limits

- Uses the official REST API (`/user`, `/torrents/activeCount`, `/torrents`, `/settings/convertPoints`) with your token as a Bearer header. The token is stored in Home Assistant's config entry like any integration login and is never logged; anyone with it can use your account, so treat it like a password.
- Premium expiry is worked out from the seconds of premium left, because the API's `expiration` text is off by an hour.
- If Real-Debrid answers 429 (rate limited), the check is skipped and retried at the next interval.
- If Real-Debrid stops accepting the token (you reset it), Home Assistant shows a re-authenticate prompt.
- The API allows 250 requests per minute; this uses three requests per check.
- Converting points cannot be undone. When Real-Debrid refuses (for example too few points), Home Assistant shows its message.

## Test

```
python tests/test_api.py
```

Checks the client offline against a tiny fake server (needs `aiohttp`).

## Support

If this integration saves you time, you can [buy me a coffee](https://buymeacoffee.com/togarriapa). Thank you!

## License

MIT, see [LICENSE](LICENSE).
