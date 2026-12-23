# Relay evaluation

Measured on Windows AMD64, Python 3.15.2. Each policy sees 96 unique synthetic tickets and 24 replays per trial. 5 seeded trials reuse the same held-out set. They measure timing variation, not additional independent data.

## Results at the default cap

| Policy | Correct first requests | Accuracy | p95 ms | Cold p95 ms | Hits | Est. USD / trial | Late |
|---|---:|---:|---:|---:|---:|---:|---:|
| Adaptive | 400/480 | 83.3% | 4.0878 | 4.2168 | 20.0% | 0.02850 | 0/600 |
| Always Atlas | 395/480 | 82.3% | 5.6165 | 6.3045 | 20.0% | 0.05010 | 0/600 |
| 8-word rule | 315/480 | 65.6% | 4.0397 | 4.4773 | 20.0% | 0.02450 | 0/600 |
| Adaptive without retry | 375/480 | 78.1% | 3.5467 | 3.7091 | 20.0% | 0.02280 | 0/600 |

## What the second call changed

Across all trials, 55 retries fixed 25 errors and turned 0 correct predictions into errors. 0 adaptive first requests ended in review or deferral.

## Budget sweep

| Credits per request | Accuracy | p95 ms | Est. USD / trial | Retries | Review or deferral |
|---:|---:|---:|---:|---:|---:|
| 1 | 51.0% | 0.5368 | 0.00960 | 0 | 155 |
| 2 | 51.0% | 0.5353 | 0.00960 | 0 | 155 |
| 3 | 51.0% | 0.4118 | 0.00960 | 0 | 155 |
| 4 | 51.0% | 0.2744 | 0.00960 | 0 | 155 |
| 5 | 71.9% | 2.9966 | 0.01880 | 0 | 40 |
| 6 | 82.3% | 5.1019 | 0.02730 | 45 | 0 |
| 7 | 83.3% | 3.6494 | 0.02850 | 55 | 0 |
| 8 | 83.3% | 4.0878 | 0.02850 | 55 | 0 |

## How to read the measurements

- Quality is exact desk accuracy on first occurrences. Review and deferral count as errors. Suggestion wording is not scored. Timings use nearest-rank p95 across all requests. Cold p95 uses first occurrences, with models already trained and warmed.
- Timing includes validation, cache, routing, inference and trace construction. It excludes startup, HTTP, browser rendering, queueing outside the gateway and benchmark bookkeeping.
- Each trial starts with fresh caches. Each class contributes three random repeats. The workload sets the maximum hit rate at 20%. This is not an estimate of real user behavior.
- One illustrative credit is $0.0001. Swift costs 1, Atlas costs 4 plus one per started 8-word block. Both calls are counted on a retry. No billed API was used. Prices are assumptions, not measured electricity or provider fees.
- Lower latency targets may reject calls. Late counts refer to measured misses of the 20 ms target. A preflight estimate cannot guarantee a deadline.

## Adaptive errors

Each row shows the first observed miss for a held-out ticket. The last column allows comparison with always using the larger model on that same trial.

| Ticket | Expected | Returned | Path | Atlas alone |
|---|---|---|---|---|
| Campus sign in OTP did not come by email | login | mail | Swift | mail |
| Every university app rejects my username | login | card | Swift → Atlas | card |
| The library is open but I cannot sign in to any campus service | login | library | Swift | library |
| I get kicked off the campus wiifi constantly | wifi | library | Atlas | library |
| No connectivity near the library shelves | wifi | library | Swift | library |
| I can see my timetable but the course is absent from Moodle | lms | registration | Swift | registration |
| The online test closed before I finished | lms | registration | Swift → Atlas | registration |
| Signed in fine but I can't download the class notes | lms | library | Swift | fees |
| I registered for three courses but was billed for four | fees | registration | Atlas | registration |
| No seats available for chemistry | registration | wifi | Atlas | wifi |
| When is the deadline for adding subjects | registration | lms | Atlas | lms |
| Can I switch between two lab groups | registration | wifi | Swift → Atlas | wifi |
| I paid my tuition but enrollment still says blocked | registration | fees | Swift | fees |
| A returned item is still listed against my name | library | card | Atlas | card |
| Where can I download an ebook for my course | library | registration | Swift | fees |
| I can log in but the papers database asks me to pay | library | fees | Swift | library |
