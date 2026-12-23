# Relay · Budget-aware AI gateway

Relay routes an English campus help-desk ticket to a small or larger local classifier. For an uncertain first answer it can spend the remaining credits on a second opinion. Each decision includes a trace, a suggested desk and a short, prewritten next step.

**The interesting question** is when a larger model is worth calling. On 96 held-out synthetic tickets, Relay sent 54 only to Swift, 31 directly to Atlas and 11 through both. This preserved 80 correct referrals at 285 illustrative credits per trial. Using Atlas for every cache miss got 79 right at 501 credits.

[RouteLLM, Ong et al.](https://arxiv.org/abs/2406.18665) inspired the idea of predicting when the stronger model helps. The paper studies LLM routing learned from preferences. Relay is an independent classification experiment with labels, two local models, a measured fallback, a cache and request limits. It makes no reproduction or general-purpose LLM performance claim.

## 1. Run it

**Fastest demo** — open [the campus dashboard](../docs/campus.html) in a modern browser. It contains the trained weights, retrieval index, router, UI and saved benchmark. It runs inference locally with JavaScript, including on new tickets. The playground measures browser latency live. The benchmark tab always shows the saved Python run. Running `python export_demo.py` from this directory produces a fresh `Relay_Demo.html`.

**Python API and dashboard** — extract the ZIP and open the `relay` directory. On Windows double-click `Start_Relay.cmd` or run the command below in that directory. Use Python 3.11 or later. No package installation, GPU, credentials or external service is needed.

```sh
python app.py --open
```

The server binds to [127.0.0.1:8765](http://127.0.0.1:8765/). Stop it with Ctrl+C. To choose a different port, run `python app.py --port 9000 --open`. If local connections are blocked, the standalone HTML works independently of the server.

### A one-minute demo

Use the 20 ms target and enable the response cache. The playground automatically runs the Exam example once when first opened. Clear the cache for a fresh start. After changing a setting, press **Run request**.

| Step | Try this | What to look for |
|---|---|---|
| 1 | Password, 8 credits | Swift selects Account access for 1 credit. |
| 2 | Wi-Fi, 8 credits | The router sends a disconnection complaint directly to Atlas for 5 credits. |
| 3 | Exam, 5 credits | Swift spends 1 and suggests Library services. The confidence is low. Only 4 remain, so the 5-credit retry is blocked. |
| 4 | Same Exam, 6 credits | Atlas can now correct the suggestion to Learning platform. The trace charges both calls. |
| 5 | Repeat step 4 unchanged | The cached result shows the original model, a fresh trace ID, zero calls and zero credits. |
| 6 | Switch off caching and lower the latency target | Look for a latency rejection or a measured overrun. The exact outcome depends on local speed. |
| 7 | Open Benchmark and Trace log | Inspect all budget caps, failure cases and individual request traces. Click a trace ID for its events. |

A browser may report zero elapsed time for a very fast call. The UI displays `< tick` for this, meaning the interval is below timer resolution. Startup p95 appears when hovering over the engine indicator.

## 2. How the decision works

1. **Check the cache.** Lowercase the ticket and collapse whitespace. Key it by that text, strategy, cap and latency target. Each engine keeps up to 256 responses with a five-minute expiry and least-recently-used eviction. A cache hit bypasses both models and links to its source trace. Disabling caching bypasses reads and writes. A latency-blocked decision is never cached.
2. **Predict the value of Atlas.** Train both classifiers on four fifths of the training set and predict the remaining fifth. Repeat for five folds. Each training ticket gets two judgments from models that did not train on that ticket. Atlas fixed 47 Swift errors and spoiled 5 correct answers in these out-of-fold predictions.
3. **Fit the gate.** Two L2-regularized logistic regressions estimate the probabilities of a fix and a regression. Their difference estimates the gain from Atlas. Inputs are the number of content words, whether all are unknown to Swift, the fraction recognized, the distinct recognized count and the count longer than seven characters. No backend inference is needed to calculate them. At a gain of at least 0.25, prefer Atlas directly. Otherwise try Swift.
4. **Check limits before every call.** The credit cap is hard. Swift costs 1 credit. Atlas costs 4 plus 1 for each started block of 8 input words. A six-word retry costs 1 + 5 = 6 credits. A startup pass over the calibration tickets measures each model's warm p95. Require that forecast to fit the remaining time after subtracting elapsed work. If a direct Atlas call cannot fit, adaptive routing tries Swift. If neither fits, defer.
5. **Check Swift's evidence.** Use its top score to look up empirical reliability on an independent calibration set. Retry only if smoothed accuracy is below 65%, fixes outnumber regressions in the bin, and the remaining cost and time allow Atlas. Otherwise flag a weak answer or send an unmatched ticket to review. There is at most one retry.
6. **Account for the result.** Each call contributes its own cost and time. Events show policy, model path and reason. A late result is flagged even if admission succeeded. The last 100 traces are stored in memory without the original ticket text. Cache keys do contain normalized ticket text. Use fictional tickets in the demo.

The gain cutoff of 0.25 and confidence floor of 0.65 are policy choices selected before testing. They separate the high expected-gain cases and the lowest-reliability group. Neither threshold is a proven optimum. The latency check is a forecast. An in-flight call can overrun and is never forcibly interrupted. Each request has its own credit cap. There is no account-level spending ledger.

### Models and calibration

| Component | Method | What is stored |
|---|---|---|
| Swift | Multinomial Naive Bayes with additive smoothing of 0.25 and equal priors | Top nine terms per desk, 69 distinct terms and 552 log weights |
| Atlas | TF-IDF retrieval using word unigrams, word pairs and character 3–5 grams | 160 labeled examples and 3,504 IDF values. The index and IDF table hold 11,267 numeric entries in total. |
| Router | Two logistic regressions on standardized features | Five coefficients and an intercept for each outcome |

Atlas retrieves the five nearest examples by cosine similarity. Each contributes its cubed similarity to its label. This gives strong matches more influence. Its numeric entry count describes stored values, not neural parameters. A classifier with no matching features abstains.

The confidence estimate for a bin is `(correct + 1) / (count + 2)`. This avoids treating a handful of successes as certainty. Bins use all 80 calibration tickets, including requests the gate might route directly. Their reliability can shift on the smaller set that actually reaches Swift.

| Swift top score | Correct | Smoothed accuracy | Atlas fixes | Atlas regressions |
|---|---:|---:|---:|---:|
| Below 0.50 | 4/32 | 14.7% | 25 | 1 |
| 0.50 to below 0.80 | 27/34 | 77.8% | 3 | 1 |
| 0.80 to below 0.95 | 6/8 | 70.0% | 1 | 0 |
| 0.95 to 1.00 | 6/6 | 87.5% | 0 | 0 |

The two middle bins illustrate sampling noise. These are group estimates. They do not guarantee correctness on an individual ticket. Atlas's similarity vote is recorded as a raw score only.

## 3. Evaluate the trade-off

From the project directory, run the following commands. The evaluator rewrites the saved results. Export again to embed the latest measurements in the standalone file.

```sh
python -m unittest -v
python evaluate.py
python export_demo.py
```

If Node.js is already available, `python check_export.py` checks the bundled script syntax and compares the offline inference engine against Python for 96 tickets × 8 caps. A generous 60-second target isolates model and budget behavior from runtime noise. This optional check also exercises a retry and a cache hit.

### Recorded run

Each of eight desks has 20 training, 10 calibration and 12 held-out examples. All 336 English tickets were written for this project. Splits are fixed, with normalized-token duplicate checks and file hashes. They share a domain and some phrasing. The system is trained from scratch on startup. Test labels are used by evaluation and verification only.

| Policy | Correct / 96 | Accuracy | p95 ms | Cache hit rate | Credits / 120 requests | Est. USD / 120 |
|---|---:|---:|---:|---:|---:|---:|
| Adaptive | 80 | 83.3% | 4.09 | 20% | 285 | $0.0285 |
| Always Atlas | 79 | 82.3% | 5.62 | 20% | 501 | $0.0501 |
| 8-word rule | 63 | 65.6% | 4.04 | 20% | 245 | $0.0245 |
| Adaptive without retry | 75 | 78.1% | 3.55 | 20% | 228 | $0.0228 |

- Each policy sees the same seeded sequence in each of five trials. A fresh cache starts each trial. There are 96 distinct tickets plus 24 deliberate duplicates, three per desk. Every policy uses the same cache and the same 8-credit and 20 ms limits. The rule uses Atlas for at least eight words and Swift otherwise, with no retry. Always Atlas uses Atlas on every miss.
- Exact desk accuracy counts first occurrences only. Reviews and deferrals count as wrong. Each trial produced the same number correct on this run. Repetitions measure timing variation and do not increase the independent sample size. This does not evaluate the wording of the suggested action.
- p95 uses the nearest rank across 600 gateway requests per policy on Windows AMD64, Python 3.15.2. It includes validation, routing, cache, model time and trace construction. It excludes training, startup, HTTP and browser rendering. These are single-client local measurements. Real load can change the result.
- The 20% hit rate comes from the replay design. It cannot forecast campus traffic. Using a price of $0.0001 per credit makes the comparison concrete. This is an illustrative pricing assumption. No API charges were incurred. Electricity and hardware costs were not measured.
- The adaptive policy used **43.1% fewer estimated credits** than always-large, computed as `(501 − 285) / 501`. It spent 40 more credits than the rule and got 17 more tickets right. The retry added 57 credits versus the no-retry policy and fixed five of 11 retried tickets per trial.
- Adaptive and always-large were both right on 78 tickets and both wrong on 15. Adaptive alone was right on two, Atlas alone on one. This small paired difference does not establish superior accuracy. A larger independent test set is needed.

See [the generated report](results/REPORT.md) for cold p95, the budget sweep, deadline misses and every adaptive failure. [Summary JSON](results/benchmark.json) contains the settings and hashes. [Request records](results/requests.jsonl) contain one row per policy, cap, trial and request. The default cap is reused in the sweep. The table above describes the bundled run. Reruns will differ in timing.

### Failure cases worth showing

| Held-out text | What went wrong | Next experiment |
|---|---|---|
| No connectivity near the library shelves | Both models chose Library services. The place name dominated the network problem. | Collect location-versus-intent examples and evaluate on a fresh split. |
| I can log in but the papers database asks me to pay | Swift picked finance and stayed above the retry floor. Atlas alone got library right. | Evaluate reliability separately on tickets that mention multiple services. |
| All mail from the registrar is missing | Atlas chose registration. Swift correctly kept the ticket with email support. | Measure regressions as well as fixes when changing the larger model. |

## 4. API and project map

A route request can be sent from another terminal while the Python server is running.

```powershell
$body = @{ text = 'I cannot open my online exam'; budget = 6; latency_ms = 20; cache = $true } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/api/route -ContentType application/json -Body $body
```

| Endpoint | Purpose |
|---|---|
| `POST /api/route` | Required English `text` up to 500 characters. Optional integer `budget` 0–8, `latency_ms` 0–60000, boolean `cache`, and `strategy` from `adaptive`, `rule`, `no_retry`, `always_large`. |
| `GET /api/info` | Model sizes, startup forecasts and default settings |
| `GET /api/traces` | Recent traces, newest first |
| `POST /api/cache/clear` | Clear cached responses with JSON body `{}` |
| `GET /api/benchmark` | Most recent saved Python evaluation |

`models.py` trains the classifiers and gate. `gateway.py` applies policy and accounting. `app.py` serves the dashboard and JSON endpoints. `web/` contains the shared interface and the browser inference engine. `evaluate.py` runs the benchmark. `test_relay.py` checks behavior and recomputes summary statistics from the raw records.

This is a local, single-user prototype. It does not send tickets to real desks. It lacks authentication, multi-user isolation, persistent quotas and production load testing. A browser tab has its own cache and trace history. Python clients share the running server's memory. Restarting clears it.

## 5. Defend it in an interview

**CV bullet**

> Built a budget-aware Python gateway for campus ticket classification with a learned router, calibrated retries, caching and tracing. Achieved 83.3% accuracy on 96 held-out synthetic tickets at 43.1% lower estimated cost than always using the larger classifier.

**Why learn to route instead of using prompt length?** A short request can lack all of Swift's vocabulary. The router learns where the two models differ. The length rule missed 17 more tickets in this test, while spending fewer credits.

**Why both a gate and a retry?** The gate can save the first call on likely hard requests. A retry catches uncertain answers after actual inference. Removing retries dropped the score from 80 to 75 correct and reduced p95 and estimated cost. That ablation exposes the trade-off.

**How would you extend this to LLMs?** Keep the gateway interface. Replace both predictors with approved model adapters, collect paired outputs and independent correctness or preference labels, then retrain the router and calibrate a new confidence signal. Measure actual token counts, timeouts, concurrency and provider costs on fresh data before making cost claims. No LLM or hosted service is configured here.
