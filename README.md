# Helious cookbook

**Seven things people build on Helious, as runnable scripts.** Each one is the recipe the API itself returns from `GET /v1/build-plan`: the calls in order, what each returns and what it costs. Copy the one closest to what you are building.

| # | Recipe | The question it answers | Credits a pass | Needs Pro for |
|---|---|---|---|---|
| 01 | [Macro system](python/01_macro_system.py) | Which regime are growth, inflation, policy and the curve in right now? | 8 | the cross-asset context |
| 02 | [Trading algorithm](python/02_trading_algorithm.py) | What just printed, how big a surprise was it, and what is the market doing about it? | 6 | the live stream |
| 03 | [Macro forecast](python/03_macro_forecast.py) | What does the market already price, and where is my forecast different? | 8 | nothing |
| 04 | [Alert bot](python/04_alert_bot.py) | Which print, auction or headline just landed, and is it big enough to tell someone? | 3 | the live stream |
| 05 | [Dashboard](python/05_dashboard.py) | Where do yields, the curve, the week's prints, the auctions and the regime stand, on one screen? | 7 | context and the rates board |
| 06 | [Research notebook](python/06_research_notebook.py) | What happened at past prints and auctions, and what did the market do after? | 7 | nothing (history depth follows the plan) |
| 07 | [AI assistant](python/07_ai_assistant.py) | What did the market, the prints, the auctions and the Fed path just do, in plain words with the source? | 2 | Ask Helious on the API |

Credits are per pass at the time of writing; `GET /v1/build-plan?goal=<slug>` gives the current figure and the monthly cost for a cadence you name.

## Run one

```
pip install helious            # or: pip install git+https://github.com/heliousio/helious-python
export HELIOUS_API_KEY=hel_...  # optional: without it you get the keyless allowance
cd python
python 06_research_notebook.py cpi 10y
```

Every script prints the sentence Helious gave for each call, then the page to credit, then a small table or calculation from the raw data. A call your plan does not cover prints the reason and the upgrade link instead of crashing.

## What the scripts have in common

- **Sentences first.** Every answer opens with `summary`, the same sentence the Helious MCP tool would say. The scripts print it before anything they compute, so the numbers always come with their reading.
- **The source travels with the number.** `source.url` is the Helious page to link. The scripts print it every time; do the same in whatever you build.
- **Keys and plans.** Without a key you get one day of history and the feed an hour behind. A free account gives a key and more; Pro and Ultimate serve live data, the stream and Ask Helious. [helious.io/pricing](https://helious.io/pricing).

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
