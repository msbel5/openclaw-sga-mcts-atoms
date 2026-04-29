#!/usr/bin/env python3
"""SGA-MCTS atom extractor — turns a successful session into a stored atom.

Usage:
    atom_extractor.py <session_id>
    atom_extractor.py --from-file <path-to-jsonl>

Reads session log (.jsonl), extracts task summary + tool sequence + outcome,
embeds task_summary via OpenAI text-embedding-3-small, stores atom in
lancedb table at ~/.openclaw/lancedb/atoms.
"""
import argparse
import datetime
import glob
import json
import os
import sys
import time
import uuid

import lancedb
import openai
import pyarrow as pa


HOME = os.path.expanduser("~")
LANCEDB_PATH = f"{HOME}/.openclaw/lancedb"
TABLE_NAME = "atoms"
EMBED_MODEL = "text-embedding-3-small"
EMBED_DIM = 1536


def load_env():
    """Load OPENAI_API_KEY from ~/.openclaw/.env if not already set."""
    if os.environ.get("OPENAI_API_KEY"):
        return
    env_path = f"{HOME}/.openclaw/.env"
    if not os.path.exists(env_path):
        return
    for line in open(env_path):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == "OPENAI_API_KEY":
            os.environ["OPENAI_API_KEY"] = v.strip().strip('"').strip("'")
            return
    # Also check the memorySearch.remote.apiKey buried in openclaw.json (fallback)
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


def find_session_file(session_id: str) -> str | None:
    """Search common Pi paths for a session jsonl by id."""
    candidates = [
        f"{HOME}/.openclaw/agents/*/sessions/{session_id}.jsonl",
        f"{HOME}/.openclaw/sessions/{session_id}.jsonl",
    ]
    for pattern in candidates:
        matches = glob.glob(pattern)
        # Filter out trajectory files
        matches = [m for m in matches if "trajectory" not in m]
        if matches:
            return matches[0]
    return None


def parse_session(path: str) -> dict:
    """Read session jsonl, return summary dict.

    Returns: {
        task_summary, agent_chain (list[str]), tool_sequence (list[dict]),
        first_ts (epoch seconds), last_ts, agent_id (the owner of the session)
    }
    """
    events = []
    for line in open(path):
        try:
            events.append(json.loads(line))
        except Exception:
            pass

    # Extract first user message as task_summary
    task_summary = ""
    for e in events:
        if e.get("type") == "message":
            m = e.get("message", {})
            if m.get("role") == "user":
                content = m.get("content", "")
                if isinstance(content, list):
                    # Multimodal content list — take text parts
                    parts = []
                    for c in content:
                        if isinstance(c, dict) and c.get("type") == "text":
                            parts.append(c.get("text", ""))
                    content = " ".join(parts)
                task_summary = str(content).strip()[:300]
                break

    # Owner agent id from path
    agent_id = "unknown"
    parts = path.split("/")
    if "agents" in parts:
        i = parts.index("agents")
        if i + 1 < len(parts):
            agent_id = parts[i + 1]

    # Extract tool calls + spawned agents
    tool_sequence = []
    agent_chain = [agent_id]
    for e in events:
        if e.get("type") != "message":
            continue
        m = e.get("message", {})
        content = m.get("content", "")
        if not isinstance(content, list):
            continue
        for c in content:
            if isinstance(c, dict) and c.get("type") == "toolCall":
                tname = c.get("name", "?")
                tinput = c.get("input", {})
                # If this is sessions_spawn, capture the target agent
                target_agent = None
                if isinstance(tinput, dict):
                    target_agent = tinput.get("agentId")
                input_summary = ""
                if isinstance(tinput, dict):
                    if "task" in tinput:
                        input_summary = str(tinput["task"])[:120]
                    else:
                        input_summary = json.dumps(tinput)[:120]
                tool_sequence.append({
                    "agent": agent_id,
                    "tool": tname,
                    "input_summary": input_summary,
                    "target_agent": target_agent,
                })
                if target_agent and target_agent not in agent_chain:
                    agent_chain.append(target_agent)

    # Timestamps from file mtime as fallback
    mtime = os.path.getmtime(path)
    first_ts = int(mtime - 60)  # rough
    last_ts = int(mtime)

    return {
        "task_summary": task_summary or "(no user message captured)",
        "agent_chain": agent_chain,
        "tool_sequence": tool_sequence,
        "first_ts": first_ts,
        "last_ts": last_ts,
        "agent_id": agent_id,
    }


def detect_outcome(parsed: dict) -> dict:
    """Heuristic outcome detection from tool_sequence + summary text."""
    tools = parsed["tool_sequence"]
    # iterations = count of inspector spawns
    iterations = sum(1 for t in tools if t.get("target_agent") == "inspector")
    # approved heuristic: did session_summary mention APPROVED?
    approved = False  # caller should override based on actual outcome
    return {
        "approved": approved,
        "premium_reqs_used": 0,  # caller may set
        "wall_time_seconds": parsed["last_ts"] - parsed["first_ts"],
        "iterations": max(1, iterations),
        "git_commit_sha": "",
    }


