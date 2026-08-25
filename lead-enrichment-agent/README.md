# Lead Enrichment Agent

A working Google ADK agent that researches companies on the web, scores them against an ideal customer profile you write in plain English, and outputs a ranked CSV where **every score is traceable to a source URL**.

Runs entirely on the Gemini free tier. No paid search API, no vector database, no framework beyond ADK.

Verified against `google-adk` 2.7.1.

---

## Quick start (10 minutes)

```bash
# 1. install
pip install -r requirements.txt

# 2. add your key — get one free at aistudio.google.com
cp lead_agent/.env.example lead_agent/.env
# then edit lead_agent/.env and paste your key

# 3. try it interactively (run from THIS directory, not from lead_agent/)
adk web
```

Open the URL it prints (usually `http://localhost:8000`), pick **lead_agent** in the top-left dropdown, and type:

```
Research and score this company: Vanta
```

You'll watch the Researcher search, then the Scorer save a row. Check `output/results.csv`.

If `lead_agent` isn't in the dropdown, you're in the wrong directory — `adk web` must run from the folder *containing* `lead_agent/`.

Terminal alternative: `adk run lead_agent`

### Then batch and evaluate

```bash
python scripts/run_batch.py --limit 5     # 5 companies from data/companies.csv
python scripts/run_evals.py               # score quality vs your own judgment
python scripts/run_batch.py               # the full list
```

---

## Files

```
lead-enrichment-agent/
├── lead_agent/
│   ├── agent.py          # the agent: Researcher -> Scorer pipeline
│   ├── icp.md            # YOUR ideal customer profile — edit this first
│   ├── tools.py          # save_row, with validation the model must satisfy
│   ├── cache.py          # SQLite: results, cached research, usage log
│   ├── config.py         # model, paths, free-tier pacing
│   └── .env.example      # copy to .env, add your key
├── scripts/
│   ├── run_batch.py      # CSV in, ranked CSV out. Resumes, paces, retries
│   └── run_evals.py      # MAE and verdict-match vs your own scores
├── data/
│   ├── companies.csv     # input list (edit freely)
│   └── evals.json        # 15 test cases — REPLACE the scores with yours
└── output/               # created on first run: leads.db, results.csv
```

---

## How it works

```
SequentialAgent "LeadEnrichmentPipeline"
  │
  ├── 1. Researcher   tools=[google_search]     → state["research_findings"]
  │      Gathers only what it can find. Every fact carries a URL.
  │      Missing facts are written as "not found" — never guessed.
  │
  └── 2. Scorer       tools=[save_row]          → writes the row
         Scores using ONLY the findings above. No search ability, by design.
```

### Why two agents instead of one

This is the detail that costs beginners two days. **ADK does not allow a built-in tool like `google_search` and your own function tool on the same agent** — only one built-in tool per agent, and no other tools of any type alongside it. One agent with both `google_search` and `save_row` looks correct and fails.

Splitting them is the fix, and it's also better design: the agent gathering evidence is not the agent passing judgment, so the reasoning stays auditable. State moves between them via `output_key="research_findings"` on the researcher and `{research_findings}` in the scorer's instruction.

### Why every score must carry a URL

`save_row` rejects any call whose `sources` field contains no `http`. The model then reads the error message and retries. This is a hard structural guardrail against invented evidence — a score nobody can trace is a score nobody will trust.

The same validation rejects out-of-range scores and one-line reasoning.

---

## Staying inside the free tier

**Cost per company: 2 model requests** (one research, one score). Your daily company budget is roughly your requests-per-day allowance divided by 2.

Free-tier limits are per project, not per key, and daily quotas reset at midnight Pacific. Check your live numbers in Google AI Studio rather than trusting any figure in a blog post — Google notes the limits aren't guaranteed.

Four protections are already built in:

| Protection | Where | What it does |
|---|---|---|
| Result cache | `cache.py` | Already-scored companies are skipped. Re-runs cost nothing |
| Research cache | `cache.py` | Raw findings stored, so re-scoring after a prompt change costs **zero searches** |
| Pacing | `config.SECONDS_BETWEEN_COMPANIES` | 4s gap keeps you under requests-per-minute |
| Backoff | `run_batch.py` | Rate-limit errors retry at 10s, 20s, 40s, 80s, 160s |

