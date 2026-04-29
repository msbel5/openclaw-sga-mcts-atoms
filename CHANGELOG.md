# Changelog

## 1.0.0 — 2026-04-29

Initial release.

- `index.js`: ESM plugin using `definePluginEntry` from `openclaw/plugin-sdk/plugin-entry`.
- Subscribes to `agent_end` for auto-extraction of Inspector-approved sessions.
- Registers `retrieve_atoms` MCP tool for plan-time queries.
- Spawns `~/.openclaw/sga_mcts/atom_extractor.py` and `atom_retriever.py`
  (Python + lancedb + openai) for the heavy lifting.
- Atom store at `~/.openclaw/lancedb/atoms.lance/`.
- Embeddings via OpenAI `text-embedding-3-small` (1536-dim).
- Companion `tests/seed_three.py` for cold-start (3 generic atoms).
- Tested against OpenClaw 2026.4.26 on Raspberry Pi 5 (arm64).
- Works with claude-mem + memory-wiki + memory-lancedb stack as
  plan-time retrieval layer.

### Known limitations (v1)

- Pure top-k cosine retrieval, not the full MCTS tree search from the
  paper. v2 adds search.
- Auto-extract uses heuristic (looks for "APPROVED" in outcome.summary).
  Requires Inspector to use the literal verdict format.
- Requires `--dangerously-force-unsafe-install` due to `child_process` use.
- OpenAI key required for embeddings (sourced from `~/.openclaw/.env`).
- Manual setup of Python venv + scripts.

### Planned (v1.1)

- Bundled embedder (e.g. local `intfloat/e5-small-v2` via Ollama) for
  zero-API-call embedding option.
- Atom expiry (90-day staleness check).
- Negative atoms (REJECTED runs as "what NOT to do" priors).
- Cross-project atom sharing.

### Planned (v2)

- Full MCTS tree search with progressive widening (the paper's algorithm).
- Hierarchical atom store (per project, per task category).
- Atom composition (chain multiple atoms for a multi-step task).
