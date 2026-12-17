# Helious cookbook

**Seven things people build on Helious, as runnable scripts.** The seven are the recipes the API itself describes at `GET /v1/build-plan?goal=<slug>`; each script is a short, runnable cut of one recipe, not the whole of it. Copy the one closest to what you are building.

| # | Recipe | The question it answers | This script, credits a run | The full recipe, credits a pass | Pro boards the script touches |
|---|---|---|---|---|---|
| 01 | [Macro system](python/01_macro_system.py) | Which regime are growth, inflation, policy and the curve in right now? | 4 | 8 | the cross-asset context |
| 02 | [Trading algorithm](python/02_trading_algorithm.py) | What just printed, how big a surprise was it, and what is the market doing about it? | 3 | 6 | the cross-asset context (the live stream is the event-driven version of this) |
| 03 | [Macro forecast](python/03_macro_forecast.py) | What does the market already price, and where is my forecast different? | 5 | 8 | none |
| 04 | [Alert bot](python/04_alert_bot.py) | Which print or auction just landed, and is it big enough to tell someone? | 1 a weekday, plus 1 to 4 per release time and 1 to 3 per auction close it watches, plus 1 at start: about 60 to 160 a month with the defaults (see below) | 3 a pass; on the stream, about 92 a month | none (the live stream is the Pro version of this) |
| 05 | [Dashboard](python/05_dashboard.py) | Where do yields, the curve, the week's prints, the auctions and the regime stand, on one screen? | 5 | 7 | the cross-asset context, the rates board |
| 06 | [Research notebook](python/06_research_notebook.py) | What happened at past prints and auctions, and what did the market do after? | 3 (2 for a tenor with no daily close) | 7 | none (history depth follows the plan; the consensus record is empty on Free) |
| 07 | [AI assistant](python/07_ai_assistant.py) | What did the market, the prints, the auctions and the Fed path just do, in plain words with the source? | 1 (0 when no board matches the question), plus 10 for the Ask question | 2 | Ask Helious on the API |

Credits were measured with a Pro key on 2026-12-16 and 2026-12-17 from each answer's `meta.credits_charged`; a refused call is not charged, and the series list is free. `GET /v1/build-plan?goal=<slug>` gives the recipe's current figure and the monthly cost for a cadence you name.

**Plans.** The Pro boards above (the cross-asset context, the rates board) answer 60 minutes behind on Free, Squawk and Starter keys, and with no key they answer a plan note (`data.locked`) instead of numbers, which the scripts print. Ask Helious on the API is Pro and Ultimate; below Pro it answers with a plan note and charges nothing. Ask takes at most 4 questions a minute on every plan; 07 waits out that limit once (the refusal is not charged) and never re-sends an answered question.

### What the alert bot costs

The bot reads the calendar once each weekday, then looks for results only around the moments on it: each US release time it watches (High and Medium impact by default) at 20, 60 and 180 seconds and 10 minutes, and each Treasury auction close at 3, 6 and 15 minutes. It stops looking at a moment as soon as everything due then has landed, so most moments cost 1 credit. A start on a weekday also reads the auction results once (1 credit): everything already visible to the key is old news and never alerted (if that read fails it is retried after 1, 2, 4 ... up to 30 minutes, a failed call costs nothing, and until it succeeds that day's results are not alerted). Weekends cost nothing; a quiet hour costs nothing.

On the December 2026 calendar (9 release times and 10 auction closes in two weeks) that is about 60 credits a month when every result is in on the first look, and at most about 160. Adding `"Low"` to `IMPACTS` watches every release (31 release times in the same two weeks): about 110 to 350 a month. Those figures are for Pro, and Starter costs the same. On a free key and with no key a print is held for an hour and the bot comes back at its reveal time, so each release time costs 1 more credit (at least 2), and the auction looks move back an hour (the bot reads the delay from `/v1/me`, which is free). On Pro the WebSocket stream pushes the same events the second they land for no credits; that is the build plan's 92-a-month figure for the full recipe.

## Run one

Python 3.10 or later. The alert bot needs the time-zone database, which Windows lacks, so install from the requirements file.

```
pip install -r python/requirements.txt
export HELIOUS_API_KEY=hel_...     # optional; PowerShell: $env:HELIOUS_API_KEY = "hel_..."
cd python
python 06_research_notebook.py cpi 10y
```

Every script prints the sentence Helious gave for each call, then the page to credit, then a small table or calculation from the raw data. A call your plan or budget does not cover prints the reason, the next step and the upgrade link instead of crashing.

## Tests

```
cd python
python -m unittest discover -s tests -t tests     # offline: no key, no network, no credits
python tests/live_check.py                        # with a key: every field the scripts read is still in the API (11 credits)
```

The offline tests run each script on payloads shaped like the API's, and run the alert bot through whole simulated days on a fake clock: one alert per event, each alert linking to its own page, no old auction alerted at start-up, network and server errors survived, prints that land late still alerted, a clean stop on Ctrl-C, and the credits a day costs.

## What the scripts have in common

- **Sentences first.** Every answer opens with `summary`, the same sentence the Helious MCP tool would say. The scripts print it before anything they compute, so the numbers always come with their reading.
- **The source travels with the number.** `source.url` is the Helious page to link. The scripts print it every time; do the same in whatever you build.
- **Keys and plans.** Without a key you get one day of history, no market prices and a small budget shared by your network. A free account gives a key with its own budget and the boards an hour behind; Starter serves live news and prints; Pro and Ultimate serve the live boards, the live stream and Ask Helious. The stream itself is open on every tier as a delayed lane. [helious.io/pricing](https://helious.io/pricing).

## The same recipes without code

Connect the Helious MCP server to Claude, ChatGPT, Cursor or any MCP client and ask `get_build_plan` for a goal: it returns these recipes with the calls in order. [github.com/heliousio/helious-mcp](https://github.com/heliousio/helious-mcp).

## Links

- API documentation: [helious.io/developers](https://helious.io/developers/)
- Use cases, long form: [helious.io/developers/use-cases](https://helious.io/developers/use-cases/)
- Python client: [github.com/heliousio/helious-python](https://github.com/heliousio/helious-python)
- TypeScript client: [github.com/heliousio/helious-typescript](https://github.com/heliousio/helious-typescript)
- Skills on reading the data: [github.com/heliousio/skills](https://github.com/heliousio/skills)

## Licence

MIT. Data served by Helious is covered by the [Helious terms](https://helious.io/terms.html). Helious is operated by TradeIQ Ltd, Glasgow, UK.
