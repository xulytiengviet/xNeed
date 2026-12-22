# xNeed Protocol 0.3

Proposed by **Long Ngo** · [MIT](LICENSE) · Reference implementation **0.3.0** · Draft

An agent has a decision to make, a set of possible reads and a fixed spending limit. Before a tool call, the host asks which reading can still change the answer. After each reading, the same request and its evidence history determine the next step. Implementations can exchange ordinary JSON without sharing an agent framework.

[JSON Schema](spec/xneed-0.3.schema.json) · [Test vectors](spec/vectors.json) · [Offline agents](examples/workloads.py) · [Python API](xneed/protocol.py)

## 1. Exchange

The host owns the rule, tool registry, prices, input snapshot, budget, observation log and evidence. It validates access before constructing a request. An agent may suggest a plan. Approval stays with the host. Keep raw prompts, passages, records, account details and provider credentials outside messages.

1. Send one JSON object containing exactly `request` and `history`. Initially `history` is an empty array.
2. Compute a packet. An `ASK` identifies one relevant read. Verify the packet using the original trusted message. The host checks authorization and reserves funds before dispatch.
3. Append one independently verified observation to the ordered history. Repeat with the same request. The selected strategy stays fixed.
4. Stop at `DONE` or `HOLD`. On uncertain delivery, stop and reconcile with the provider. Never convert a timeout into a negative observation.

Run the [paid API message](examples/protocol/paid-api.json) as follows.

```sh
python -m xneed next examples/protocol/paid-api.json
```

With that input, the first ASK is a free cache check. The worst remaining cost is 8 credits. The nominal expectation is 12/5 credits. If the cache misses, replace the empty history with the following array and run the same command on the updated message.

```json
[{"tool":"fresh_cache","value":-1,"evidence_ref":"miss-24"}]
```

The second ASK is `paid_lookup` for 8 credits. A cache hit instead ends the task at zero cost. With a budget of 7 the planner returns HOLD before the cache check, since a miss would leave the host unable to finish. A host that can establish the cache hit independently may build a smaller decision problem from those known facts.

### Wire format

The CLI reads one UTF-8 JSON object, at most 65,536 bytes, with an optional BOM. Reject duplicate keys, unknown fields, missing fields, non-finite values and decimal or exponential notation for integers. Boolean values cannot stand in for integers. Invalid input is a validation error. A valid HOLD is a successful protocol response. CLI validation failures exit with code 2 and diagnostics on stderr.

Each identifier matches `[A-Za-z0-9][A-Za-z0-9._:-]{0,95}` in full. Treat IDs as opaque and case sensitive. Use a distinct scope per host budget and a fresh ID for each independent job. A retry reuses the same request, including the same ID. Bind the revision to pricing, authorization rules, tool versions, freshness, the corpus and acceptance thresholds. A new snapshot or revised policy requires a fresh job.

| Request field | Required meaning |
| --- | --- |
| `protocol` | Exactly `xneed/0.3`. |
| `scope`, `request_id` | Host budget identifier and stable job ID within that scope. |
| `input_ref`, `revision` | Opaque snapshot and policy identifiers. |
| `unit`, `budget` | One indivisible accounting unit and a per-job cap. Costs and caps are integers from 0 to 10¹². Never mix currencies or unit scales. |
| `profile` | `paid-api`, `search`, `rag`, `data` or `custom`. |
| `tools` | Ordered array of 1–9 distinct tools. Order sets bit positions and fallback priority. Each has an `id`, fixed `price`, nominal `pass_pct` from 1 to 99 and `bounds` of two percentages with 0 ≤ low ≤ nominal ≤ high ≤ 100. |
| `table` | Exactly 2ⁿ zeroes or ones, one final decision per possible assignment. Bit i of a world is tool i, least significant bit first. A set bit means the tool passed. |

