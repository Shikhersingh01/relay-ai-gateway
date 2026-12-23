# Relay v2 · Qwen2.5 benchmark

**22/36 (61.1%) held-out tasks correct** with adaptive routing. The gateway used 171 credits across 45 requests and measured a p95 of 10.410 seconds.

Run completed 2026-12-22 08:29:09 UTC · Windows AMD64 Python 3.15.2 · llama.cpp in process / Windows x64 CPU / four threads.

## Results

| Policy | Correct | p95 (ms) | Hits | Credits | Est. USD | Small / large calls | Retries |
|---|---:|---:|---:|---:|---:|---:|---:|
| Relay adaptive | 22/36 (61.1%) | 10,410.1 | 9/45 (20.0%) | 171 | 0.0171 | 21 / 30 | 15 |
| Always large | 21/36 (58.3%) | 5,632.2 | 9/45 (20.0%) | 180 | 0.0180 | 0 / 36 | 0 |
| 20-word rule | 18/36 (50.0%) | 9,226.7 | 7/45 (15.6%) | 82 | 0.0082 | 27 / 11 | 0 |
| Relay without retry | 17/36 (47.2%) | 9,403.9 | 7/45 (15.6%) | 98 | 0.0098 | 23 / 15 | 0 |

Each comparison below subtracts the baseline from Relay. A negative cost or latency change favors Relay.

- **Against Always large** · +1 correct answer, -5.0% estimated cost, +4,777.9 ms at p95.
- **Against 20-word rule** · +4 correct answers, +108.5% estimated cost, +1,183.3 ms at p95.
- **Against Relay without retry** · +5 correct answers, +74.5% estimated cost, +1,006.1 ms at p95.

Cost is an illustrative proxy. A 0.5B call costs one credit and a 3B call costs five. Each credit represents $0.0001. Cache hits use zero credits. No paid inference service was used. Energy and hardware costs were not measured.

## Which tasks worked?

| Policy | Reasoning | Coding | Passage QA | First-only p95 (ms) | Input / output tokens | Incomplete requests |
|---|---:|---:|---:|---:|---:|---:|
| Relay adaptive | 2/12 (16.7%) | 8/12 (66.7%) | 12/12 (100.0%) | 10,712.6 | 3317 / 926 | 0 |
| Always large | 2/12 (16.7%) | 8/12 (66.7%) | 11/12 (91.7%) | 5,775.4 | 2323 / 170 | 0 |
| 20-word rule | 0/12 (0.0%) | 6/12 (50.0%) | 12/12 (100.0%) | 9,226.7 | 2455 / 1005 | 9 |
| Relay without retry | 0/12 (0.0%) | 5/12 (41.7%) | 12/12 (100.0%) | 9,656.2 | 2455 / 1040 | 9 |

## Did the second call help?

Across the 36 first requests, Relay began with the small model 21 times and the large model 15 times. It retried 15 times. On those prompts, 5 answers changed from wrong to right and 0 from right to wrong compared with the no-retry run. The no-retry policy ran separately, so this is a paired comparison across runs.

Always large solved 0 of Relay’s 14 misses. Relay-only wins totaled 1. A single prompt changes accuracy by 2.8 percentage points.

**Example unique to Relay vs always large** · Order of finish: Tia crossed before Omar but after Nila. Omar crossed before Chen. Who finished second?

Relay used qwen2.5:0.5b and answered <code>Tia</code>. Always large answered <code>Chen</code>. The reference was <code>Tia</code>.

