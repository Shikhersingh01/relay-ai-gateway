# Relay · Budget-aware AI gateway

When is a second model call worth the cost? Relay compares a small and a larger local model on paired tasks, estimates where the larger model helps, and checks the remaining budget and time before every call.

**Try the [interactive lab](docs/index.html).** Download the repository and open the HTML file in your browser. Set five credits on the first reasoning prompt, then replay at six. Inspect the first answer and the retry. Replay the same request for a cache hit. In **Benchmark**, change policies while holding the prompt fixed. [See the full run and failure log](reports/LLM_REPORT.md).

| Component | What works in this release | Evidence |
|---|---|---|
| Local LLM gateway | Qwen2.5 0.5B and 3B through Ollama HTTP or a Windows CPU adapter | [Verified run](reports/STATUS.md) with paired calibration, budget checks, retries, cache and JSON traces. |
| Generative evaluation | 36 calibration tasks, 36 held-out tasks, four policies and answer checkers | [Grader audit](reports/audit.json). All 72 reference tasks passed and 72 wrong controls failed as expected. |
| Campus classifier | Two trained classifiers and a learned router that run locally in Python or the browser | [Measured classifier results](campus/results/REPORT.md). Adaptive routing classified 80/96 synthetic tickets correctly. |
| Static site | Interactive replay, budget slider, 180 trace views and a separate campus dashboard | Works without a server, credentials or model downloads. |

**Two kinds of evidence.** Task lab combines recorded calibration answers with your chosen budget. The routing decision at a new budget is a replay. Its time is the sum of recorded calls, excluding browser overhead. Its in-tab cache resets on refresh. The Benchmark tab shows actual held-out requests at the original six-credit cap. The older campus results belong to a separate classification experiment.

## Measured CPU results

The released run used the two installed Qwen2.5 GGUF models (Q4_K_M) on an Intel Core i5-10300H with four CPU threads. No network calls, GPU acceleration or paid API were used for inference. The 36 calibration prompts were separate from the 36 held-out prompts. Nine repeated prompts per policy tested caching.

| Policy | Correct | p95 | Hits | Estimated cost for 45 requests |
|---|---:|---:|---:|---:|
| Relay | 22/36 (61.1%) | 10.41 s | 9/45 (20.0%) | $0.0171 |
| Always large | 21/36 (58.3%) | 5.63 s | 9/45 (20.0%) | $0.0180 |
| 20-word rule | 18/36 (50.0%) | 9.23 s | 7/45 (15.6%) | $0.0082 |
| Relay without retry | 17/36 (47.2%) | 9.40 s | 7/45 (15.6%) | $0.0098 |

Relay got four more answers right than the word-count rule at 2.09 times the estimated spend. It used 5.0% fewer credits than always-large and took 1.85 times as long at p95. The first-request breakdown was 2/12 reasoning, 8/12 coding and 12/12 passage QA. These figures describe one local run on a small authored dataset. Pricing is illustrative and excludes energy.

**The one-task difference.** A passage placed Nila first, Tia second, Omar third and Chen fourth. Asked for second place, the small model returned Tia while always-large returned Chen. The two policies agreed on correctness for the other 35 tasks. This run gives no strong evidence that one model is generally better.

**What failed.** The adaptive router answered 54 instead of 63 on a unit-price task. When asked to count occurrences of the first list value, the final model multiplied that count by the value. The expression passed just one of twelve probes. See the [failure log](reports/LLM_REPORT.md) and [raw traces](reports/requests.jsonl).

## Run locally

Use Python 3.11 or newer. No Python dependency installation is needed. The optional JavaScript checks use Node if present. Start in the repository root.

```sh
python -m relay audit
python -m relay.evidence
python -m unittest discover -s tests -v
python -m relay serve --open
```