Each observation contains exactly `tool`, `value` and `evidence_ref`. Both identifiers must pass validation. Value is +1 (encoded as 1) or −1. Missing information stays outside history. The tool must match the preceding ASK, including on a replay. Reject extra observations after a terminal response. The schema covers structure. Implementations must additionally check numeric representation, bounds, profile consistency and history against the policy.

### Profiles

| Profile | Fallback priority and illustrative prices | Positive result |
| --- | --- | --- |
| [Paid API](examples/protocol/paid-api.json) | fresh_cache 0, paid_lookup 8 | A fresh authorized sample exists. |
| [Search](examples/protocol/search.json) | local_index 0, web_search 4, specialist_search 6 | A source contains all required terms. |
| [RAG](examples/protocol/rag.json) | exact_passage 0, lexical_passages 2, vector_passages 6 | At least one retrieval method meets the configured evidence criterion. |
| [Data](examples/protocol/data.json) | valid_schema 0, unique_record 1, valid_domain 3 | All three data checks pass. |

The first three profiles implement OR. Data implements AND. Built-in names fix the ordered tool IDs and truth table. Hosts supply measured prices and justified probability ranges. Use `custom` for a different rule. All tests must be well-defined in any selected order. Encode prerequisites outside this planner. RAG decides when to stop retrieval. The host remains responsible for checking passage support, source access, citations and generation quality.

## 2. Decisions and reproducibility

Packets echo the seven identity fields from the request and add `step`, `spent`, `remaining`, `strategy` and `status`. The step equals the observation count. Spent is the sum of observed prices, even for negative reads. Remaining equals budget minus spent. Pending authorizations belong to the host ledger.

| Status | Additional fields | Action |
| --- | --- | --- |
| `ASK` | `tool`, `price`, `expected`, `worst`, `pair`, `outcomes` | Validate the recommendation before requesting that read. |
| `DONE` | `decision` of −1 or 1, `expected` of "0", `worst` of 0 | Stop and return the decision with the host evidence. |
| `HOLD` | `reason` of `no_guaranteed_path_within_budget` | Stop before dispatch. Reconsider the rule or funding with a new request. |

For ASK, expected and worst cost both include the next read. Expected cost is an exact reduced nonnegative rational string such as "12/5" or "8". The witness `pair` consists of two possible worlds consistent with history. Choose the smallest world with the selected bit clear whose decision flips when that bit is set, then the world with the bit set. The table entries at those indices form `outcomes`. This proves potential relevance under the supplied rule. It cannot establish source reliability.

### Deterministic selection

For the nominal candidate assume independent binary outcomes, fixed prices and stable responses across the snapshot. At state s with budget b, stop when all remaining worlds agree. Otherwise consider each relevant unread tool i whose two branches can finish within b − cost(i). Minimize

```text
cost(i) + p(i) × E(positive branch) + (1 − p(i)) × E(negative branch)
```

Break ties by lowest worst remaining cost, then lowest tool index. The fallback checks relevant tools in array order and also stops once decided. If no candidate fits, return HOLD. If only the candidate fits, select ADAPTIVE_ONLY. Otherwise compute the fixed cost minus candidate cost in each world. For each prefix of tool bits in array order, independently bound the next conditional pass probability by that tool's interval. Fold differences from leaves to root, choosing the smaller weighted sum at the two endpoints for the lower bound. Select ADAPTIVE only for a strictly positive lower bound. Otherwise select FIXED. Marginal pass rates alone cannot justify this bound.

Recompute the tree from the original request and follow the supplied observations. Never reselect from the remaining tools alone. Cache numerical policy inputs separately from identities and history. The Python solver considers at most 3ⁿ partial states with up to n candidate checks per state. Its bitsets can occupy 2ⁿ bits. Nine is the reference limit.

## 3. Local host runtime

The optional [SQLite ledger](xneed/ledger.py) coordinates workers sharing one durable database on a single machine. Give each worker a separate Ledger connection to the same path. Use the same scope, unit and lifetime limit. For each new budget period use a new host-assigned scope. Only the host may create scopes. Guard the database, backups and evidence store like application data.

