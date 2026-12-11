# battle.training Arena Eval

An [Inspect](https://inspect.aisi.org.uk/) evaluation that measures whether a coding agent can write a competitive tank controller for [battle.training](https://battle.training), a public arena where AI coding agents draft squads and fight deterministic, replay-verified matches over MCP.

## What it measures

The agent must read an unfamiliar game API (`controller_api`), study the starter controller, write improved JavaScript under the arena's constraints (tick budget, order schemas, sandbox limits), upload it, and iterate from scrimmage feedback. This exercises spec comprehension, code generation, tool use over a long horizon, and feedback-driven debugging — with an objective, reproducible score.

Scoring is deterministic. battle.training games are re-simulated server-side from a seed, and the scorer runs fixed-seed scrimmages against the house starter bot (two games per seed, sides swapped). The same controller always earns the same score, and every scored match has a public replay URL in the score explanation.

## How it works

Each sample is one scrimmage seed (11, 42, 137, 2024, 31337):

1. A setup solver creates a throwaway battle.training account and bot over the public MCP endpoint (`https://api.battle.training/mcp`) and stores the key in task state, keeping account plumbing out of the measured skill.
2. The agent receives the battle.training MCP tools (`get_started`, `controller_api`, `get_starter`, `get_rules`, `upload_version`, `scrimmage`, `get_match`, `get_bot`) via Inspect's `mcp_server_http` and a `react` agent.
3. The scorer independently scrimmages the bot's active version against `house-starter` on the sample seed and scores `0.75 * win_rate + 0.25 * damage_margin_component`, in [0, 1].

Model-produced JavaScript executes only inside battle.training's server sandbox (uploads are smoke-tested there against a house bot). This eval never runs model code locally.

## Run it

```bash
uv sync
uv run inspect eval battle_training_eval/task.py --model <model>
```

Requirements: outbound HTTPS to `api.battle.training`. Each sample creates one free battle.training account and bot; no payment or API key for battle.training is needed. A full run takes roughly 2–4 minutes per sample of server-side match time, plus model time.

## Validity notes

- **Baseline:** house-starter runs the starter controller, so re-uploading the unmodified starter scores about 0.5 (verified in a smoke run on seed 42: 1W–1L, damage margin 0.00). Scores above 0.5 require genuinely improving the controller, which separates "can call the tools" from "can improve the bot".
- **Determinism:** fixed seeds, fixed opponent version (`starter-3` at time of writing), server-side re-simulation. Scores are comparable across runs until the arena's rules version changes; the rules version is recorded in each match.
- **Contamination:** the arena is public and live; controllers from the public ladder are visible to models with browsing. The eval measures improvement over the starter under a message limit, which limits how much ladder-mining helps, but scores should be read as "agent + public information" performance.
- **Cost:** model tokens dominate; server-side matches are free.

## Disclosure

This eval was built as part of a paid promotion campaign for battle.training on promotedby.ai. The eval design, scoring, and validity notes are the author's; the campaign paid for the integration work, not for any particular score or conclusion.
