"""Provider registry: where each status page lives, how its feed is read, which incidents count
as touching the API or coding product, and how the provider defines severity.

`api_coding(components, title)` decides the main view of the dashboard. Rules use component
names where the provider posts them and fall back to the incident title where it does not.
`in_scope` limits a shared page to its AI products (GitHub -> Copilot, Google Cloud -> AI).
"""
import re


def rx(p):
    r = re.compile(p, re.I)
    return lambda s: bool(r.search(s or ""))


_claude_api = rx(r"Claude API|Claude Code|Platform on AWS|Foundry|Cloud Platforms|Google Cloud")
_openai_api = rx(r"^APIs /|Codex")
_copilot = rx(r"Copilot")
_gcp_ai = rx(r"Gemini|Vertex|Agent Platform|Model Garden")
_gcp_api = rx(r"Vertex Gemini API|Gemini on Agent Platform|Gemini Code Assist|Online Prediction|Online Inference|Model Garden")
_api_word = rx(r"\bAPIs?\b|Codestral|Plateforme|platform|Vibe Code|Devstral|model|completions?|endpoint|Mistral Code")
_xai_consumer = rx(r"^(grok bot|grok-bot|grok-com|grok\.com|voice|imagine|ios-app|android-app)$")
_or_site = rx(r"sign-?in|sign-?up|website|web app|dashboard|billing|credits|account page|activity logs|usage (reporting|metrics)")
_cohere_non_api = rx(r"^(Docs|Playground|Website)$")
_groq_non_api = rx(r"^Website$")


def anthropic_api(c, t): return any(_claude_api(x) for x in c)
def openai_api(c, t):
    named = [x for x in c if not re.fullmatch(r"[0-9A-Z]{26}", x)]
    return any(_openai_api(x) for x in named) or (not named and rx(r"\bAPI\b|Codex")(t))
def copilot(c, t): return any(_copilot(x) for x in c)
def gcp_scope(c, t): return any(_gcp_ai(x) for x in c)
def gcp_api(c, t): return any(_gcp_api(x) for x in c)
def mistral_api(c, t): return _api_word(t) or any(_api_word(x) for x in c)
def xai_api(c, t): return any(not _xai_consumer(x) for x in c) if c else rx(r"API|Build|Cursor|IDE|agent")(t)
def deepseek_api(c, t): return any(rx(r"API")(x) for x in c) or rx(r"\bAPI\b")(t)
def openrouter_api(c, t): return not _or_site(t)
def groq_api(c, t): return any(not _groq_non_api(x) for x in c) if c else not rx(r"website|console")(t)
def perplexity_api(c, t): return any(x == "API" for x in c) or (not c and rx(r"\bAPI\b")(t))
def cohere_api(c, t): return any(not _cohere_non_api(x) for x in c) if c else rx(r"\bAPI\b|endpoint|model")(t)


STATUSPAGE_DEF = ("Atlassian Statuspage. The provider sets an impact for each incident: none, minor, major or "
                  "critical. Statuspage proposes one from the worst component status (degraded performance = minor, "
                  "partial outage = major, major outage = critical), and the provider can change it.")
INCIDENTIO_DEF = ("incident.io. Incidents have no overall impact level. We use the worst component status the "
                  "provider posted during the incident: degraded performance = minor, partial outage = major, "
                  "full outage = critical; no affected component = none.")

