// SGA-MCTS Atom Retrieval — canonical OpenClaw plugin
//
// Two responsibilities:
//   1. Subscribe to agent_end → auto-extract atom from Inspector-APPROVED sessions
//   2. Register `retrieve_atoms` tool so Captain can query the atom store
//      natively at plan time (no manual subprocess invocation).
//
// Both paths call out to ~/.openclaw/sga_mcts/.venv/bin/python and the
// existing atom_extractor.py / atom_retriever.py scripts.

import { definePluginEntry } from "openclaw/plugin-sdk/plugin-entry";
import { spawn } from "node:child_process";

// Plain JSON Schema (no typebox dependency — dependency resolution outside
// the openclaw monorepo is fragile).
const RETRIEVE_PARAMS_SCHEMA = {
  type: "object",
  properties: {
    task_summary: {
      type: "string",
      description: "One-line description of the task to plan",
      minLength: 5,
      maxLength: 500,
    },
    top_k: {
      type: "integer",
      minimum: 1,
      maximum: 10,
      default: 3,
    },
    sim_floor: {
      type: "number",
      minimum: 0,
      maximum: 1,
      default: 0.4,
    },
  },
  required: ["task_summary"],
  additionalProperties: false,
};

const PYTHON = "/home/msbel/.openclaw/sga_mcts/.venv/bin/python";
const EXTRACTOR = "/home/msbel/.openclaw/sga_mcts/atom_extractor.py";
const RETRIEVER = "/home/msbel/.openclaw/sga_mcts/atom_retriever.py";

function runPython(scriptPath, args, opts = {}) {
  return new Promise((resolve) => {
    const out = { stdout: "", stderr: "", code: -1 };
    try {
      const proc = spawn(PYTHON, [scriptPath, ...args], {
        env: { ...process.env, ...(opts.env || {}) },
        stdio: ["ignore", "pipe", "pipe"],
        timeout: opts.timeoutMs || 60000,
      });
      proc.stdout.on("data", (b) => { out.stdout += b.toString(); });
      proc.stderr.on("data", (b) => { out.stderr += b.toString(); });
      proc.on("error", () => resolve(out));
      proc.on("close", (code) => { out.code = code ?? -1; resolve(out); });
    } catch {
      resolve(out);
    }
  });
}

function isApprovedSession(event) {
  // Heuristic: an approved session has a final message containing
  // "APPROVED" verdict (Inspector convention) OR the event explicitly says so.
  const verdict = event?.outcome?.verdict || event?.verdict || "";
  if (typeof verdict === "string" && verdict.toUpperCase() === "APPROVED") {
    return true;
  }
  const summary = event?.outcome?.summary || event?.summary || "";
  if (typeof summary === "string" && /\bAPPROVED\b/.test(summary)) {
    return true;
  }
  return false;
}

export default definePluginEntry({
  id: "sga-mcts-atoms",
  name: "SGA-MCTS Atom Retrieval",
  description: "Atom store for plan-time retrieval (Phase 3 #3)",

  register(api, ctx) {
    const cfg = ctx?.config || {};
    const autoExtract = cfg.autoExtractOnAgentEnd !== false;

    // 1. agent_end → auto-extract atom on success
    if (autoExtract && api.on) {
      api.on("agent_end", async (event) => {
        try {
          if (!isApprovedSession(event)) return;
          const sid = event?.sessionId || event?.runId;
          if (!sid) return;
          const premium = event?.usage?.premiumRequests || 0;
          const lessons = event?.outcome?.lessons || "";
          await runPython(cfg.extractorScript || EXTRACTOR, [
            sid,
            "--approved",
            "--premium-reqs", String(premium),
            ...(lessons ? ["--lessons", lessons.slice(0, 200)] : []),
          ]);
        } catch {
          /* fail-soft */
        }
      });
    }

    // 2. retrieve_atoms tool — Captain calls this at plan time
    if (api.registerTool) {
      api.registerTool({
        name: "retrieve_atoms",
        description:
          "Search the atom store for past Inspector-APPROVED tool-use sequences " +
          "matching this task. Returns top-k matches with cosine similarity. " +
          "Captain should call this BEFORE decomposing any non-trivial task. " +
          "If a result has cosine >= 0.85, strongly consider adapting that proven approach.",
        parameters: RETRIEVE_PARAMS_SCHEMA,
        async execute(_id, params) {
          const args = [params.task_summary];
          if (params.top_k) args.push("--top", String(params.top_k));
          if (params.sim_floor) args.push("--sim-floor", String(params.sim_floor));
          const r = await runPython(cfg.retrieverScript || RETRIEVER, args, {
            timeoutMs: 30000,
          });
          if (r.code !== 0 && r.code !== 1) {
            return {
              content: [{
                type: "text",
                text: `atom retrieval failed (exit ${r.code}): ${r.stderr.slice(0, 200)}`,
              }],
              isError: true,
            };
          }
          // exit 1 = "no atoms" (informational, not error)
          const text = r.stdout.trim() || "(no output)";
          return { content: [{ type: "text", text }] };
        },
      });
    }
  },
});
