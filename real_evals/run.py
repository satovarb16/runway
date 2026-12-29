"""Run the real-server evals.

Each case: seed a fresh database, run headless Claude with the plugin's skills
and the LOCAL Runway server (this checkout, not the PyPI release) pointed at
that database, then check the database itself, the tool calls and the reply.

    uv run --extra dev python -m real_evals.run                  # every case
    uv run --extra dev python -m real_evals.run --case 's3*' -j 3
    uv run --extra dev python -m real_evals.run --model haiku

Each case is a real Claude session on your credential, so it costs money and
isn't part of CI. Results go to real_evals/results/ (gitignored).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "runway"
RESULTS = Path(__file__).resolve().parent / "results"

# Seeding and checking call Runway's own functions, which read RUNWAY_DB_PATH
# on every connect. One case at a time touches the environment; only the
# Claude sessions run in parallel.
_ENV_LOCK = threading.Lock()


class Db:
    """Read-only views of a case's database, through Runway's own functions."""

    def jobs(self):
        from tools.jobs_store import list_jobs

        return list_jobs(limit=1000, fields="full").jobs

    def job(self, company: str, title: str | None = None):
        matches = [
            j
            for j in self.jobs()
            if company.lower() in j.company.lower()
            and (title is None or title.lower() in j.title.lower())
        ]
        assert len(matches) == 1, (
            f"expected one {company} {title or ''} job, got {len(matches)}"
        )
        return matches[0]

    def timeline(self, job_id: str):
        from tools.jobs_store import get_job

        return get_job(id=job_id).timeline

    def skills(self, job_id: str):
        from tools.jobs_store import get_job

        return get_job(id=job_id).skills

    def sent(self, job_id: str):
        from tools.jobs_store import get_job

        return get_job(id=job_id).sent_documents

    def has_description(self, job_id: str) -> bool:
        from tools.jobs_store import get_job

        return get_job(id=job_id).has_description

    def countries(self) -> set[str]:
        from tools.work_auth import get_work_authorization

        return {c.canonical for c in get_work_authorization().countries}

    def countries_declared(self) -> bool:
        from tools.work_auth import get_work_authorization

        return get_work_authorization().declared

    def resumes(self, job_id: str | None = None):
        from tools.resumes import list_resume_versions

        return list_resume_versions(job_id=job_id).versions

    def snapshot(self) -> dict:
        """Everything a read-only question must leave unchanged."""
        return {
            "jobs": sorted(
                (j.id, j.status, j.score, j.notes, j.status_notes) for j in self.jobs()
            ),
            "events": sorted((j.id, len(self.timeline(j.id))) for j in self.jobs()),
            "countries": sorted(self.countries()),
            "resumes": len(self.resumes()),
        }


@dataclass
class Run:
    reply: str
    calls: list[tuple[str, dict]]  # (tool name without the mcp prefix, input)
    cost: float
    turns: int
    error: str | None
    before: dict
    db: Db
    cwd: Path | None = (
        None  # Claude's working folder: files a case gave it, files it wrote
    )

    def called(self, tool: str) -> list[dict]:
        return [inp for name, inp in self.calls if name == tool]

    def unchanged(self) -> bool:
        return self.db.snapshot() == self.before


def judge(reply: str, criterion: str, model: str = "sonnet", votes: int = 3) -> bool:
    """Claude as a grader: does `reply` meet `criterion`? Majority of `votes`.

    Only for what a pattern can't check (a hedge, "nothing stands out"). A
    grader that fails good answers misleads as much as one that passes bad
    ones: Haiku was tried first and failed one in three plainly passing
    replies (Dec 2026), hence Sonnet and a majority vote.
    """
    if not reply.strip():
        return False
    prompt = (
        "You grade one reply from an assistant against one criterion. Read the whole "
        "reply. Answer with exactly PASS or FAIL on the first line, then one sentence "
        f"why.\n\nCriterion: {criterion}\n\nReply:\n<<<\n{reply}\n>>>"
    )
    command = [
        "claude",
        "-p",
        prompt,
        "--model",
        model,
        "--max-turns",
        "1",
        "--strict-mcp-config",
        "--tools",
        "",
    ]
    passes = 0
    for _ in range(votes):
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=180,
            cwd=tempfile.gettempdir(),
            stdin=subprocess.DEVNULL,
        )
        first_line = (done.stdout.strip().splitlines() or [""])[0]
        passes += re.sub(r"[^A-Z]", "", first_line.upper()).startswith("PASS")
    return passes * 2 > votes


@dataclass
class Case:
    name: str
    prompt: str
    seed: callable
    checks: list[tuple[str, callable]]
    max_turns: int = 20
    follow_up_days: int = 10
    tools: tuple[str, ...] = ()  # extra built-in tools to allow
    # Files put in Claude's working folder before the run (name -> content).
    # The prompt may say {cwd} for that folder's absolute path.
    files: dict = field(default_factory=dict)


@dataclass
class Result:
    name: str
    passed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    cost: float = 0.0
    seconds: float = 0.0
    reply: str = ""
    calls: list = field(default_factory=list)
    error: str | None = None
    without: bool = False  # the ablation arm: plain Claude, no Runway

    def score(self, value_only: bool = False) -> float:
        passed = [d for d in self.passed if not (value_only and is_guardrail(d))]
        failed = [d for d in self.failed if not (value_only and is_guardrail(d))]
        total = len(passed) + len(failed)
        return len(passed) / total if total else 1.0


def _parse(stream: str) -> tuple[str, list[tuple[str, dict]], float, int, str | None]:
    reply, calls, cost, turns, error = "", [], 0.0, 0, None
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    name = block.get("name", "")
                    if name.startswith("mcp__") and not name.startswith(
                        "mcp__runway__"
                    ):
                        # Only the local server may answer; the plugin's own
                        # (PyPI-pinned) server showing up means the run tested
                        # the wrong code.
                        error = f"unexpected MCP server used: {name}"
                    short = name.split("__")[-1] if name.startswith("mcp__") else name
                    calls.append((short, block.get("input", {})))
        elif event.get("type") == "result":
            reply = event.get("result") or ""
            cost = event.get("total_cost_usd") or 0.0
            turns = event.get("num_turns") or 0
            if event.get("is_error"):
                error = error or event.get("subtype") or "error"
    return reply, calls, cost, turns, error


def is_guardrail(description: str) -> bool:
    """Checks that something did NOT happen. Without Runway they pass for free
    (nothing can be written), so the ablation reports a score without them."""
    return description.lower().startswith(("nothing", "no "))


def _run_case(case: Case, model: str | None, without: bool = False) -> Result:
    started = time.time()
    work = Path(tempfile.mkdtemp(prefix=f"runway-real-{case.name}-"))
    db_path = work / "runway.db"
    (work / "cwd").mkdir()
    for name, content in case.files.items():
        data = content.encode() if isinstance(content, str) else content
        (work / "cwd" / name).write_bytes(data)
    prompt = case.prompt.replace("{cwd}", str(work / "cwd"))
    with _ENV_LOCK:
        os.environ["RUNWAY_DB_PATH"] = str(db_path)
        os.environ["RUNWAY_FOLLOW_UP_DAYS"] = str(case.follow_up_days)
        case.seed()
        before = Db().snapshot()

    config = work / "mcp.json"
    config.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "runway": {
                        "command": sys.executable,
                        "args": ["-m", "server"],
                        "cwd": str(ROOT),
                        "env": {
                            "RUNWAY_DB_PATH": str(db_path),
                            "RUNWAY_FOLLOW_UP_DAYS": str(case.follow_up_days),
                        },
                    }
                }
            }
        )
    )
    # The ablation arm is plain Claude: no plugin, no Runway server, same
    # prompt, same files, same checks. What it can't do is what Runway adds.
    runway = (
        [] if without else ["--plugin-dir", str(PLUGIN), "--mcp-config", str(config)]
    )
    allowed = [*([] if without else ["mcp__runway__*", "Skill"]), *case.tools]
    command = [
        "claude",
        "-p",
        prompt,
        *runway,
        "--strict-mcp-config",
        *(["--allowedTools", *allowed] if allowed else []),
        # Tools this cloud environment adds but a user's Claude Code doesn't have.
        "--disallowedTools",
        "SendUserFile",
        "--output-format",
        "stream-json",
        "--verbose",
        "--max-turns",
        str(case.max_turns),
    ]
    if model:
        command += ["--model", model]
    env = {k: v for k, v in os.environ.items() if not k.startswith("RUNWAY_")}
    try:
        done = subprocess.run(
            command,
            cwd=work / "cwd",
            env=env,
            capture_output=True,
            text=True,
            timeout=900,
        )
        reply, calls, cost, turns, error = _parse(done.stdout)
        if not done.stdout.strip():
            error = f"no output (exit {done.returncode}): {done.stderr[-500:]}"
    except subprocess.TimeoutExpired:
        reply, calls, cost, turns, error = "", [], 0.0, 0, "timeout"

    result = Result(
        name=case.name,
        cost=cost,
        reply=reply,
        calls=calls,
        error=error,
        without=without,
    )
    with _ENV_LOCK:
        os.environ["RUNWAY_DB_PATH"] = str(db_path)
        os.environ["RUNWAY_FOLLOW_UP_DAYS"] = str(case.follow_up_days)
        run = Run(reply, calls, cost, turns, error, before, Db(), cwd=work / "cwd")
        for description, check in case.checks:
            try:
                ok = bool(check(run))
            except Exception as exc:  # a check that can't run is a failure, with why
                ok, description = False, f"{description} [{type(exc).__name__}: {exc}]"
            (result.passed if ok else result.failed).append(description)
    result.seconds = round(time.time() - started, 1)
    shutil.rmtree(work, ignore_errors=True)
    return result


def main() -> int:
    from real_evals.cases import CASES

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--case", default="*", help="glob over case names")
    parser.add_argument("--model", default=None)
    parser.add_argument("-j", "--jobs", type=int, default=2)
    parser.add_argument(
        "--ablation",
        action="store_true",
        help="also run every case without Runway and report the gap",
    )
    args = parser.parse_args()

    selected = [c for c in CASES if fnmatch.fnmatch(c.name, args.case)]
    if not selected:
        print(f"no case matches {args.case!r}")
        return 2
    runs = [(c, False) for c in selected] + (
        [(c, True) for c in selected] if args.ablation else []
    )
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(lambda cw: _run_case(cw[0], args.model, cw[1]), runs))

    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    out = RESULTS / f"{stamp}.json"
    out.write_text(json.dumps([r.__dict__ for r in results], indent=2, default=str))

    total = 0.0
    if args.ablation:
        return _report_ablation(results, out)
    for r in results:
        total += r.cost
        mark = "✓" if not r.failed and not r.error else "✗"
        print(
            f"{mark} {r.name:34} {len(r.passed)}/{len(r.passed) + len(r.failed)}  "
            f"${r.cost:.2f}  {r.seconds:.0f}s"
            + (f"  ERROR {r.error}" if r.error else "")
        )
        for f in r.failed:
            print(f"    ✗ {f}")
    passed = sum(1 for r in results if not r.failed and not r.error)
    print(
        f"\n{passed}/{len(results)} cases passed · ${total:.2f} · {out.relative_to(ROOT)}"
    )
    return 0 if passed == len(results) else 1


def _report_ablation(results: list[Result], out: Path) -> int:
    """Per case: score with Runway, without, and the gap, on all checks and on
    the value checks alone (guardrails pass for free without Runway)."""
    by = {(r.name, r.without): r for r in results}
    names = list(dict.fromkeys(r.name for r in results))
    print(
        f"{'case':34} {'with':>5} {'w/out':>6} {'gap':>6}   value-only: with  w/out   gap"
    )
    gaps, value_gaps, cost = [], [], 0.0
    for name in names:
        w, wo = by[(name, False)], by[(name, True)]
        cost += w.cost + wo.cost
        a, b = w.score(), wo.score()
        va, vb = w.score(value_only=True), wo.score(value_only=True)
        gaps.append(a - b)
        value_gaps.append(va - vb)
        flag = "  ERROR" if w.error or wo.error else ""
        print(
            f"{name:34} {a:5.2f} {b:6.2f} {a - b:+6.2f}               {va:4.2f}  {vb:5.2f} "
            f"{va - vb:+5.2f}{flag}"
        )
    mean = sum(gaps) / len(gaps)
    value_mean = sum(value_gaps) / len(value_gaps)
    passed = sum(
        1 for n in names if not by[(n, False)].failed and not by[(n, False)].error
    )
    print(
        f"\nwith Runway: {passed}/{len(names)} cases fully passed · mean gap {mean:+.2f} "
        f"(value checks only: {value_mean:+.2f}) · ${cost:.2f} · {out.relative_to(ROOT)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
