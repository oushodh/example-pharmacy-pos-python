# Rules for AI tools

A Python starter pharmacy counter for the Oushodh medicine API: uv, no web framework. Read `README.md` first.

- Call the API with the official SDK, `oushodh` (https://oushodh.dev/docs/sdks), through `client.py`. No own HTTP client and no own retries.
- `OUSHODH_API_KEY` stays on the server. Never send it to the browser, never log it.
- The browser calls this server only.
- Save `oushodh_uuid` and our own data. Never store or cache anything else from an answer.
- If an answer has another `uuid` than the one asked for, save the returned one.
- Leave out a `None`. Never show it as 0 or "N/A".
- Never show, compute or suggest a dose.
- An API price is an "MRP", with its source beside it.
- The counter must sell when the API is down: a sale never calls it. Keep `timeout=8.0` and `max_retries=0` for the server. Only `check-changes` retries.
- Search: from 3 letters, 250 ms after the last one, 10 rows at most. Never page through the whole list: no `medicines()` or `manufacturers()`. `check-changes` always sends `updated_since`.
- The page writes values with `textContent`, never `innerHTML`.
- Write "manufacturer". Fields are listed at https://oushodh.dev/docs/get-a-medicine: do not invent one.

Commands: `uv run --env-file .env pos serve`, `uv run --env-file .env pos check-changes`, `uv run pytest` (no network), `uvx ruff@0.17.4 check`.
