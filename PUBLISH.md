# Release checklist

The project does not create a repository, push code, register a Space or grant a software license. Choose the visibility and licensing terms before sharing. Model weights are excluded.

## 1. Check the project

From the extracted GitHub project root, run the following.

```sh
python -m relay audit
python -m relay.evidence
python -m relay export
python -m unittest discover -s tests -v
```

Open `docs/index.html`. Type 54 on the first reasoning task and check the answer. Replay the first task at 5 and 6 credits. Run again at 6 to inspect the cache hit. In Benchmark, compare the same trace under the four policies. Open Campus demo, select Exam and run twice to see the cache hit. Confirm the benchmark page matches the run status. Review included reports, generated outputs and project attribution before uploading.

## 2. GitHub

Suggested repository name — **relay-ai-gateway**

Suggested description — A local, budget-aware model router with measured confidence fallback, request tracing, safe expression checks and reproducible benchmark tools.

Suggested topics — `llm-routing`, `ollama`, `python`, `model-evaluation`, `inference`, `caching`

1. Create an empty repository under the account you choose.
2. Upload the contents of the extracted project folder. Keep the root README, docs, data, tests and Python package together. Git preserves the included dotfiles. The ZIP itself is a distribution archive.
3. If you prefer the command line, use the following commands from the extracted folder, replacing the URL with your own. Review staged files before committing.

```sh
git init -b main
git add .
git status --short
git commit -m "Add Relay gateway, offline lab and reproducible evaluation"
git remote add origin https://github.com/YOUR-ACCOUNT/relay-ai-gateway.git
git push -u origin main
```

Optional GitHub Pages deployment uses Settings → Pages → Deploy from a branch → main → /docs. [GitHub Pages source settings](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

## 3. Hugging Face Spaces

1. Choose **Create new Space**, name it `relay-model-routing-lab`, and select **Static HTML**. Choose your desired visibility.
2. Extract the Space archive. Put exactly `README.md`, `index.html` and `campus.html` at the Space repository root. Use the Space README with its YAML metadata.
3. Open Task lab, Benchmark and Campus demo. Verify both pages load. The static build includes no model service and requests no credentials.
4. After both sites are live, add the actual URLs to their descriptions. No invented links are included.

[Hugging Face Static HTML Spaces](https://huggingface.co/docs/hub/spaces-sdks-static)

## 4. Updating the report later

To create a new HTTP comparison, archive the measured CPU evidence first. In a fresh working copy with both weights and Ollama available, run `python -m relay benchmark`, inspect the raw records and failures, then run `python package_release.py`. This verifies the saved measurements, embeds the compatible report and failure examples in `docs/index.html`, updates `reports/STATUS.md` and builds both ZIPs. Check for private data before committing. The four finished evidence files are included in the GitHub archive and can be staged normally. Local status, serving profiles, partial results and model weights are excluded. Replace the Space index file and keep the classifier results separate.

## 5. Placement interview

**Defensible CV bullet for this release**

> Built a budget-aware Python gateway for two Qwen2.5 models and evaluated four routing policies on 36 held-out prompts. Confidence-based retries raised accuracy from 47.2% to 61.1% in a local CPU run, with 15 retries and 73 additional credits across 45 requests.

**How to defend it**

The 72 prompts split evenly between calibration and held-out evaluation. I compared the same policy with and without retries to isolate their value. The simple rule cost less. The larger model could give shorter answers than the small model, and retrying adds the time for both calls. On a latency-sensitive workload I would use the measurements to choose the policy. A fresh held-out set would be needed to validate any changes after this run.

**A separate measured result**

> Evaluated a campus-ticket router on 96 held-out synthetic tickets. It achieved 83.3% accuracy with 43.1% lower estimated credit cost than always using the larger classifier.

**What I would explain in a demo**

First, I estimate the value of using the larger model. Next, I check how often similar small-model answers were correct. A second call needs both evidence and remaining capacity. At a five-credit limit I can afford the large model immediately, but after spending one credit I cannot afford a five-credit retry. That distinction motivates learning to route before inference.

The most important limitation is the size of the calibration groups. Some groups have only a few examples, so I use smoothing and fall back to a broader group for sparse signals. I would show results for all policies even if adaptive routing loses to the simpler rule.
