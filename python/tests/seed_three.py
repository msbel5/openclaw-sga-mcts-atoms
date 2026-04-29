#!/usr/bin/env python3
"""Seed three handcrafted atoms into the lancedb store for cold-start.

Each atom represents a hypothetical past success (different task category)
so Captain has prior shape examples on day 1.

Usage:
    seed_three.py
"""
import datetime
import json
import os
import sys
import uuid

import lancedb

# Reuse extractor's machinery — parent dir (sga_mcts/) holds atom_extractor.py
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from atom_extractor import (  # noqa: E402
    LANCEDB_PATH, TABLE_NAME, ATOM_SCHEMA,
    embed_text, get_or_create_table, load_env, auto_tag,
)


SEEDS = [
    {
        "task_summary": "Fix typo in README.md heading of a Python project",
        "agent_chain": "liaison,captain,builder,inspector",
        "tool_sequence": [
            {"agent": "captain", "tool": "Read", "input_summary": "README.md"},
            {"agent": "captain", "tool": "sessions_spawn",
             "input_summary": "agentId=builder, fix typo", "target_agent": "builder"},
            {"agent": "builder", "tool": "Edit",
             "input_summary": "README.md heading: corret -> correct"},
            {"agent": "builder", "tool": "Bash",
             "input_summary": "git diff README.md"},
            {"agent": "builder", "tool": "sessions_spawn",
             "input_summary": "agentId=inspector, review", "target_agent": "inspector"},
        ],
        "premium_reqs_used": 3,
        "wall_time_seconds": 180,
        "iterations": 1,
        "lessons": "Inspector wanted the diff in PR description; builder added it on iter 1.",
    },
    {
        "task_summary": "Add a missing test for a config loader function in trading bot",
        "agent_chain": "liaison,captain,builder,inspector",
        "tool_sequence": [
            {"agent": "captain", "tool": "Read",
             "input_summary": "trading/config.py + tests/test_config.py"},
            {"agent": "captain", "tool": "sessions_spawn",
             "input_summary": "agentId=builder, add test", "target_agent": "builder"},
            {"agent": "builder", "tool": "Write",
             "input_summary": "tests/test_config_load.py"},
            {"agent": "builder", "tool": "Bash",
             "input_summary": "pytest tests/test_config_load.py -v"},
            {"agent": "builder", "tool": "sessions_spawn",
             "input_summary": "agentId=inspector", "target_agent": "inspector"},
        ],
        "premium_reqs_used": 4,
        "wall_time_seconds": 280,
        "iterations": 1,
        "lessons": "Inspector required edge-case tests for missing-file and bad-JSON; added on iter 1.",
    },
    {
        "task_summary": "Update stale dependency version in requirements.txt and re-run smoke",
        "agent_chain": "liaison,captain,builder,inspector",
        "tool_sequence": [
            {"agent": "captain", "tool": "Read",
             "input_summary": "requirements.txt"},
            {"agent": "captain", "tool": "Bash",
             "input_summary": "pip list --outdated"},
            {"agent": "captain", "tool": "sessions_spawn",
             "input_summary": "agentId=builder, bump versions", "target_agent": "builder"},
            {"agent": "builder", "tool": "Edit",
             "input_summary": "requirements.txt 3 lines bumped"},
            {"agent": "builder", "tool": "Bash",
             "input_summary": "pip install -r requirements.txt && pytest -x"},
            {"agent": "builder", "tool": "sessions_spawn",
             "input_summary": "agentId=inspector", "target_agent": "inspector"},
        ],
        "premium_reqs_used": 5,
        "wall_time_seconds": 420,
        "iterations": 2,
        "lessons": "First bump broke a deprecated import; reverted one line, then APPROVED on iter 2.",
    },
]


def main():
    load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        print("ERROR: OPENAI_API_KEY not set", file=sys.stderr)
        sys.exit(2)

    os.makedirs(LANCEDB_PATH, exist_ok=True)
    db = lancedb.connect(LANCEDB_PATH)
    tbl = get_or_create_table(db, ATOM_SCHEMA)

    seeded_ids = []
    for seed in SEEDS:
        emb = embed_text(seed["task_summary"])
        atom = {
            "atom_id": str(uuid.uuid4()),
            "created_ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "task_summary": seed["task_summary"],
            "task_embedding": emb,
            "agent_chain": seed["agent_chain"],
            "tool_sequence_json": json.dumps(seed["tool_sequence"]),
            "approved": True,
            "premium_reqs_used": seed["premium_reqs_used"],
            "wall_time_seconds": seed["wall_time_seconds"],
            "iterations": seed["iterations"],
            "git_commit_sha": "",
            "tags": auto_tag(seed["task_summary"]),
            "lessons": seed["lessons"],
        }
        tbl.add([atom])
        seeded_ids.append(atom["atom_id"])
        print(f"seeded {atom['atom_id']}: {seed['task_summary'][:70]}")

    total = tbl.count_rows()
    print()
    print(f"total atoms in store: {total}")
    print(f"seeded {len(seeded_ids)} new atoms")


if __name__ == "__main__":
    main()
