# LLM-eval

Can a cheaper model, or a stricter prompt, replace gpt-oss-120b for a Q&A assistant? And can an LLM judge replace manual review? This wiki documents how the project was rebuilt to answer those questions, one slice per pull request.

The two hypotheses being tested:

H1 (the swap): On the 200 test questions, gpt-oss-20b with the cautious prompt and two worked examples does as well as gpt-oss-120b with its original prompt, and costs at least 40% less. Doing as well means all of these hold: its pass rate is no more than 3 points lower and the two 95% confidence intervals overlap; no question group drops by more than 10 points; no more than 5% of its answers to unanswerable and false-premise questions are confidently wrong; 95% of its responses arrive in under 2 seconds; and its pass rate varies by less than 3 points across 3 repeat runs. Cost is per 1,000 questions at Groq's list prices of 12 December 2026. Both models are used as Groq serves them on its free tier, with that tier's daily limits.

H2 (the judge): The LLM judge from a different model family, Qwen 3.8 27B, agrees with blind human labels well enough to replace a person reading answers: Cohen's kappa of at least 0.6 on 150 hand-labelled answers, and a self-preference gap under 0.2 points on the 1 to 5 scale.

These put into words the bars committed in criteria.py before any run. The wording was added after the pilot; no bar changed.

- Slice 0: [[Foundation|Slice-0-Foundation]] (Cleanup and test setup)
- Slice 1: [[Harness fixes|Slice-1-Harness]] (Week 1)
- Slice 2: [[Dataset|Slice-2-Dataset]] (Week 2)
- Slice 3: [[Metrics and compare|Slice-3-Metrics]] (Statistics behind every result)
- Slice 4: [[Experiments and baselines|Slice-4-Experiments]] (Baselines and the spread of systems)
- Slice 5: [[Judge agreement study|Slice-5-Agreement]] (Week 3)
- Slice 6: [[CI/CD|Slice-6-CI]] (Three GitHub Actions jobs)
- Slice 7: [[Error analysis|Slice-7-Errors]] (Failure categories)
- Slice 8: [[Dataset and scorer integration|Slice-8-Integration]] (Making the parallel slices agree)
- Slice 9: [[README rewrite|Slice-9-README]] (Week 5)
- Slice 10: [[Model migration and weekly model check|Slice-10-Models]] (Groq retired the Llama models)
- Slice 11: [[Stop cleanly on rate limits and resume|Slice-11-Rate-Limits]] (Exit code 3 and resume from the cache)
- Slice 12: [[Settle the cost bar|Slice-12-Cost-Bar]] (40% bar, cost from committed list prices, three-outcome recommendation)
- Slice 13: [[Empty answers and the token limit|Slice-13-Empty-Answers]] (max_tokens includes reasoning; empty and cut-off answers reported per system)
- Slice 14: [[Pilot results and report review|Slice-14-Pilot-Report]] (provisional dev-set pilot, contents and sources in the report, hypotheses written down)

Each page lists what changed, the acceptance criteria and the tests that check them.