def embed_text(text: str) -> list[float]:
    """Get OpenAI embedding for text."""
    client = openai.OpenAI()
    resp = client.embeddings.create(input=text[:8000], model=EMBED_MODEL)
    return resp.data[0].embedding


def get_or_create_table(db, schema):
    """Open or create the atoms table."""
    if TABLE_NAME in db.table_names():
        return db.open_table(TABLE_NAME)
    return db.create_table(TABLE_NAME, schema=schema)


ATOM_SCHEMA = pa.schema([
    pa.field("atom_id", pa.string()),
    pa.field("created_ts", pa.string()),
    pa.field("task_summary", pa.string()),
    pa.field("task_embedding", pa.list_(pa.float32(), EMBED_DIM)),
    pa.field("agent_chain", pa.string()),
    pa.field("tool_sequence_json", pa.string()),
    pa.field("approved", pa.bool_()),
    pa.field("premium_reqs_used", pa.int32()),
    pa.field("wall_time_seconds", pa.int32()),
    pa.field("iterations", pa.int32()),
    pa.field("git_commit_sha", pa.string()),
    pa.field("tags", pa.string()),
    pa.field("lessons", pa.string()),
])


def store_atom(atom: dict) -> str:
    """Write atom to lancedb. Returns atom_id."""
    os.makedirs(LANCEDB_PATH, exist_ok=True)
    db = lancedb.connect(LANCEDB_PATH)
    tbl = get_or_create_table(db, ATOM_SCHEMA)
    tbl.add([atom])
    return atom["atom_id"]


def auto_tag(task_summary: str) -> str:
    """Cheap keyword-based tagger."""
    s = task_summary.lower()
    tags = set()
    for kw, tag in [
        ("typo", "typo"), ("readme", "readme"), ("test", "test"),
        ("bug", "bugfix"), ("docstring", "docs"), ("type hint", "type-hints"),
        ("aegis", "aegis"), ("audit", "audit"), ("memory", "memory"),
        ("trading", "trading"), ("ember", "game"), ("rpg", "game"),
        ("python", "python"), ("typescript", "typescript"), ("javascript", "javascript"),
        ("crypto", "crypto"), ("agent", "agent"), ("plugin", "plugin"),
    ]:
        if kw in s:
            tags.add(tag)
    return ",".join(sorted(tags))


def make_atom_from_session(session_id_or_file: str, force_approved: bool = False,
                            premium_reqs: int = 0, lessons: str = "") -> dict:
    if os.path.exists(session_id_or_file) and session_id_or_file.endswith(".jsonl"):
        path = session_id_or_file
    else:
        path = find_session_file(session_id_or_file)
        if not path:
            raise FileNotFoundError(f"no session file found for id={session_id_or_file}")

    parsed = parse_session(path)
    outcome = detect_outcome(parsed)
    if force_approved:
        outcome["approved"] = True
    outcome["premium_reqs_used"] = premium_reqs

    embedding = embed_text(parsed["task_summary"])

    return {
        "atom_id": str(uuid.uuid4()),
        "created_ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "task_summary": parsed["task_summary"],
        "task_embedding": embedding,
        "agent_chain": ",".join(parsed["agent_chain"]),
        "tool_sequence_json": json.dumps(parsed["tool_sequence"][:30]),
        "approved": outcome["approved"],
        "premium_reqs_used": outcome["premium_reqs_used"],
        "wall_time_seconds": outcome["wall_time_seconds"],
        "iterations": outcome["iterations"],
        "git_commit_sha": outcome["git_commit_sha"],
        "tags": auto_tag(parsed["task_summary"]),
        "lessons": lessons,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_id", nargs="?", help="Session UUID")
    parser.add_argument("--from-file", help="Path to session jsonl directly")
    parser.add_argument("--approved", action="store_true",
                        help="Mark this atom as approved (Inspector verdict)")
    parser.add_argument("--premium-reqs", type=int, default=0)
    parser.add_argument("--lessons", default="")
    args = parser.parse_args()

    load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        print("ERROR: OPENAI_API_KEY not set (looked in ~/.openclaw/.env "
              "and openclaw.json)", file=sys.stderr)
        sys.exit(2)

    target = args.from_file or args.session_id
    if not target:
        parser.print_help()
        sys.exit(1)

    atom = make_atom_from_session(target,
                                  force_approved=args.approved,
                                  premium_reqs=args.premium_reqs,
                                  lessons=args.lessons)
    aid = store_atom(atom)
    print(f"atom {aid} stored")
    print(f"  task_summary: {atom['task_summary'][:80]}")
    print(f"  agent_chain: {atom['agent_chain']}")
    print(f"  approved: {atom['approved']}")
    print(f"  tags: {atom['tags']}")


if __name__ == "__main__":
    main()
