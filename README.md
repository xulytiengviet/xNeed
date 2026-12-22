# xNeed Protocol

**Proposed by Long Ngo** · [MIT License](LICENSE) · Python 3.10+ · v0.3.0 · Draft wire format `xneed/0.3`

Before an AI agent pays for another read, can the answer still change its decision? xNeed recommends one check at a time, shows two possible cases where that check changes the result, and stops as soon as the decision is settled. The host can reserve the worst remaining cost and avoid duplicate dispatches across local workers.

[Interactive website](https://xulytiengviet.github.io/xNeed/) · [Protocol and host guide](PROTOCOL.md) · [JSON Schema](spec/xneed-0.3.schema.json) · [Test vectors](spec/vectors.json) · [Agent examples](examples/workloads.py)

## Run four agents locally

The Python core uses the standard library. No API keys or live services are needed. From a fresh checkout, try the following commands.

```sh
git clone https://github.com/xulytiengviet/xNeed.git
cd xNeed
python -m examples.workloads
python -m xneed next examples/protocol/search.json
```

| Workload | What the offline example does | Sample result |
| --- | --- | --- |
| [Paid API](examples/protocol/paid-api.json) | Check freshness, then compare a simulated x402 quote before a fallback read. | A fresh sample costs 0. A stale one triggers an 8-credit lookup. |
| [Search](examples/protocol/search.json) | Look for all query terms locally and in two external source fixtures. | A specialist hit after a local miss costs 6 and skips web search. |
| [RAG](examples/protocol/rag.json) | Try an exact match, lexical overlap and cosine similarity on fixture vectors. | The evidence points to handbook-8 or handbook-9. |
| [Data processing](examples/protocol/data.json) | Check schema, duplicate IDs and coordinate bounds. | A duplicate costs 1 and skips the domain check. |

All prices, probabilities and inputs are illustrative. RAG covers the retrieval decision. The host performs generation and checks citations. For a live integration supply a trusted read-only handler for every tool. Do not pass secrets or raw records to the planner.

## Ask, observe and verify

```python
from xneed.protocol import decide, observation, profile, verify_decision

job = profile("search", scope="research", request_id="job-42", input_ref="query-1")
history = [observation("local_index", -1, "miss-1")]
packet = decide(job, history)
assert verify_decision(packet, job, history)
assert packet["tool"] == "specialist_search" and packet["price"] == 6
history.append(observation(packet["tool"], 1, "catalog-5"))
assert decide(job, history)["status"] == "DONE"
```

Use `python -m xneed profile rag` to create a template and `python -m xneed next` to read a message from stdin. `ASK` recommends a read, `DONE` returns the decision and `HOLD` pauses dispatch. The host owns approvals. Tool outcomes must be stable binary observations with fixed costs. The protocol accepts zero-cost local reads and up to nine tools per decision.

- [SQLite ledger](PROTOCOL.md#3-local-host-runtime) reserves the worst remaining cost, records outcomes and replays completed jobs by scope and request ID. An uncertain call stays held for reconciliation.
- [Local MCP adapter](PROTOCOL.md#4-mcp-and-x402) adds `xneed_profile`, `xneed_decide` and `xneed_verify`. Install with `python -m pip install ".[mcp]"`, then let the client start `python -m xneed.mcp_server`.
- [x402 offer matching](xneed/x402.py) compares one v2 exact quote to host-pinned terms. Signing, payments and settlement remain with the host.
- [Replay experiment](benchmarks/replay-results.json) runs eight synthetic inputs over 1,000 distinct jobs and resubmits each job once. The initial runs made 2,000 handler calls, 1,000 at a positive simulated price. The 1,000 replays made zero additional calls. Reproduce with `python -m benchmarks.replay`. This tests local deduplication. It makes no prediction about production savings.

## Try the planner

The original planning and uncertainty APIs are available independently.

```sh
python -m xneed demo
python -m xneed plan examples/plan.json
python -m xneed guard examples/guard.json
```

To install the package and the `xneed` command in a virtual environment, run `python -m pip install .`. The plan, guard and next modes also read standard input if the path is omitted. The CLI accepts one UTF-8 object up to 64 KiB. Invalid input exits with code 2. A valid HOLD decision returns JSON and exits with code 0.

## A decision you can verify

Suppose at least two of three checks must pass. A costs 1 credit, B costs 2 and C costs 3. A has already failed. The agent has 5 credits left.

```python
from xneed import plan, threshold, verify

request = dict(
    table=threshold(3, 2),
    prices=[1, 2, 3],
    positive_pct=[50, 90, 10],
    remaining=5,
    facts=[-1, 0, 0],
)
packet = plan(**request)
assert packet["status"] == "ASK" and packet["test"] == 2
assert packet["pair"] == [2, 6]
assert verify(packet, **request)
```

The planner chooses C. With B positive, changing only C flips the outcome. Calling C first costs 3 + 0.1 × 2 = **3.20** credits in expectation. Calling B first costs 2 + 0.9 × 3 = **4.70**. Both paths fit the cap. A pair demonstrates possible influence. The cost calculation establishes which call to make first.

| Input or output | Meaning |
| --- | --- |
| `table[w]` | Final decision 0 or 1 for world w. Bit i of w is test i, starting at the least significant bit. |
| `facts` | −1 for negative, 0 for unknown, +1 for positive. Known facts consume no additional budget. |
| `prices`, `positive_pct` | Positive integer costs and integer pass probabilities from 1 to 99 percent. |
| `ASK` | One recommended read, a witness pair, feasible alternatives, expected and worst remaining cost including this read. Expectations are rational strings. |
| `DONE` | Every possible completion gives the same decision, −1 or +1. |
| `HOLD` | No decision tree can guarantee completion within the remaining integer budget. |

## Check a policy before switching

```python
from xneed import guard, threshold, verify_guard

inputs = dict(table=threshold(3, 2), prices=[1, 2, 3],
              positive_pct=[50, 90, 10], budget=6,
              bounds=[[40, 60], [80, 95], [5, 20]])
policy = guard(**inputs)
assert verify_guard(policy, **inputs)
assert policy["choice"] == "ADAPTIVE"
assert policy["candidate_savings"] == ["2/5", "21/20"]
```

The default fixed priority is A, B, C. Both policies stop as soon as the decision is known and skip irrelevant checks. The interval gives the expected fixed cost minus the expected adaptive cost. Every interval applies to the probability of a pass given **each** prefix of earlier test indices, independent of the order in which tools are called. Marginal rates alone do not establish those bounds.

When both policies fit, the guard switches only if the entire savings interval is positive. Otherwise it returns `FIXED`. If only the adaptive plan fits, it returns `ADAPTIVE_ONLY` without a savings claim. If neither fits it returns `HOLD`. Start with an unobserved record. Follow the returned tree through `minus` or `plus` until reaching a `decision` leaf. Switching trees midway invalidates the comparison.

## Reproduce the experiment

| Strategy | Expected credits | Expected reads |
| --- | ---: | ---: |
| Read all three | 6.00 | 3.00 |
| Best of six fixed orders with early stopping | 4.50 | 2.50 |
| Adaptive order with the stated probabilities | 3.75 | 2.10 |

These are exact model expectations over eight synthetic outcomes. The specialized Salloum–Breuer–Ben-Dov algorithm also achieves 3.75 credits on this threshold rule. The modeled 16.7% saving is relative to the best fixed order. It excludes CPU cost and latency.

If B and C swap pass rates but the plan stays frozen, its expected cost rises to 5.75. The A, B, C baseline still costs 4.50. Bounds of 10–90% for B and C and 40–60% for A make the guard retain the baseline.

```sh
python -m unittest discover -s tests -v
python -m benchmarks.check
python -m benchmarks.check_guard
```

The independent tree enumerator checks 256 Boolean functions × 27 partial states × 7 budgets and 800 additional seeded cases. The [guard experiment](benchmarks/guard-results.json) compares interval calculations to 500 exhaustive endpoint enumerations and checks 500 random trees. Each benchmark warms up once, records seven timings and measures peak Python allocations separately. Timings depend on the machine.

## Scope

This research implementation supports 1–9 stable binary reads with fixed prices. The nominal optimization assumes independent outcomes. Every complete assignment must be possible. The policy optimizes expected read cost subject to a worst-case completion constraint. It cannot determine whether a supplied rule is appropriate or whether a provider reports the truth.

Use trusted local inputs for verification. Keep authorization, payment, data freshness and atomic budget reservations with the host application. A timeout is an unknown result. Stop and reconcile failures before continuing. The core makes no network calls. The ledger invokes only the handlers you register.

## Attribution and prior work

Long Ngo proposed xNeed as a way to combine checkable relevance, hard budgets and a conservative policy switch for AI agents. It builds on [sequential testing](https://doi.org/10.1016/0022-247X(84)90064-7), [stochastic Boolean function evaluation](https://arxiv.org/abs/2208.03810), [independent condition effects](https://ntrs.nasa.gov/citations/20010057789), [imprecise probability trees](https://doi.org/10.1016/j.artint.2008.03.001) and [robust baseline comparisons](https://proceedings.neurips.cc/paper_files/paper/2016/hash/9a3d458322d70046f63dfd8b0153ece4-Abstract.html).

Copyright © 2026 Long Ngo. Distributed under the [MIT License](LICENSE).

## Website

Open [docs/index.html](docs/index.html) in a browser. It is a self-contained static site with relative asset links. It can also run offline after downloading the repository. The agent walkthrough uses [generated decisions](docs/profiles.js) from the Python reference. The cost lab implements the two-of-three special case. It exports input for the general Python solver.

The website source lives in `main/docs`. The `gh-pages` publishing branch contains the contents of that directory at its root. Keep the two in sync when publishing changes.

Run `python -m tests.check_web` with Node.js installed to compare the JavaScript and Python decisions on 504 configurations and 4,032 outcomes. The optional layout test uses Chrome and Playwright. CI checks six viewport widths, all eight vote combinations on desktop and mobile, and every preset.
