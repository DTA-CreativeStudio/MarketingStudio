import json
import re
import sys
import hashlib
from pathlib import Path

names = [
    "DTA_Content_Production_Engine_Specification.md",
    "DTA_Creative_Config.json",
    "DTA_Creative_Studio_Charter.md",
    "DTA_Creative_Playbook.md",
    "DTA_Prompt_Library.md",
]


def fixture():
    return dict(
        zip(
            names,
            [
                "Synthetic specification",
                json.dumps(
                    {
                        "decisions": [
                            dict(id=i, topic="Sample", answer="Draft")
                            for i in range(1, 95)
                        ]
                    }
                ),
                "\n".join(f"| {i:02} Sample {i} | Test |" for i in range(1, 9)),
                "Sample playbook",
                "\n".join(f"#### P{i:02} Sample\nTest" for i in range(1, 53)),
            ],
        )
    )


def read(folder):
    root = Path(folder)
    if not root.is_dir():
        raise ValueError("source directory unavailable")
    if any(entry.name not in names or entry.is_symlink() for entry in root.iterdir()):
        raise ValueError("unexpected source entry")

    return {
        name: (Path(folder) / name).read_text(encoding="utf-8-sig")
        for name in names
        if (Path(folder) / name).is_file()
    }


def validate(files):
    if not isinstance(files, dict):
        raise ValueError("expected source map")
    for k in files.keys() - set(names):
        raise ValueError("unknown source " + str(k))
    for k in names:
        if not isinstance(files.get(k), str) or not files[k].strip():
            raise ValueError("missing " + k)
    spec, raw, charter, book, library = [files[k] for k in names]
    try:
        config = json.loads(raw)
    except ValueError:
        raise ValueError("invalid JSON")
    if not isinstance(config, dict) or not isinstance(config.get("decisions"), list):
        raise ValueError("invalid decisions")
    for key in (
        "brand",
        "assets",
        "palette",
        "themes",
        "layout",
        "quality",
        "typography",
        "formats",
    ):
        if key in config and not isinstance(config[key], dict):
            raise ValueError("invalid " + key)
    seen = set()
    for d in config["decisions"]:
        if (
            not isinstance(d, dict)
            or type(d.get("id")) is not int
            or not {"topic", "answer"} <= d.keys()
        ):
            raise ValueError("invalid decision")
        if d["id"] in seen:
            raise ValueError(f"duplicate decision {d['id']}")
        seen.add(d["id"])
    if any(
        not isinstance(row[k], str) or not row[k].strip()
        for row in config["decisions"]
        for k in ("topic", "answer")
    ):
        raise ValueError("empty decision")
    if seen != set(range(1, 95)):
        raise ValueError("expected decisions 1-94")
    modules = re.findall(
        r"^#### (P\d\d)\b(.*?)(?=^#### P\d\d\b|\Z)", library, re.M | re.S
    )
    if sorted(k for k, v in modules) != [f"P{i:02}" for i in range(1, 53)]:
        raise ValueError("expected modules P01-P52")
    entries = re.findall(r"^\|[ \t]*0([1-8]) ([^|\n]+)\|", charter, re.M)
    if [n for n, v in entries] != list("12345678") or not all(
        v.strip() for n, v in entries
    ):
        raise ValueError("invalid workstream identifiers")
    streams = [v for n, v in entries]
    if len(streams) != 8:
        raise ValueError("expected eight workstreams")
    return dict(
        schemaVersion="1.0",
        config=config,
        references={k: {"status": "unresolved"} for k in ("light", "dark", "icon")},
        modules=dict(modules),
        streams=[s.strip() for s in streams],
        spec=spec,
        charter=charter,
        book=book,
        library=library,
        hashes={k: hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()},
    )


if __name__ == "__main__":
    files = read(sys.argv[1]) if len(sys.argv) > 1 else fixture()
    validate(files)
    print("94 decisions, 52 modules, 8 streams")
    for change in [
        {names[1]: "{"},
        {names[0]: ""},
        {names[1]: json.dumps({"decisions": [dict(id=1, topic="", answer="")] * 2})},
    ]:
        try:
            validate(files | change)
        except ValueError as e:
            print(e)
        else:
            raise RuntimeError("accepted invalid input")


def changes(previous, current):
    """Report identifier changes without logging private answers."""

    def answers(data):
        return {d["id"]: d for d in data.get("config", {}).get("decisions", [])}

    def diff(a, b):
        return sorted(key for key in set(a) | set(b) if a.get(key) != b.get(key))

    return dict(
        changed=diff(previous.get("hashes", {}), current["hashes"]),
        decisions=diff(answers(previous), answers(current)),
        modules=diff(previous.get("modules", {}), current["modules"]),
    )