On Windows, `Start_Relay.cmd` runs the last command. The default address is [127.0.0.1:8766](http://127.0.0.1:8766/). Stop with Ctrl+C. Without a calibrated backend the server opens in practice mode. Both HTML pages also work directly from disk. To run the classifier tests, change into `campus` and run `python -m unittest -v` and optionally `python check_export.py`.

### Reproduce the CPU run

Both original Ollama GGUF files were opened directly using the installed llama.cpp library. The service port was unavailable to the benchmark process. Both models ran on the CPU with four threads. The generator clears its context per call, formats Qwen chat turns, and takes the highest logit for up to 96 tokens. Confidence uses unmodified token probabilities prior to greedy decoding. The Python calculation is part of the measured latency.

The optional [Windows x64 adapter](relay/native_cpu.py) uses the [llama.cpp public API](https://github.com/ggml-org/llama.cpp/blob/master/include/llama.h). It verifies the exact tested DLL digest, checks each model layer against the installed manifest and rejects a different ABI. It expects the default per-user Windows installation and local model store. No runtime files, downloads or weights are in the ZIP. For new builds or another OS, use the HTTP path below.

```sh
python -m relay doctor --native-cpu
python -m relay ask --native-cpu --kind qa --prompt "My parcel is marked Blue. What color is on the parcel?"
python -m relay serve --native-cpu --open
```

To repeat the full native evaluation, use a separate copy, archive the completed reports first, and run `python -m relay.native_cpu` followed by `python package_release.py`. The native command stops when it finds a completed benchmark or its own run lock. Check for an active run before clearing a stale lock after a crash. For a new comparison, keep report files from different runs in separate directories.

### Generate through the Ollama service

**Optional one-click Windows run.** With the local Ollama app open, launch `Run_Live_Benchmark.cmd` only if you want to pull the two missing Qwen models. This launcher can download about 2.3 GB in total. It warms the models, calibrates, runs the benchmark and rebuilds the two ZIP files and standalone HTML in `dist`. Track progress in `reports/live_status.json`. No publication step runs.

**No-download alternative.** The commands below use existing local weights only.

The portable adapter uses the local [Ollama chat API](https://docs.ollama.com/api/chat) at `127.0.0.1:11434`. It checks the [installed model list](https://docs.ollama.com/api/tags) and rejects missing models, remote aliases and identical model digests. The expected tags are [qwen2.5:0.5b](https://ollama.com/library/qwen2.5:0.5b) and [qwen2.5:3b](https://ollama.com/library/qwen2.5:3b). No runtime, weights or paid credentials ship in this repository. Only the separate, explicit live launcher pulls missing models.

```sh
python -m relay doctor
python -m relay benchmark
python -m relay ask --kind reasoning --prompt "A shop packs 7 bags of 15 apples. How many apples?" --budget 6
python -m relay serve --open
```

The default benchmark warms up both models, measures 36 paired calibration tasks and replays four policies on the held-out set. The CPU profile is intentionally separate from HTTP. For an interactive HTTP session without repeating the benchmark, run `python -m relay calibrate` once, then `python -m relay serve --open`. This writes `reports/serving.json` and preserves the distributed evidence. Reuse the matching profile later with `python -m relay benchmark --reuse`. Restart the server after changing the profile or models. The static report is regenerated by `python -m relay export`.

Preflight returns exit code 2 on missing prerequisites. A failed benchmark writes its reason to `reports/last_attempt.json`. The last completed report is retained across failures. Partial evaluations are never promoted. Review the report timestamp before sharing a saved run. When serving, the dashboard shows the last compatible completed run, independent of current model availability.

## How routing works

```mermaid
flowchart TD
    A[Incoming request] --> B{Cache hit?}
    B -->|Yes| R[Return result and trace]
    B -->|No| C[Estimate benefit of the large model]
    C --> D{High gain and large fits?}
    D -->|Yes| L[Run large]
    D -->|No| E{Small fits?}
    E -->|No| F[Defer]
    E -->|Yes| S[Run small]
    S --> G{Weak answer and retry justified?}
    G -->|Yes| H{Time and credits left?}
    H -->|Yes| L
    H -->|No| R
    G -->|No| R
    L --> R
    F --> R
```

1. **Prevent repeat spend.** Each gateway instance holds up to 256 exact responses for five minutes. Keys include family, unmodified prompt, policy, credit cap and target. Repeats cost zero, make no new model calls and point to the original trace. A new engine has a fresh cache.
2. **Estimate incremental benefit.** Split each family at its calibration median complexity. Complexity counts words and gives two extra points to each number or cue such as “after” and “both”. For the corresponding group, calculate `(large fixes − large regressions) / (group size + 2)`. Prefer the larger model at 0.20 or higher. This is a small empirical table with a hand-designed feature.
3. **Check the limits.** Small costs 1 credit and large costs 5. At 5 credits either can run independently. At 6 a small call can be followed by a large retry. Before dispatch, require the warm calibration p95 to fit the remaining latency target. The cap is enforced per request. The HTTP client uses a socket timeout and the native backend checks deadlines between decoding steps. Warm-up allows 420 seconds per model independently of the serving target. Late completions are flagged.
4. **Measure reliability.** For the small model, group calibration answers by task family and completion signal. If token log probabilities are returned, use the geometric mean token probability in three bands below 0.65, from 0.65 to below 0.90, and at least 0.90. Missing scores, malformed numeric answers and incomplete generations have separate groups. Groups with fewer than three samples fall back to their family. Estimate group reliability as `(correct + 1) / (n + 2)`.
5. **Retry selectively.** Require reliability below 65% or an incomplete response, more observed fixes than regressions, and enough time and credits. Retry at most once. A failed backend call is charged conservatively in the trace. Transport failures stop an evaluation.
6. **Explain each decision.** Per-call traces include model, timings, available token counts, finish reason and estimated cost. The server keeps the latest 100 traces without prompt or answer text. Cache entries contain both. A downloaded receipt includes the answer.

The design takes inspiration from [RouteLLM by Ong et al.](https://arxiv.org/abs/2406.18665). That work studies routing from preference data. Relay uses independent task graders, a two-stage policy and local resource limits. This project makes no reproduction claim.

## Evaluation contract

| Family | Calibration / held out | Quality |
|---|---:|---|
| Reasoning | 12 / 12 | Exact integer after trimming whitespace and trailing periods |
| Coding | 12 / 12 | One Python list expression must pass all 12 deterministic inputs. The checker evaluates a restricted syntax tree. |
| Question answering | 12 / 12 | Normalized short answer or an explicit alias from a supplied passage |

The authored dataset is in [data](data/). The gate sees only task family, prompt features and observed completion signals. The evaluator reads held-out answers after routing to determine correctness. The audit checks exact normalized prompt duplicates and hashes each split. Shared themes, template similarity, small groups and pretraining overlap remain possible.

The seeded workload contains 36 distinct prompts and nine immediate repeats, three per family. Each policy gets a fresh cache and the same sequence, a 6-credit cap and a 120-second target. The policies are adaptive, always-large, a 20-word routing rule and adaptive without retry. The latter isolates the cost and quality of the second call. The workload seed is 612. Both backends use temperature zero, a 2,048-token context setting and up to 96 generated tokens. Native greedy decoding needs no random seed. Hardware, quantization and model loading still affect repeatability.

- **Quality** counts first occurrences only. Deferrals and incomplete results count as errors. A tentative answer is scored on its content.
- **Latency** is nearest-rank gateway p95 over all 45 requests with first-request p95 also reported. It includes model inference, HTTP time on the HTTP backend, cache, routing and trace work. It excludes the outer dashboard connection and offline setup.
- **Cache hit rate** divides hits by all requests. The planned upper bound is 20%. It describes this replay workload.
- **Cost** uses an illustrative $0.0001 per credit. Token counts are recorded separately and left unknown when unavailable. These values do not measure a provider bill, hardware depreciation or energy use.
- **Failure analysis** lists the prompt, reference, actual output, reason, selected model and whether always-large got it right. Unsupported expressions can fail even if mathematically valid. Passing the finite probes cannot prove general correctness.

Running `python package_release.py` rechecks the raw traces and generates a detailed report. A completed run produces `reports/profile.json`, `reports/requests.jsonl`, `reports/benchmark.json` and `reports/LLM_REPORT.md`. The setup cost of calibration is excluded from per-policy serving totals. One short sequential run cannot establish production throughput or statistical superiority. Retune on calibration data only and create a fresh held-out set after inspecting errors.

## API

```powershell
$body = @{ kind = 'reasoning'; prompt = 'What is 24 times 3?'; budget = 6; target_ms = 120000; cache = $true } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8766/api/route -ContentType application/json -Body $body
```

| Method and path | Behavior |
|---|---|
| `POST /api/route` | JSON fields `kind` (reasoning, coding or qa) and `prompt` up to 1,500 UTF-8 bytes. Optional `policy` (adaptive, always_large, rule or no_retry), `budget` 0–6, `target_ms` 1–300000, `cache` boolean. |
| `GET /api/status` | Readiness and measured calibration p95 when available |
| `GET /api/traces` | Recent in-memory traces |
| `POST /api/clear` | Send an empty JSON object to clear cached responses |

The Python server is for trusted, single-user local use. Keep the loopback binding. Public deployment uses the static artifacts only. There is no account-level spending ledger or multi-user authentication.

## Project map

- [relay/ollama.py](relay/ollama.py) and [relay/native_cpu.py](relay/native_cpu.py) implement the HTTP and native adapters.
- [relay/evidence.py](relay/evidence.py) checks the run. [relay/report.py](relay/report.py) builds the release report.
- [relay/gateway.py](relay/gateway.py) owns calibration, the policy and traces.
- [relay/tasks.py](relay/tasks.py) and [relay/evaluate.py](relay/evaluate.py) define the scoring rules and experiment.
- [web](web/) contains the browser sources. [docs](docs/) contains the static release.
- [tests](tests/) has offline regression tests. Fixtures live only in tests and never feed published metrics.
- [campus](campus/) preserves the earlier classifier study with its data, model code and raw records.
- [PUBLISH.md](PUBLISH.md) includes the GitHub and Hugging Face release checklist.
