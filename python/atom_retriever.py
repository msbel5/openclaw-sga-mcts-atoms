#!/usr/bin/env python3
"""SGA-MCTS atom retriever — Captain queries before planning a new task.

Usage:
    atom_retriever.py "<task summary>"
    atom_retriever.py "<task summary>" --top 5

Embeds the query, vector-searches the lancedb atoms table, returns top-k
APPROVED atoms with cosine similarity > 0.4.

Exit code:
    0  — at least one match returned
    1  — no atoms in store OR no atom passed similarity threshold
    2  — config error (no OPENAI_API_KEY)
"""
import argparse
import json
import os
import sys

import lancedb
import openai


HOME = os.path.expanduser("~")
LANCEDB_PATH = f"{HOME}/.openclaw/lancedb"
TABLE_NAME = "atoms"
EMBED_MODEL = "text-embedding-3-small"
SIM_FLOOR = 0.40   # below this, atom is irrelevant
SIM_STRONG = 0.85  # above this, Captain should adapt the atom


def load_env():
    """Same loader as atom_extractor."""
    if os.environ.get("OPENAI_API_KEY"):
        return
    env_path = f"{HOME}/.openclaw/.env"
    if os.path.exists(env_path):
        for line in open(env_path):
            line = line.strip()
            if line.startswith("OPENAI_API_KEY="):
                os.environ["OPENAI_API_KEY"] = line.split("=", 1)[1].strip().strip('"').strip("'")
                return
    cfg_path = f"{HOME}/.openclaw/openclaw.json"
    if os.path.exists(cfg_path):
        try:
            d = json.load(open(cfg_path))
            api = (d.get("agents", {}).get("defaults", {})
                   .get("memorySearch", {}).get("remote", {}).get("apiKey"))
            if api:
                os.environ["OPENAI_API_KEY"] = api
        except Exception:
            pass


def embed_query(text: str) -> list[float]:
    client = openai.OpenAI()
    resp = client.embeddings.create(input=text[:8000], model=EMBED_MODEL)
    return resp.data[0].embedding


def render_atom(row, sim: float) -> str:
    """Format one atom for Captain's prompt."""
    chain = row.get("agent_chain", "?")
    prem = row.get("premium_reqs_used", 0)
    lessons = row.get("lessons", "")
    return (
        f"---\n"
        f"ATOM {row.get('atom_id','?')[:8]}  cosine={sim:.2f}  "
        f"chain=[{chain}]  premium={prem}\n"
        f"TASK:    {row.get('task_summary','')}\n"
        f"TAGS:    {row.get('tags','')}\n"
        f"LESSONS: {lessons or '(none)'}\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="One-line task summary")
    parser.add_argument("--top", type=int, default=3, help="Top-k results")
    parser.add_argument("--sim-floor", type=float, default=SIM_FLOOR)
    parser.add_argument("--all", action="store_true",
                        help="Include not-yet-approved atoms")
    args = parser.parse_args()

    load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        print("ERROR: OPENAI_API_KEY not set", file=sys.stderr)
        sys.exit(2)

    if not os.path.exists(LANCEDB_PATH):
        print("no atoms yet (lancedb not created)")
        sys.exit(1)

    db = lancedb.connect(LANCEDB_PATH)
    if TABLE_NAME not in db.table_names():
        print("no atoms yet (table missing)")
        sys.exit(1)

    tbl = db.open_table(TABLE_NAME)
    if tbl.count_rows() == 0:
        print("no atoms yet (table empty)")
        sys.exit(1)

    qvec = embed_query(args.query)
    results = (tbl.search(qvec)
                  .metric("cosine")
                  .limit(args.top)
                  .to_list())

    # In lancedb, the search adds `_distance` (1 - cosine for cosine metric)
    # so similarity = 1 - distance
    rendered = []
    for r in results:
        if not args.all and not r.get("approved", False):
            continue
        dist = r.get("_distance", 1.0)
        sim = max(0.0, 1.0 - dist)
        if sim < args.sim_floor:
            continue
        rendered.append((sim, r))

    if not rendered:
        print(f"no atoms above similarity floor {args.sim_floor:.2f}")
        sys.exit(1)

    rendered.sort(reverse=True, key=lambda x: x[0])
    top_sim = rendered[0][0]
    print(f"# Found {len(rendered)} relevant atom(s) for query: {args.query[:80]}")
    if top_sim >= SIM_STRONG:
        print(f"# STRONG MATCH (cosine={top_sim:.2f} >= {SIM_STRONG}) — "
              f"Captain should adapt this proven approach.")
    print()
    for sim, r in rendered:
        print(render_atom(r, sim))

    sys.exit(0)


if __name__ == "__main__":
    main()