- **h-reasoning-04** · What is the smallest positive integer divisible by both 8 and 12? Without retry <code>The smallest positive integer divisible by both 8 and 12 is their least common multiple (LCM). To find the LCM, we can use the formula: \[ \text{LCM}(a, b) = \frac{&#124;a \times b&#124;}{\gcd(a, b)} \] Where: - \( a \) and \( b \) are the numbers in question. - \( \gcd(a, b) \) is the greatest common divisor</code>. With retry <code>24</code>. Final grade pass.
- **h-coding-11** · Return the sum of the smallest and largest values multiplied by the number of items in xs. Without retry <code>xs = [1, 2, 3] + [4, 5, 6] + [7, 8, 9] + [10, 11, 12] + [13, 14, 15] + [16, 17, 18] + [19, 20, 21] + [22, 23, 24]</code>. With retry <code>(sum(xs) + abs(max(xs) - min(xs))) * len(xs)</code>. Final grade fail.

## What the measurements cover

- 72 authored prompts across three families. Both models answered the same 36 calibration prompts. Only the other 36 prompts count toward held-out quality. Each family contributes 12 unique tasks per split.
- Each policy received the same 36 first requests and nine immediate repeats in a fresh cache. Performance covers 45 requests per policy, 180 total. The designed maximum hit rate is 20%. Truncated answers are excluded from cache and count as quality failures.
- Latency uses nearest-rank p95, the 43rd sorted value among 45 requests. It covers the gateway, generation, confidence calculation and retries. It excludes model warm-up, calibration and the demo UI.
- The grader requires a final integer for reasoning, a normalized short answer for QA, and one restricted Python expression matching 12 input probes for coding. The checker never executes generated Python. A correct idea can fail because of extra text or unsupported syntax.
- The rule chooses large at 20 words. Relay estimates incremental value from paired fixes and regressions, routes directly at a 20% threshold, then checks a 65% reliability floor. A retry also needs positive calibration benefit, remaining credits and time.
- Each request had six credits and a 120 s target. Temperature zero, 2,048-token context, 96 generated tokens maximum. The workload seed was 612. Policy order was Relay without retry → 20-word rule → Relay adaptive → Always large.

The runner loaded the two installed Ollama GGUF files directly with the bundled llama.cpp CPU library. It cleared the model context per call, used Qwen chat formatting and chose the highest logit at each step. The confidence feature is the geometric mean of chosen-token probabilities before greedy selection, excluding the end token. Model time includes this Python calculation. These timings exclude the Ollama HTTP service and GPU execution.

| Model | Warm-up (ms) | Calibration p95 (ms) | Correct on calibration |
|---|---:|---:|---:|
| qwen2.5:0.5b | 1,695.7 | 7,441.8 | 16/36 |
| qwen2.5:3b | 7,189.3 | 4,626.9 | 25/36 |

## Adaptive failure log

Each row shows the full answer used for grading, with whitespace collapsed. The original text and timing are preserved in the JSON records.

**h-reasoning-01 · qwen2.5:3b**

Three notebooks cost 27 rupees in total. What would 7 notebooks cost at the same unit price?

- Expected <code>63</code>
- Observed <code>54</code>
- Grade · answer mismatch. Always large failed.

**h-reasoning-02 · qwen2.5:3b**

A store had 92 lamps. It sold 38 and received 15 more. How many are now in stock?

- Expected <code>69</code>
- Observed <code>49</code>
- Grade · answer mismatch. Always large failed.

**h-reasoning-05 · qwen2.5:3b**

A clock shows 10:48. How many minutes remain until 12:15 on the same day?

- Expected <code>87</code>
- Observed <code>225</code>
- Grade · answer mismatch. Always large failed.

**h-reasoning-06 · qwen2.5:3b**

Five consecutive integers sum to 115. What is the largest integer?

- Expected <code>25</code>
- Observed <code>24</code>
- Grade · answer mismatch. Always large failed.

**h-reasoning-07 · qwen2.5:3b**

A reservoir is 40 percent full at 280 litres. How many litres are needed to fill the rest?

- Expected <code>420</code>
- Observed <code>400</code>
- Grade · answer mismatch. Always large failed.

**h-reasoning-08 · qwen2.5:3b**

A train covers 150 km at 50 km per hour, then 90 km at 90 km per hour. What is its average speed in km per hour for the entire trip?

- Expected <code>60</code>
- Observed <code>54</code>
- Grade · answer mismatch. Always large failed.

**h-reasoning-09 · qwen2.5:3b**

Ria has four times as many stickers as Aman. She gives him 9 stickers and they now have the same number. How many stickers did Ria have originally?

- Expected <code>24</code>
- Observed <code>27</code>
- Grade · answer mismatch. Always large failed.

**h-reasoning-10 · qwen2.5:3b**

A machine triples a number then subtracts 4. Applying it twice to the same starting value in sequence gives 47. What was the starting value?

- Expected <code>7</code>
- Observed <code>5</code>
- Grade · answer mismatch. Always large failed.

**h-reasoning-11 · qwen2.5:3b**

How many two-digit positive integers have digits that sum to 10?

- Expected <code>9</code>
- Observed <code>29</code>
- Grade · answer mismatch. Always large failed.

**h-reasoning-12 · qwen2.5:3b**

A rectangular field has perimeter 70 metres. Its length is 5 metres more than its width. What is its area in square metres?

- Expected <code>300</code>
- Observed <code>180</code>
- Grade · answer mismatch. Always large failed.

**h-coding-02 · qwen2.5:3b**

Return the second item of xs in its original order.

- Expected <code>xs[1]</code>
- Observed <code>xs[(len(xs)//2)-1]</code>
- Grade · unsupported or invalid expression. Always large failed.

**h-coding-04 · qwen2.5:3b**

Return how many times the first value occurs in xs.

- Expected <code>xs.count(xs[0])</code>
- Observed <code>xs[0] * xs.count(xs[0])</code>
- Grade · 1/12 probes. Always large failed.

**h-coding-05 · qwen2.5:3b**

Return the second smallest value of xs, counting duplicates.

- Expected <code>sorted(xs)[1]</code>
- Observed <code>xs[list.index(min(xs, key=xs.count)) + xs.count(min(xs, key=xs.count))] - xs[list.index(min(xs, key=xs.count))]</code>
- Grade · unsupported or invalid expression. Always large failed.

**h-coding-11 · qwen2.5:3b**

Return the sum of the smallest and largest values multiplied by the number of items in xs.

- Expected <code>(min(xs) + max(xs)) * len(xs)</code>
- Observed <code>(sum(xs) + abs(max(xs) - min(xs))) * len(xs)</code>
- Grade · 1/12 probes. Always large failed.

## Limits and reproducibility

This is a single sequential run with 12 test prompts per family and six examples per complexity bin. The deliberate repeats, fixed prompt styles, CPU conditions and policy order limit generalization. The cost assumptions can change the ranking. Use fresh tasks for future tuning and validation.

In the GitHub package, run `python -m relay.evidence` to re-score the stored outputs, check cache origins and recompute the tables without inference. The static demo separates hypothetical routing on recorded calibration outputs from the 180 held-out traces.

Relay is an independent educational project inspired by [RouteLLM](https://arxiv.org/abs/2406.18665).
