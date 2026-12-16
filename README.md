# Helious cookbook

**Seven things people build on Helious, as runnable scripts.** The seven are the recipes the API itself describes at `GET /v1/build-plan?goal=<slug>`; each script is a short, runnable cut of one recipe, not the whole of it. Copy the one closest to what you are building.

| # | Recipe | The question it answers | This script, credits a run | The full recipe, credits a pass | Pro boards the script touches |
|---|---|---|---|---|---|
| 01 | [Macro system](python/01_macro_system.py) | Which regime are growth, inflation, policy and the curve in right now? | 4 | 8 | the cross-asset context |
| 02 | [Trading algorithm](python/02_trading_algorithm.py) | What just printed, how big a surprise was it, and what is the market doing about it? | 2 | 6 | none (the live stream is the Pro version of this) |
| 03 | [Macro forecast](python/03_macro_forecast.py) | What does the market already price, and where is my forecast different? | 5 | 8 | none |
| 04 | [Alert bot](python/04_alert_bot.py) | Which print or auction just landed, and is it big enough to tell someone? | 1 a day, plus 1 to 3 per release time, plus 2 per weekday | about 92 a month | none (the live stream is the Pro version of this) |
| 05 | [Dashboard](python/05_dashboard.py) | Where do yields, the curve, the week's prints, the auctions and the regime stand, on one screen? | 5 | 7 | the cross-asset context, the rates board |
| 06 | [Research notebook](python/06_research_notebook.py) | What happened at past prints and auctions, and what did the market do after? | 2 to 3 | 7 | none (history depth follows the plan; the consensus record is empty on Free) |
| 07 | [AI assistant](python/07_ai_assistant.py) | What did the market, the prints, the auctions and the Fed path just do, in plain words with the source? | 1, plus 10 for the Ask question | 2 | Ask Helious on the API |

Credits are at the time of writing; `GET /v1/build-plan?goal=<slug>` gives the recipe's current figure and the monthly cost for a cadence you name. A Pro board below Pro answers with a plan note (`data.locked`) instead of the numbers, and the scripts print it.

## Run one

Python 3.10 or later. The alert bot needs the time-zone database, which Windows lacks, so install from the requirements file.

```
pip install -r python/requirements.txt
export HELIOUS_API_KEY=hel_...     # optional; PowerShell: $env:HELIOUS_API_KEY = "hel_..."
cd python
python 06_research_notebook.py cpi 10y
```

Every script prints the sentence Helious gave for each call, then the page to credit, then a small table or calculation from the raw data. A call your plan or budget does not cover prints the reason, the next step and the upgrade link instead of crashing.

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