PROVIDERS = [
    dict(id="anthropic", name="Anthropic", product="Claude, Claude API, Claude Code", platform="statuspage",
         base="https://status.claude.com", api_coding=anthropic_api,
         api_rule="Incident lists the Claude API, Claude Code, or Claude on a cloud platform (AWS, Google Cloud, Foundry) among affected components. The paper uses the Claude API and Claude Code.",
         definition=STATUSPAGE_DEF),
    dict(id="openai", name="OpenAI", product="ChatGPT, OpenAI API, Codex", platform="incidentio",
         base="https://status.openai.com", api_coding=openai_api,
         api_rule="Incident affects a component in the APIs group or any Codex component. Older incidents whose components no longer exist on the page are classified by title (API or Codex).",
         definition=INCIDENTIO_DEF),
    dict(id="github-copilot", name="GitHub Copilot", product="Copilot (GitHub status page)", platform="statuspage",
         base="https://www.githubstatus.com", api_coding=copilot, in_scope=copilot,
         seed=["github_incidents", "copilot_incidents"],
         api_rule="Only GitHub incidents that list a Copilot component are kept; all of them count as coding-product incidents.",
         definition=STATUSPAGE_DEF),
    dict(id="google", name="Google Cloud AI", product="Vertex Gemini API, Gemini Code Assist, Agent Platform",
         platform="gcp", base="https://status.cloud.google.com", api_coding=gcp_api, in_scope=gcp_scope,
         api_rule="Only Google Cloud incidents that list a Gemini, Vertex AI or Agent Platform product are kept; API incidents are those listing the Gemini API on Vertex / Agent Platform, Gemini Code Assist, Model Garden or online inference.",
         definition="Google Cloud Service Health. Each incident has a severity (low, medium, high), which we map to minor, major, critical. Google's public feed lists only incidents it chose to publish there (8 across all of Google Cloud since February 2026 at the last fetch), so this row is not comparable with the others. The Gemini API in Google AI Studio has its own status page with no public machine-readable feed."),
    dict(id="mistral", name="Mistral AI", product="Le Chat, Mistral API, Vibe", platform="compat",
         compat="https://status.mistral.ai/api/v2/incidents.json", base="https://status.mistral.ai",
         api_coding=mistral_api,
         api_rule="No components are published in the feed, so the incident title decides: API, platform, model, completions, endpoint, Codestral, Devstral or Vibe Code.",
         definition="Statuspage-compatible feed with an impact per incident (none, minor, major, critical) set by the provider. The feed returns only the 50 most recent incidents; the history page is closed to automated requests, so older incidents are missing and history grows from the first fetch."),
    dict(id="xai", name="xAI and Cursor", product="Grok, xAI API, Cursor (Grok Build)", platform="xai",
         compat="https://status.x.ai/api/compat/incidents.json", rss="https://status.x.ai/feed.xml",
         base="https://status.x.ai", api_coding=xai_api,
         api_rule="Everything except the consumer Grok products (Grok bot, grok.com, voice, Imagine, mobile apps) counts: the xAI API, the Agent SDK, and Cursor's IDE, CLI, cloud agents, automations and review agents.",
         definition="status.cursor.com now redirects to status.x.ai, so xAI and Cursor share one page and one row. The compat feed gives an impact (none, minor, major, critical) for the 50 latest incidents; older ones come from the RSS feed, whose severity words we map as info = none, disruption = minor, outage = major. Coverage starts in September 2026."),
    dict(id="deepseek", name="DeepSeek", product="DeepSeek chat, DeepSeek API", platform="flashduty",
         base="https://status.deepseek.com", api_coding=deepseek_api,
         api_rule="Incident lists a DeepSeek API service component, or has API in the title.",
         definition="Flashduty status page. No overall impact level; we use the worst component status posted during the incident: degraded = minor, partial outage = major, full outage = critical."),
    dict(id="openrouter", name="OpenRouter", product="OpenRouter API", platform="rss",
         rss="https://status.openrouter.ai/history.rss", base="https://status.openrouter.ai",
         api_coding=openrouter_api,
         api_rule="All incidents except those about sign-in, the website, the dashboard or billing.",
         definition="Datadog status page that publishes only an RSS feed of recent incidents. No severity is published, so impact is shown as unknown and OpenRouter is left out of severity-based measures. Upstream model provider errors are posted as OpenRouter incidents."),
    dict(id="groq", name="Groq", product="GroqCloud API", platform="incidentio",
         base="https://groqstatus.com", api_coding=groq_api,
         api_rule="Incident affects the API or any model component (everything except the website).",
         definition=INCIDENTIO_DEF),
    dict(id="perplexity", name="Perplexity", product="Perplexity app, Sonar API", platform="incidentio",
         base="https://status.perplexity.com", api_coding=perplexity_api,
         api_rule="Incident lists the API component.",
         definition=INCIDENTIO_DEF),
    dict(id="cohere", name="Cohere", product="Cohere API and models", platform="incidentio",
         base="https://status.cohere.com", api_coding=cohere_api,
         api_rule="Incident affects an endpoint, a model, or infrastructure (everything except docs, playground and website).",
         definition=INCIDENTIO_DEF),
]

# Providers we looked for and could not include, with the reason (shown on the page).
MISSING = [
    dict(name="Together AI", url="https://status.together.ai",
         reason="Better Stack page built on automated uptime monitors. Its feed lists one incident (January 2025) and three maintenance notices, so there is no incident history to count."),
    dict(name="Google AI Studio / Gemini API", url="https://aistudio.google.com/status",
         reason="The status page is a JavaScript app backed by a private Google API; there is no public feed. Gemini on Vertex AI is covered through Google Cloud Service Health."),
    dict(name="Cursor (own page)", url="https://status.cursor.com",
         reason="Now redirects to status.x.ai and is counted in the xAI and Cursor row. Cursor's older incident history is no longer served."),
]
