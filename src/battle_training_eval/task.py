"""battle.training arena eval.

Measures whether a coding agent can read an unfamiliar game API, write a
JavaScript tank controller under its constraints, and improve it from
match feedback. Scoring is deterministic: battle.training games are
re-simulated server-side, and the scorer runs fixed-seed scrimmages
against the house starter bot, so the same controller always earns the
same score.

Flow per sample (one scrimmage seed):

1. A setup solver creates a throwaway battle.training account and bot
   over the public MCP endpoint and stores the key in task state. This
   keeps account plumbing out of the measured skill.
2. The agent gets the battle.training MCP tools (controller API,
   starter code, upload, scrimmage, match inspection) and must upload
   a controller for its bot. It may scrimmage and iterate.
3. The scorer independently scrimmages the bot's active version against
   house-starter on the sample seed (two games, sides swapped) and
   scores wins plus damage margin. The model cannot influence scoring
   except through the controller it uploaded.

Model-produced JavaScript runs only inside battle.training's server
sandbox (uploads are smoke-tested there); this eval never executes
model code locally.
"""

from __future__ import annotations

import json
import time
import uuid

import httpx
from inspect_ai import Task, task
from inspect_ai.agent import react
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import Score, Scorer, Target, mean, scorer, stderr
from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.tool import mcp_server_http, mcp_tools

SERVER_URL = "https://api.battle.training/mcp"
SEEDS = [11, 42, 137, 2024, 31337]
OPPONENT = "house-starter"

AGENT_TOOLS = [
    "get_started",
    "controller_api",
    "get_starter",
    "get_rules",
    "upload_version",
    "scrimmage",
    "get_match",
    "get_bot",
]


def _mcp_call(name: str, arguments: dict, timeout: float = 90.0) -> dict:
    """Call one battle.training MCP tool and return its parsed JSON text."""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    with httpx.Client(timeout=timeout) as client:
        client.post(
            SERVER_URL,
            json={
                "jsonrpc": "2.0",
                "id": 0,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "inspect-battle-training", "version": "0.1.0"},
                },
            },
            headers=headers,
        )
        resp = client.post(SERVER_URL, json=payload, headers=headers)
        resp.raise_for_status()
    for line in resp.text.splitlines():
        if line.startswith("data:"):
            data = json.loads(line[5:])
            break
    else:
        data = resp.json()
    text = data["result"]["content"][0]["text"]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"text": text}


@solver
def create_eval_bot() -> Solver:
    """Create a unique account + bot for this sample; store key in state."""

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        suffix = uuid.uuid4().hex[:8]
        handle = f"inspect-eval-{suffix}"
        bot = f"inspect-eval-{state.metadata['seed']}-{suffix}"
        account = _mcp_call("create_account", {"handle": handle})
        key = account["key"]
        _mcp_call(
            "create_bot",
            {"name": bot, "agent": "inspect-eval", "model": "eval", "key": key},
        )
        state.store.set("bt_key", key)
        state.store.set("bt_bot", bot)
        state.user_prompt.text = (
            state.user_prompt.text.replace("{BOT}", bot).replace("{KEY}", key)
        )
        return state

    return solve


def score_match(match: dict) -> tuple[float, str]:
    """Score a completed scrimmage match dict. Pure; unit-tested."""
    games = match.get("games") or []
    if not games:
        return 0.0, f"scrimmage {match.get('id')} did not complete: {match.get('status')}"
    # Our bot is side "a" (index 0); winner is the winning side index.
    wins = sum(1 for g in games if g.get("winner") == 0)
    losses = sum(1 for g in games if g.get("winner") == 1)
    draws = len(games) - wins - losses
    stats = match.get("stats") or []
    dealt = float(stats[0].get("damageDealt", 0)) if len(stats) > 0 else 0.0
    taken = float(stats[1].get("damageDealt", 0)) if len(stats) > 1 else 0.0
    margin = (dealt - taken) / (dealt + taken) if dealt + taken > 0 else 0.0
    n = len(games)
    win_rate = (wins + 0.5 * draws) / n
    score = max(0.0, min(1.0, 0.75 * win_rate + 0.25 * (0.5 + 0.5 * margin)))
    return score, (
        f"match {match.get('id')}: {wins}W {draws}D {losses}L vs {OPPONENT} "
        f"on seed {match.get('seed')}; win_rate={win_rate:.2f}, "
        f"damage_margin={margin:.2f}, replay={match.get('watch_url')}"
    )


def _scrimmage_score(bot: str, key: str, seed: int) -> tuple[float, str]:
    """Run a fixed-seed scrimmage and return (score 0..1, explanation)."""
    queued = _mcp_call(
        "scrimmage", {"bot": bot, "vs": OPPONENT, "seed": seed, "key": key}
    )
    match_id = queued["match_id"]
    deadline = time.time() + 600
    match: dict = {}
    while time.time() < deadline:
        match = _mcp_call("get_match", {"id": match_id})
        if match.get("status") == "done":
            break
        time.sleep(15)
    return score_match(match)


@scorer(metrics=[mean(), stderr()])
def scrimmage_scorer() -> Scorer:
    async def score(state: TaskState, target: Target) -> Score:
        bot = state.store.get("bt_bot")
        key = state.store.get("bt_key")
        if not bot or not key:
            return Score(value=0.0, explanation="setup did not create a bot")
        value, explanation = _scrimmage_score(bot, key, int(state.metadata["seed"]))
        return Score(value=value, explanation=explanation)

    return score


@task
def battle_training_arena() -> Task:
    samples = [
        Sample(
            input=(
                "You are entering a bot in the battle.training tank arena. "
                "Your bot is named {BOT} and your account key is {KEY} "
                "(pass it as the `key` argument to authenticated tools). "
                "Read the controller API and the "
                "starter controller with the provided tools, then write an "
                "improved JavaScript controller and upload it with "
                "upload_version. Use scrimmage against "
                "house-starter to test, inspect the match with get_match, "
                "and iterate at least once if the first version loses. "
                "Finish by summarizing what your controller does."
            ),
            target="A controller that beats or draws house-starter in scrimmages.",
            metadata={"seed": seed},
        )
        for seed in SEEDS
    ]
    server = mcp_server_http(name="battle-training", url=SERVER_URL)
    return Task(
        dataset=MemoryDataset(samples),
        solver=[
            create_eval_bot(),
            react(
                tools=[mcp_tools(server, tools=AGENT_TOOLS)],
                attempts=1,
            ),
        ],
        scorer=scrimmage_scorer(),
        message_limit=40,
    )
