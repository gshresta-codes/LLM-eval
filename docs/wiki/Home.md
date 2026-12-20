# LLM-eval

Can a cheaper model, or a stricter prompt, replace gpt-oss-120b for a Q&A assistant? And can an LLM judge replace manual review? This wiki documents how the project was rebuilt to answer those questions, one slice per pull request.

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

Each page lists what changed, the acceptance criteria and the tests that check them.
