# Oushodh example: pharmacy POS backend

This example is the backend of a small pharmacy till. It keeps the shop's own items, prices, stock and sales in
SQLite, and joins each item to an Oushodh medicine by `uuid`. It searches Oushodh to find a medicine, reads the
live details of an item when a screen opens, and has a command that lists the items whose medicine has changed.

This is an example, not production software. It has no login and no payment code. The data describes
medicines. It is not medical advice.

## Rules it shows

- The key stays on the server. It is read from `OUSHODH_API_KEY`. A till screen talks to this server, never to the API.
- Store IDs, not answers. `items` holds SKU, own name, own price, stock and the medicine `uuid`. No generic, MRP,
  monograph or brand from the API is saved. Search results are answered and dropped.
  A sale line is the shop's own record, so it keeps the name and price as shown on the day.
- Read details live. `GET /items/:sku` calls Get a medicine each time.
- No bulk collection. Nothing pages through the medicine list. Only `check-changes` uses `updated_since`, and it
  keeps only the uuids that are in `items`.
- Errors. If the API fails or times out, `GET /items/:sku` and `GET /search` fall back to the shop's own records
  and log the error. `POST /sales` never calls the API, so a sale is never stopped. The SDK waits and retries
  on `429 rate_limited` by itself (`max_retries`, default 2). A used-up daily or monthly limit is not retried.

## Setup

You need [uv](https://docs.astral.sh/uv/) and Python 3.10 or newer. `uv run` installs the pinned packages the first time.

```sh
export OUSHODH_API_KEY=oush_...    # a free test key from https://app.oushodh.dev/sign-up
# optional: export OUSHODH_BASE_URL=http://localhost:8789
```

| Variable | Meaning |
|---|---|
| `OUSHODH_API_KEY` | Your key. Required. Keep it on the server. |
| `OUSHODH_BASE_URL` | Optional. Default `https://api.oushodh.dev`. |
| `POS_DB` | Optional. SQLite file. Default `pos.db`. |
| `PORT` | Optional. Default `8080`. |

`.env.example` lists them. The program does not read `.env` files: export the variables in your shell.
The database is created and seeded on first use: five items with their own names and prices. Four are joined
to a medicine uuid (taken from the migration example's result) and `1019 Shop bag` is not.

## Run

```sh
uv run pos serve
```

| Route | What it does |
|---|---|
| `GET /search?q=napa` | Oushodh search (limit 10, `q` at least 2 characters). Each row says whether you stock it and its `sku`. |
| `GET /items/1001` | Your record, plus live details from Oushodh. On an API error: your record only, `"live": false`. |
| `POST /sales` | Body `{"lines":[{"sku":"1001","qty":2}]}`. Writes the sale with the name and price of that day, and takes the stock. |

```sh
curl 'http://127.0.0.1:8080/items/1001'
curl -X POST http://127.0.0.1:8080/sales -d '{"lines":[{"sku":"1001","qty":2}]}'
```

### Change check

```sh
uv run pos check-changes
```

It calls `meta()` to test the key, then asks for medicines changed since the last check (`updated_since`). It
keeps only the uuids in `items` and prints the SKUs for a person to review. It then saves the check time. The
first run has no earlier time: it only saves one. Pass `--since 2026-11-01T00:00:00Z` to choose a start.
Run it from a daily job.

The API gives 10 medicines a page, and each page is one request. A free or test key can read 20 such pages a day after
the first. If more changed, the check stops with an error and does not save the time.

## Tests

```sh
uv run pytest
```

The tests use a fake client in place of the SDK. They need no network and no key.

## Links

- Integration guide: https://oushodh.dev/docs/integration
- Pharmacy POS: https://oushodh.dev/docs/integration/pharmacy
- Terms of use: https://oushodh.dev/terms-of-use
- The SDK: https://github.com/oushodh/oushodh-python

## Licence

MIT. See [LICENSE](LICENSE).
