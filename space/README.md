---
title: Relay Model Routing Lab
emoji: 🔀
colorFrom: blue
colorTo: indigo
sdk: static
app_file: index.html
pinned: false
short_description: Explore AI routing, budgets and offline task scoring.
---

# Relay · Model routing lab

Try 36 practice tasks in reasoning, constrained Python coding and passage-based question answering. Replay recorded Qwen2.5 answers at five and six credits to see how a retry changes the result. Repeating a request demonstrates an in-tab cache. These interactive examples come from calibration.

Open **Campus demo** to run two small text classifiers and inspect their decisions, retries, cache hits, traces and separate benchmark. Its results apply only to that synthetic ticket experiment.

The static Space never connects to your local Ollama instance, downloads model weights or makes paid API calls. The Benchmark tab displays the saved local CPU evaluation. It compares four policies on 36 held-out tasks and nine repeats each. Inspect individual answers, failures, cache traces and illustrative costs without rerunning inference.

Inspired by [RouteLLM](https://arxiv.org/abs/2406.18665). This is an independent educational project.
