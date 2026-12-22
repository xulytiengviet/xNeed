"""Repeat eight synthetic inputs across 1,000 unique jobs and 1,000 resubmissions."""
import json

from examples.workloads import run_batch


def measure():
    batch = run_batch(125)
    rows = batch.pop("results")
    assert batch["jobs"] == batch["replays"] == 1000
    assert batch["balance"]["spent"] == sum(row["spent"] for row in rows)
    assert batch["balance"]["reserved"] == 0 and batch["replay_calls"] == 0
    return dict(batch, unique_fixtures=8, first_run_calls=sum(len(r["history"]) for r in rows))


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
