# xNeed

**Proposed by Long Ngo** · [MIT License](LICENSE) · Python 3.10+ · v0.2.0

An AI agent is about to pay for another check. Could the answer change its decision? xNeed finds two possible outcomes that demonstrate why a check matters, computes the least expensive order in expectation under a hard budget, and tests whether a change of plan still saves money when probability estimates vary.

[Interactive article](https://xulytiengviet.github.io/xNeed/) · [Planner](xneed/_core.py) · [Uncertainty guard](xneed/_guard.py) · [Recorded experiment](benchmarks/results.json)

## Try the planner

Clone the repository and run from its root. The reference implementation uses only the Python standard library at runtime.

```sh
git clone https://github.com/xulytiengviet/xNeed.git
cd xNeed
python -m xneed demo
python -m xneed plan examples/plan.json
python -m xneed guard examples/guard.json
```

To install the package and the `xneed` command in a virtual environment, run `python -m pip install .`. Both JSON modes also read standard input if the path is omitted. The CLI accepts one UTF-8 object up to 64 KiB. Invalid input exits with code 2. A valid HOLD decision returns JSON and exits with code 0.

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

Use trusted local inputs for verification. Keep authorization, payment, data freshness and atomic budget reservations with the host application. A timeout is an unknown result. Stop and reconcile failures before continuing. This library performs no network calls, payments or writes to downstream systems.

## Attribution and prior work

Long Ngo proposed xNeed as a way to combine checkable relevance, hard budgets and a conservative policy switch for AI agents. It builds on [sequential testing](https://doi.org/10.1016/0022-247X(84)90064-7), [stochastic Boolean function evaluation](https://arxiv.org/abs/2208.03810), [independent condition effects](https://ntrs.nasa.gov/citations/20010057789), [imprecise probability trees](https://doi.org/10.1016/j.artint.2008.03.001) and [robust baseline comparisons](https://proceedings.neurips.cc/paper_files/paper/2016/hash/9a3d458322d70046f63dfd8b0153ece4-Abstract.html).

Copyright © 2026 Long Ngo. Distributed under the [MIT License](LICENSE).

## Website

Open [docs/index.html](docs/index.html) in a browser. It is a self-contained static site with relative asset links. It can also run offline after downloading the repository. The cost lab implements the two-of-three special case. It exports input for the general Python solver.

The website source lives in `main/docs`. The `gh-pages` publishing branch contains the contents of that directory at its root. Keep the two in sync when publishing changes.

Run `python -m tests.check_web` with Node.js installed to compare the JavaScript and Python decisions on 504 configurations and 4,032 outcomes. The optional layout test uses Chrome and Playwright. CI checks six viewport widths, all eight vote combinations on desktop and mobile, and every preset.
