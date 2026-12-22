"""Validate generated fixtures and all reachable wire packets with Draft 2020-12."""
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from examples.export_profiles import examples, paths, render, VECTORS
from xneed.protocol import handle, verify_decision


def check():
    schema = json.loads(Path("spec/xneed-0.3.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    for path, content in render().items():
        assert path.read_text(encoding="utf-8") == content, f"Regenerate {path.name}"
    for vector in json.loads(VECTORS.read_text()):
        assert verify_decision(vector["packet"], **vector["message"])
    count = 0
    for _, sample in examples():
        for req in (sample, dict(sample, budget=sample["budget"] - 1)):
            for _, history, packet in paths(req):
                message = dict(request=req, history=history)
                validator.validate(message)
                validator.validate(packet)
                assert handle(message) == packet
                assert not validator.is_valid(dict(packet, anything="unknown"))
                count += 1
    print(f"Validated {count} message/decision pairs and all interop vectors")


if __name__ == "__main__":
    check()
