#!/usr/bin/env python3
"""Generate the immutable shuffled@1 ID mapping from the V1.2 vocabulary."""

import argparse
import hashlib
import json
from pathlib import Path
import random


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "public/data/vocabulary.json"
TARGET = ROOT / "public/data/learning-maps/shuffled-v1.json"
SOURCE_SHA256 = "043b6c0ff8d890d003cc494bb3ecffd5f87325b254d351e4cc36484b29be4fa8"
LEVELS = (
    ("primary", 1, 90, 11, 130001),
    ("intermediate", 91, 272, 15, 130002),
)


def generate(source_bytes):
    if hashlib.sha256(source_bytes).hexdigest() != SOURCE_SHA256:
        raise ValueError("shuffled@1 requires the original V1.2 vocabulary bytes")
    source = json.loads(source_bytes)
    if set(source) != {str(number) for number in range(1, 273)}:
        raise ValueError("unexpected source set numbers")

    all_ids = set()
    mapping = {}
    for level, first, last, last_capacity, seed in LEVELS:
        capacities = {str(number): last_capacity if number == last else 20
                      for number in range(first, last + 1)}
        word_ids = []
        for number, capacity in capacities.items():
            group = source[number]
            ids = [word["id"] for word in group]
            if len(ids) != capacity or any(not isinstance(word_id, str) or not word_id for word_id in ids):
                raise ValueError(f"invalid source set {number}")
            word_ids.extend(ids)

        expected = set(word_ids)
        if len(expected) != len(word_ids) or all_ids & expected:
            raise ValueError(f"duplicate source ID in {level}")
        all_ids.update(expected)

        shuffled = word_ids.copy()
        random.Random(seed).shuffle(shuffled)
        if shuffled == word_ids:
            raise ValueError(f"shuffle did not change {level}")
        groups = {}
        offset = 0
        for number, capacity in capacities.items():
            groups[number] = shuffled[offset:offset + capacity]
            offset += capacity
        mapped_ids = [word_id for group in groups.values() for word_id in group]
        if len(mapped_ids) != len(expected) or set(mapped_ids) != expected:
            raise ValueError(f"invalid mapping membership for {level}")
        mapping[level] = groups

    if len(all_ids) != 5426:
        raise ValueError("unexpected total vocabulary size")
    document = {"mode": "shuffled", "mappingVersion": 1,
                "sourceSha256": SOURCE_SHA256, "levels": mapping}
    return (json.dumps(document, ensure_ascii=True, separators=(",", ":")) + "\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=TARGET)
    output = parser.parse_args().output
    try:
        generated = generate(SOURCE.read_bytes())
        try:
            with output.open("xb") as file:
                file.write(generated)
        except FileExistsError:
            if output.read_bytes() != generated:
                parser.exit(1, f"Refusing to overwrite {output} with different bytes. Use a new mapping version.\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
