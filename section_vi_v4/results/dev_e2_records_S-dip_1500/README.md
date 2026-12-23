# Development records behind Results S2.10

One development trajectory, S-dip seed 1500 at release C, run three times in the three arms before the freeze.
Development data: it supports no claim. Results S2.10 uses it to explain why "value", the decision-time experience, is
verified when cited but not listed in the decision object.

| Folder | Run | Decision object |
|---|---|---|
| `paso3/` | step 3, 30 November 2026 | without "value" |
| `humo/` | first smoke test, 30 November 2026 | "value" listed for every capability |
| `humo2/` | second smoke test, 1 December 2026 | the final object: "value" verified when cited, not listed |

Each arm has its result file (`resultado_*.json`) and the transport log of every model call (`transporte_*.jsonl`), with
the request and the response, as the run wrote them (`moonshotai.kimi-k2.5` on Amazon Bedrock, temperature 0, 2048
output tokens). They were added to the repository on 23 December 2026.

To recompute S2.10 from them: `section_vi_v4/post_freeze/README.md`, section `s2_10_listing.py`. The one-command
reproduction (`section_vi_v4/post_freeze/reproduce_v2.3.sh`, item 9 of `section_vi_v4/REPRODUCE_V2.3.md`) runs it too.
The output is `section_vi_v4/results/s2_10_listing.{json,txt}`.