**The habit that matters:** tune prompts against cached research, not live searches. Run `run_batch.py --limit 5` once, then iterate with `run_evals.py` — it reuses cached findings automatically and only the scoring step costs quota.

Use `gemini-2.5-flash`. Do not switch to Pro to fix bad output; fix the instruction.

---

## The 10-day plan

| Day | Do this | Done when |
|---|---|---|
| 1 | Install, add key, `adk web`, score 1 company you know well | A row in `output/results.csv` |
| 2 | Rewrite `lead_agent/icp.md` for a real customer profile | It reads like a sales brief |
| 3 | `run_batch.py --limit 5`. Read all 5 rows critically | You disagree with some scores |
| 4 | Replace every `expected_score` in `data/evals.json` with your own | No PLACEHOLDER notes left |
| 5 | `run_evals.py`. Write the numbers down | You have a baseline MAE |
| 6 | Fix the largest gaps in the Scorer instruction. Re-run evals | Verdict match improves |
| 7 | Tighten the Researcher: what facts is it missing? | Fewer "not found" fields |
| 8 | Full `run_batch.py` on 20 companies | Survives Ctrl+C and resumes |
| 9 | Expand `data/companies.csv` to 50 real companies and run | 50 sourced rows |
| 10 | Read all 50. Fix only the top 2 failure patterns | You'd show it to a customer |

**Day 4 and 5 are the days people skip.** Building the eval set before tuning is what separates a tool from a demo. Without it you cannot tell a real improvement from a lucky run.

---

## Reading the eval output

```
company                       yours  agent   gap   src
Ramp                             65     30   -35   yes
Front                            80     72    -8   yes
--------------------------------------------------------
MAE              12.4
verdict match    13/15 (87%)
sourced scores   15/15
```

**Verdict match is the number that matters** — how often the agent agrees with you on good-fit vs bad-fit. MAE of 12 with high verdict agreement is a working agent. MAE of 5 that flips good and bad is not.

`src` showing `NO` on any row means the guardrail was bypassed. Investigate immediately.

---

## Troubleshooting

| Symptom | Cause |
|---|---|
| `lead_agent` not in the `adk web` dropdown | Run `adk web` from the project root, not from inside `lead_agent/` |
| `API key not valid` | `lead_agent/.env` missing or still contains the placeholder |
| Scorer invents facts | Your ICP is vague, or the researcher returned little. Tighten `icp.md` |
| `save_row` errors repeatedly in logs | Working as intended — the model is being forced to include sources |
| 429 / RESOURCE_EXHAUSTED | Daily quota hit. Backoff handles bursts; a daily cap needs waiting |
| AFC warning at startup | Harmless ADK notice, safe to ignore |
| Every score is 0 | Search returned nothing. Check the company names in your CSV |

---

## Rules for the first two weeks

1. **Don't add a third agent.** Master this linear pipeline first.
2. **Don't add a vector database.** You have no retrieval problem.
3. **Don't switch models when output is bad.** It's the instruction 90% of the time.
4. **Don't let the Scorer search.** Separating research from judgment is the whole point.
5. **Never accept a score without a source URL.**

## Extending it later, once this works

- Cost logging per run — the `usage` table is already there for it
- A second scorer that reviews the first one's reasoning (your first real multi-agent pattern)
- Swap `google_search` for a site-specific researcher (careers pages, filings)
- Approval gate before any outbound action, if you ever add one

## Sources

- ADK quickstart, project structure, and `adk web`: https://google.github.io/adk-docs/get-started/quickstart/
- Built-in tool limitations (the one-built-in-tool rule): https://google.github.io/adk-docs/tools/built-in-tools/
- SequentialAgent and `output_key` state passing: https://google.github.io/adk-docs/agents/workflow-agents/sequential-agents/
- Runner, InMemorySessionService, `run_async`: https://google.github.io/adk-docs/tutorials/agent-team/
- Gemini API rate limits: https://ai.google.dev/gemini-api/docs/rate-limits
