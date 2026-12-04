# AI Reliability

A live dashboard of incidents posted on the public status pages of AI providers: Anthropic, OpenAI, GitHub Copilot, DeepSeek, Mistral, xAI and Cursor, Groq, Perplexity, Cohere, OpenRouter and Google Cloud AI. It shows monthly incidents and incident hours by provider, time to resolve, a time-of-week heatmap and a 90-day table.

Page: https://nyxius-labs.github.io/ai-reliability/ · Companion paper: [When the Model Goes Down](https://github.com/Nyxius-Labs/ai-outages) (Nyx(ius) Labs).

Providers report their own incidents and define severity differently, so the counts measure how often each provider posts, not measured uptime. The page does not rank providers.

## How it works

- `monitor/build.py` fetches every status page (standard library only), updates the store `monitor/data/incidents.json`, and writes `data.json`, which `index.html` and `app.js` draw client-side as inline SVG.
- `scripts/refresh.sh` runs the build, checks the output, and commits and pushes when the incident list changes (and at least once a day).
- Mistral, xAI/Cursor and OpenRouter only publish recent incidents, so their history builds up from the store; keep the refresh running.

```
python3 monitor/build.py            # refresh
python3 monitor/build.py --offline  # recompute from the store
python3 monitor/check_site.py       # checks and a summary table
```

## Schedule

Runs hourly from cron on the lab's VM:

```
17 * * * * /home/darkmagician7star25002100/ext/ai-reliability/scripts/refresh.sh >> /home/darkmagician7star25002100/ext/ai-reliability/refresh.log 2>&1
```