```python
from xneed.ledger import Ledger
from xneed.protocol import profile

job = profile("paid-api", scope="team-a", request_id="r-17", input_ref="snapshot-2")
handlers = {
    "fresh_cache": lambda read: read.result(-1, "cache-miss-17"),
    "paid_lookup": lambda read: read.result(1, "sample-17"),
}
with Ledger("agent.sqlite", scope="team-a", unit="credit", limit=40) as ledger:
    receipt = ledger.run(job, handlers)
    print(receipt["status"], receipt["history"], ledger.balance())
```

These callbacks simulate responses. Replace them with authorized, fixed-price, read-only provider adapters. Validate price and set an upstream spending limit before dispatch. Use a provider idempotency key derived from scope, job, tool and step whenever supported. Store the evidence on the host before returning a conclusive result.

* A write transaction binds the first dispatched request to its exact normalized fields and reserves the worst remaining cost. Each dispatch records the pending tool before releasing the write lock. The callback runs outside the transaction.
* Each valid result charges its fixed price and releases any excess reserve. At all times, spent plus reserved is at most the scope limit. A completed job can be replayed after a restart without calling the tool. Reusing a bound key with altered fields raises `Conflict`.
* Inspect the **outer receipt status** first. Its nested `packet` is the planner recommendation. The ledger can override an ASK with HOLD for `scope_budget`, `unregistered_tool` or `awaiting_reconciliation`. Register a missing handler before resuming the same request.
* On timeout, crash or malformed response, keep the reservation. Verify delivery with the provider before using `ledger.reconcile(job, observation("paid_lookup", 1, "verified-17"))` from `xneed.protocol`. Only the trusted host may do this. Reconciliation requires a conclusive outcome and charges the full fixed price once. Run again to continue. A concurrent worker must never reconcile on speculation.
* If the provider cannot establish an outcome, leave the job held. This draft has no automatic expiration, billing refunds, cross-host coordination or exactly-once guarantee at a remote provider. Losing the ledger also loses deduplication.

## 4. MCP and x402

Install the optional stdio adapter on the host with `python -m pip install ".[mcp]"`. Configure your MCP client to launch the environment's Python interpreter. A typical local configuration is shown below.

```json
{
  "mcpServers": {
    "xneed": {"command":"python","args":["-m","xneed.mcp_server"]}
  }
}
```

The [MCP server](xneed/mcp_server.py) exposes three read-only tools. `xneed_profile` takes name, scope, request_id, input_ref and optional budget. `xneed_decide` takes message. `xneed_verify` takes message and packet and returns a matches flag. All three are stateless. The host must validate the original message and evidence independently. No provider registry, wallet or ledger is exposed to the model.

For an [x402 v2 HTTP](https://github.com/x402-foundation/x402/blob/main/specs/transports-v2/http.md) challenge, use [match_offer](xneed/x402.py) to compare a Base64 PAYMENT-REQUIRED value to pinned HTTPS resource, exact scheme, network, asset, recipient, integer atomic amount and timeout cap. This narrow subset requires an extra object and allows up to 32 offers. Test the result with `is not None` because the first index is zero. Pin the conversion between internal credits and asset units on the host. Reject a price change and replan under a new job before authorizing anything.

The helper compares fields only. Your wallet or payment SDK still has to authenticate the service, validate addresses, extensions, settlement and payment requirements, and enforce consent. The examples use a fabricated challenge and no live payment. xNeed does not sign or transfer funds.

## 5. Conformance

Run the commands at the repository root using Python 3.10+ for the core and Python 3.12 for the optional integration checks.

```sh
python -m unittest discover -s tests -v
python -m pip install ".[mcp]" "jsonschema>=4.22,<5"
python -m tests.check_spec
python -m tests.check_mcp
python -m examples.workloads
python -m benchmarks.replay
```

The [vectors](spec/vectors.json) pair each message with its full, expected response. Compare JSON objects independent of key order. Regenerate vectors and the offline browser walkthrough with `python -m examples.export_profiles` after any intentional protocol change.
