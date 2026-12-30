"""Reject accidental removal or incompatible edits to a released contract."""

import json
from pathlib import Path


def load():
    return {
        n: json.loads(Path(f"contracts/{n}.json").read_text())
        for n in ("event", "openapi", "scene")
    }


def compatible(old, current):
    for name, baseline in old.items():
        candidate = current[name]
        if name == "openapi":
            for path, verbs in baseline["paths"].items():
                for method, definition in verbs.items():
                    if candidate["paths"].get(path, {}).get(method) != definition:
                        raise ValueError(
                            f"Changed {method} {path}. Keep v1 intact and add a new version."
                        )
        elif baseline != candidate:
            raise ValueError(
                "Incompatible "
                + name
                + " schema. Keep existing versions for old consumers."
            )


if __name__ == "__main__":
    from copy import deepcopy

    current = load()
    compatible(json.loads(Path("contracts/v1.lock.json").read_text()), current)
    for name in current:
        broken = deepcopy(current)
        if name == "openapi":
            del broken[name]["paths"]["/v1/jobs"]
        else:
            broken[name]["required"].pop()
        try:
            compatible(current, broken)
        except ValueError:
            continue
        raise RuntimeError("Accepted breaking " + name)
    print("v1 contracts stable, three deliberate breaks rejected")
