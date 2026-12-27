# Oushodh starter: pharmacy counter (Python)

A small point of sale in plain Python, without a web framework: a counter page and JSON routes that keep your stock and
sales, and read the medicine details from the Oushodh API when an item is opened.

## Start in 3 steps

You need [uv](https://docs.astral.sh/uv/). It finds Python 3.10 or newer, or downloads it.

1. Get the code and make your `.env` file.

   ```sh
   git clone https://github.com/oushodh/example-pharmacy-pos-python.git
   cd example-pharmacy-pos-python
   cp .env.example .env
   ```

2. Get a free key at https://app.oushodh.dev/keys and put it in `.env`, after `OUSHODH_API_KEY=`.

3. Start the counter, then open http://127.0.0.1:8080. The first start also installs the packages.

   ```sh
   uv run --env-file .env pos serve
   ```

The first start adds four medicines and a shop bag. Without a key the counter still sells, and the page says what to do.

## What you get

| Route | What it does |
|---|---|
| `GET /` | The counter page: find a medicine, add it to a sale, finish the sale. |
| `GET /search?q=napa` | Search: 3 letters or more, 10 rows at most. Each row says if you stock it, with your SKU. |
| `GET /items` | Your stock, from your own table. |
| `GET /items/1001` | Your item, plus the medicine details, read again each time. `live: false` when they are missing. |
| `POST /items` | Adds an item: `{"sku":"2001","name":"Napa box","price":12,"stock":5,"oushodh_uuid":"..."}`. |
| `POST /sales` | Saves a sale and lowers the stock: `{"lines":[{"sku":"1001","qty":2}]}`. |

```sh
curl "http://127.0.0.1:8080/search?q=napa"
curl http://127.0.0.1:8080/items/1001
curl -X POST http://127.0.0.1:8080/sales -d '{"lines":[{"sku":"1001","qty":2}]}'
```

### The change check

```sh
uv run --env-file .env pos check-changes
```

It lists the SKUs whose medicine record changed since the last check, so a person can review them. The first run only
saves a starting time; `--since 2026-11-01T00:00:00Z` chooses one. It asks for the changed medicines only
(`updated_since`), 10 a page, and each page is one request. A free or test key can read 20 such pages a day after the
first. If more changed, the check stops with an error and does not save the time. Run it from a daily job.

## How it works

- **The SDK makes the calls.** The app uses `oushodh` (https://oushodh.dev/docs/sdks), with one client in `client.py`.
- **The key stays on the server**, in `OUSHODH_API_KEY`. The browser talks to this server only.
- **IDs are saved, answers are not.** The `items` table holds `oushodh_uuid` beside your own data. When two records were
  merged, the API answers with another `uuid`, and the app saves that one. A sale line is your own record, so it keeps
  your name and price of that day.
- **Details are read live.** A field that is `null` is left out. Each MRP has its source beside it.
- **Errors.** A sale never calls the API, so it is never stopped. When the API cannot answer, an opened item shows your
  own fields. The log has the status, the error code and the `X-Request-Id`.
- **The counter does not wait long.** By default the SDK tries again after a `5xx`, a network error or a
  `429 rate_limited`, and waits the whole `Retry-After`, which can be a minute. A person is waiting at the counter, so the
  server sets `timeout=8.0` and `max_retries=0`: one try, then your own fields. Nobody waits for `pos check-changes`, so
  it keeps the retries on. A used-up month or day is never tried again.
- **Nothing becomes HTML.** The page writes every value with `textContent`, and a request that another site sends is
  refused.

## Where to change things

The files are in `src/oushodh_pos/`.

| I want to… | File |
|---|---|
| Change the timeout, the retries or the log | `client.py` |
| Add a route, or change what one answers | `routes.py` |
| Add a column, or use another database | `db.py` |
| Change the check for changed medicines | `changes.py` |
| Change the counter page | `static/counter.html`, `static/counter.js` |
| Change the search box | `static/medicine-search.js` |
| Change the colours and the layout | `static/style.css` |

## Tests

```sh
uv run pytest                  # no network and no key: a fake stands in for the API
uvx ruff@0.17.4 check          # style, and common mistakes
```

## Put it online

Set these variables on the server:

| Variable | Meaning |
|---|---|
| `OUSHODH_API_KEY` | Required. Use the key of a production app for live traffic. |
| `POS_DB` | The SQLite file, on a disk that is kept when the app restarts. Default `pos.db` in this folder. |
| `PORT` | Optional. Default `8080`. |
| `HOST` | Optional. Default `127.0.0.1`, for a proxy on the same machine. Use `0.0.0.0` when the proxy is on another one. |
| `OUSHODH_BASE_URL` | Optional. Default `https://api.oushodh.dev`. |

Then run:

```sh
uv run --frozen --no-dev pos serve
```

Three things to do first:

- This starter has no sign-in. Put your own in front of the whole app, or anyone can add an item or a sale.
- `/search` spends your requests. Limit how often one visitor can call it.
- It uses Python's own `http.server`, which Python does not recommend for production. Keep it behind an HTTPS proxy that
  passes the `Host` header on (the check on `POST` compares it with `Origin`), or call `dispatch()` in `routes.py` from the
  web framework you use.

## Limits

- How many requests a plan has: https://oushodh.dev/docs/rate-limits
- What you may store: https://oushodh.dev/docs/what-you-may-store

## Links

- This example: https://oushodh.dev/docs/integration/pharmacy
- Integration guide: https://oushodh.dev/docs/integration
- The SDK: https://oushodh.dev/docs/sdks
- Error codes: https://oushodh.dev/docs/errors
- Terms of use: https://oushodh.dev/terms-of-use

Not medical advice: the data describes medicines.
