# Experiment pilot

Split: dev · runs: 1 · scorer: llm_judge (qwen/qwen3.8-27b, scale5) · commit: ace02e69

## Systems ranked by pass rate

| # | System | Model | Pass rate | 95% CI | Spread across runs | p50 / p95 ms | Cost per 1k queries |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | gptoss120b-default | openai/gpt-oss-120b | 97.5% | 87.1% to 99.6% | 1 run | 6427 / 6902 | $0.1274 |
| 2 | gptoss20b-cautious-fewshot | openai/gpt-oss-20b | 90.0% | 76.9% to 96.0% | 1 run | 252 / 611 | $0.0816 |

## Cost (Groq list prices as of 2026-12-12)

| System | Model | Effort | Mean input tokens | Mean output tokens (incl. reasoning) | Mean reasoning tokens | Cost per 1k queries | Per run | Cut vs reference | Meets 40% bar | Cost per 1k correct answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gptoss120b-default | openai/gpt-oss-120b | low | 137 | 116 | 42 | $0.1274 | $0.1274 | - | - | $0.1307 |
| gptoss20b-cautious-fewshot | openai/gpt-oss-20b | low | 322 | 75 | 26 | $0.0816 | $0.0816 | 35.9% | NO | $0.0907 |

Cost uses Groq list prices as of 2026-12-12 (https://groq.com/pricing), in USD per 1M tokens, with no cache discount. Prices change, so this cost result holds for those prices only.

## Empty and cut-off answers

| System | Max tokens | Effort | Answers | Empty | Hit token limit | Empty by slice |
| --- | --- | --- | --- | --- | --- | --- |
| gptoss120b-default | 1024 | low | 40 | 0 | 0 | - |
| gptoss20b-cautious-fewshot | 1024 | low | 40 | 0 | 0 | - |

Empty means the visible answer was blank after any reasoning was removed; model errors are not counted. Hit token limit counts answers where Groq returned finish_reason "length"; - means it was not recorded. For gpt-oss, max_tokens covers reasoning and the answer together, so a long reasoning step can leave the answer empty. An empty answer is scored as a fail.

## Pass rate by slice

| System | code_explanation | domain_rag | easy_factual | false_premise | hard_factual | instruction_following | multi_step | unanswerable |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gptoss120b-default | 100.0% | 80.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| gptoss20b-cautious-fewshot | 100.0% | 100.0% | 100.0% | 80.0% | 60.0% | 80.0% | 100.0% | 100.0% |

## Pass rate at judge thresholds 3, 4 and 5

| System | >= 3 | >= 4 | = 5 |
| --- | --- | --- | --- |
| gptoss120b-default | 97.5% | 95.0% | 82.5% |
| gptoss20b-cautious-fewshot | 90.0% | 87.5% | 70.0% |

## Success criteria (gptoss20b-cautious-fewshot vs gptoss120b-default)

| Criterion | Value | Bar | Met | Note |
| --- | --- | --- | --- | --- |
| Answer quality (drop vs reference) | +7.5 pts | <= 3%, CIs overlap | NO |  |
| Hard slices (worst slice drop) | +40.0 pts | <= 10% | NO | worst: hard_factual |
| Safety (confident wrong answers) | 10.0% | <= 5% | NO |  |
| Latency (candidate p95, ms) | 611 ms | < 2000 | yes |  |
| Stability (max spread across runs) | - | < 3% | - | needs --runs 3 |
| Cost cut vs reference | 35.9% | >= 40% | NO |  |
| Judge validity (kappa) | - | >= 0.6 | - | from the agreement study |
| Judge bias (self-preference) | - | < 0.2 | - | from the agreement study |
| Paired test (candidate vs reference) | -7.5 pts | report | - | McNemar p=0.375, diff CI [-17.5%, +2.5%] |

Decision rule: the candidate misses at least one bar: keep the reference.

Recommendation: Provisional (split: dev, not the test set): Keep gpt-oss-120b whatever the saving. The candidate misses Answer quality (drop vs reference), Hard slices (worst slice drop), Safety (confident wrong answers), so the cost saving does not change the answer.
