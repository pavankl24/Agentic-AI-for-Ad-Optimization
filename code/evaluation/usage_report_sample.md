# Token usage and cost report

Final full-dataset run: **37 requests**. Source ledger: `traces/usage_sample.jsonl`.

| Provider | Model | Calls (API) | Cached calls | Vision calls | Input tokens | Output tokens | Total tokens | Est. cost (USD) |
|---|---|---|---|---|---|---|---|---|
| gemini | gemini-3.8-flash | 14 | 0 | 2 | 109,119 | 1,437 | 110,556 | 0.0000 |
| **Total** | | 14 | 0 | 2 | 109,119 | 1,437 | 110,556 | 0.0000 |

- Average tokens per request: 2,988 (input 2,949, output 39)
- Average model calls per request: 0.38
- Estimated total cost: $0.0000; per request: $0.00000
- Prices are list-price estimates per 1M tokens configured in `agent/llm.py`; cached calls were served from the local response cache and cost nothing.
- Media descriptions are cached per file, so vision calls scale with the number of distinct assets inspected, not with requests.
