#!/usr/bin/env python3
"""Digest Qwen Code session transcripts into redacted, compact retro evidence.

Transcripts are large (a two-day run is tens of megabytes) and ~94% of their
lines are `ui_telemetry` records, so reading them directly is not an option.
This tool turns one session, with its delegated subagent transcripts, into
the handful of numbers and quotations a retrospective actually argues from.
Secrets are redacted from every output.

Usage
  retro_digest.py locate [--project PATH]             list candidate session transcripts
  retro_digest.py stats TRANSCRIPT                    call mix, failures, user messages
  retro_digest.py briefs TRANSCRIPT                   delegation prompts and their fields
  retro_digest.py subagents PARENT_ID [--dir DIR]     per-subagent cost and failed commands
  retro_digest.py grep TRANSCRIPT PATTERN             redacted fragments around an incident

Default transcript root: ~/.qwen/projects/<cwd-slug>/chats
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import re
import sys
from datetime import datetime

# A key block goes whole. Replacing only the BEGIN marker would leave the base64 payload, which is the
# secret, and a truncated record with no END marker consumes to the end of the text instead of escaping.
PEM = re.compile(
    r"-----BEGIN [A-Z ]*KEY( BLOCK)?-----(?:.|\n)*?(-----END [A-Z ]*KEY( BLOCK)?-----|\Z)"
)
SECRET = re.compile(
    r"(AIza[0-9A-Za-z_-]{8,}|sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|[A-Za-z0-9_-]{28,}\.ey[A-Za-z0-9_-]{10,})"
)


def redact(text: str) -> str:
    """Strip anything shaped like a credential before it reaches stdout."""
    return SECRET.sub("[REDACTED]", PEM.sub("[REDACTED]", text or ""))


def command_word(cmd: str) -> str:
    """The program a shell command runs, never an inline assignment.

    A leading `NAME=value` token is not a command name, and its value is exactly the kind of text a
    transcript must not repeat, so the summary skips assignments and counts the program they wrap.
    """
    words = cmd.split()
    for word in words:
        if "=" not in word:
            return redact(word)
    return "env" if words else "?"


def records(path: str):
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("subtype") == "ui_telemetry":
                continue
            yield rec


def calls(rec) -> list[tuple[str, dict, str]]:
    """Every tool call in a record, with the id its result answers to, unwrapping deferred tools.

    The id is what makes a failure attributable. A result arrives on a record of its own naming no tool, so
    dropping it here leaves the caller with nothing to match, and every failure prints as one anonymous
    bucket instead of the mix a retrospective is for.
    """
    if rec.get("type") != "assistant":
        return []
    out = []
    for part in rec.get("message", {}).get("parts", []):
        fc = part.get("functionCall") or {}
        args = fc.get("args") or {}
        if fc.get("name") == "tool_call":
            out.append((args.get("name", "?"), args.get("arguments") or {}, fc.get("id") or ""))
        elif fc.get("name"):
            out.append((fc["name"], args, fc.get("id") or ""))
    return out


def visible(rec) -> str:
    """What a tool result showed the model, which is not what it showed the client.

    A result carries two bodies. `resultDisplay` is the client's rendering, and for an edit that is the whole
    file diff of a large file: measured on one session, 290 edits put 5.14 MB of display text in the record
    and 0.05 MB in front of the model. Ranking the display therefore names the transcript's heaviest lines
    as if they were the run's heaviest costs, so both are counted and each table says which one it is.
    """
    message = rec.get("message")
    parts = message.get("parts") if isinstance(message, dict) else None
    chunks = []
    for part in parts or []:
        response = part.get("functionResponse") if isinstance(part, dict) else None
        if isinstance(response, dict):
            chunks.append(json.dumps(response.get("response", ""), ensure_ascii=False))
    return "\n".join(chunks)


def measure(value) -> int:
    """Encoded bytes of a result body, which is what the record holds and what the model was shown.

    `len` on a str counts code points, so a payload of non-ASCII text would rank below half the ASCII text
    weighing the same on disk, and the totals would understate it. Both sides are serialized the same way here
    for the same reason: escaping non-ASCII text turns one character into six and measures a policy rather
    than a size.
    """
    text = value if isinstance(value, str) else json.dumps(value if value is not None else "",
                                                           ensure_ascii=False)
    return len(text.encode("utf-8"))


def minutes(start: str, end: str) -> float:
    try:
        a = datetime.fromisoformat(start.replace("Z", "+00:00"))
        b = datetime.fromisoformat(end.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return float("nan")
    return (b - a).total_seconds() / 60


def project_root(explicit: str | None) -> str:
    if explicit:
        return os.path.abspath(explicit)
    return os.getcwd()


def slug(root: str) -> str:
    return "-" + root.strip("/").replace("/", "-")


def transcript_dir(root: str) -> str:
    return os.path.expanduser(f"~/.qwen/projects/{slug(root)}")


def cmd_locate(args) -> int:
    base = transcript_dir(project_root(args.project))
    chats = sorted(glob.glob(os.path.join(base, "chats", "*.jsonl")), key=os.path.getmtime)
    print(f"project dir: {base}")
    for path in chats:
        size = os.path.getsize(path) / 1e6
        stamp = datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="minutes")
        head = next(records(path), None)
        first = head.get("timestamp", "?") if head else "?"
        cmd = ""
        for rec in records(path):
            if rec.get("subtype") == "slash_command":
                cmd = rec.get("systemPayload", {}).get("rawCommand", "")
                break
        print(f"{size:7.1f} MB  {stamp}  starts {first}  {os.path.basename(path)[:8]}  {redact(cmd)[:60]}")
    return 0


def cmd_stats(args) -> int:
    counts: collections.Counter = collections.Counter()
    fails: collections.Counter = collections.Counter()
    shells: collections.Counter = collections.Counter()
    exits: collections.Counter = collections.Counter()
    shown: collections.Counter = collections.Counter()
    stored: collections.Counter = collections.Counter()
    results = 0
    untraced = 0
    biggest: list[tuple[int, str]] = []
    users: list[tuple[str, str]] = []
    pending: dict[str, str] = {}
    turns = 0
    for rec in records(args.transcript):
        for name, call_args, call_id in calls(rec):
            if rec.get("type") == "assistant":
                counts[name] += 1
                pending[call_id or name] = name
                if name == "run_shell_command":
                    cmd = str(call_args.get("command", "")).strip()
                    shells[command_word(cmd)] += 1
        if rec.get("type") == "assistant":
            turns += 1
        elif rec.get("type") == "tool_result":
            tr = rec.get("toolCallResult", {})
            # A result carries its call's id, and that id is the only thing tying it to a tool. Measured on
            # a live 86 MB session: every result, the errored ones included, had a callId answering to a call
            # in the same file. A name on the result is the fallback for a build that writes one, and a
            # result neither ties nor names is counted and reported below rather than folded into the mix.
            call_id = tr.get("callId") or ""
            name = pending.get(call_id) or tr.get("name")
            if name is None:
                name = "unresolved"
                untraced += 1
            disp = tr.get("resultDisplay")
            shown_bytes = measure(visible(rec))
            stored_bytes = measure(disp)
            shown[name] += shown_bytes
            stored[name] += stored_bytes
            biggest.append((shown_bytes, name))
            results += 1
            if tr.get("status") not in ("success", None):
                fails[name] += 1
                if isinstance(disp, dict):
                    body = disp.get("response") or disp
                    code = body.get("exitCode")
                    if isinstance(code, int) and code:
                        exits[code] += 1
        elif rec.get("type") == "user" and rec.get("provenance") == "real_user":
            text = "".join(p.get("text", "") for p in rec.get("message", {}).get("parts", []) if isinstance(p, dict))
            if text.strip():
                users.append((rec.get("timestamp", "?"), redact(text.strip().replace("\n", " "))))
    print(f"assistant turns: {turns}   tool calls: {sum(counts.values())}   real user messages: {len(users)}")
    print(f"tool results: {results}   failures: {sum(fails.values())}")
    if fails:
        print(f"  failures by tool: {dict(fails.most_common())}")
    if exits:
        print(f"  shell exit codes among them: {dict(exits.most_common())}")
    if untraced:
        # Naming the blind spot is the point: an anonymous bucket in the table above reads as a tool nobody
        # called, and a report that cannot attribute a failure has to say so instead of going quiet about it.
        print(f"  {untraced} of {results} results name no tool: their callId matches no call in this file, so "
              f"the failures above are a floor and not the run")
    elif results:
        print("  every result traces to a call in this file")
    print("\ncall mix (count, failures)")
    for name, n in counts.most_common():
        print(f"  {n:5d}  {name}{'  failures=' + str(fails[name]) if fails.get(name) else ''}")
    print("\nshell first tokens")
    for name, n in shells.most_common(15):
        print(f"  {n:5d}  {name}")
    print(f"\nbytes per tool: {sum(shown.values())/1e6:.2f} MB shown to the model, "
          f"{sum(stored.values())/1e6:.2f} MB held in the record")
    for name, n in shown.most_common(12):
        print(f"  {name:20s} {n/1e6:7.2f} MB shown   {stored[name]/1e6:7.2f} MB held")
    print("\nlargest tool results (bytes shown to the model)")
    for size, name in sorted(biggest, reverse=True)[:10]:
        print(f"  {size:9d}  {name}")
    print("\nreal user messages")
    for stamp, text in users:
        print(f"  {stamp}  {text[:170]}")
    return 0


def cmd_briefs(args) -> int:
    total = 0
    for rec in records(args.transcript):
        for name, call_args, _ in calls(rec):
            if name not in ("agent", "task"):
                continue
            total += 1
            prompt = redact(str(call_args.get("prompt", "")))
            print(f"\n--- {total}. {rec.get('timestamp')} type={call_args.get('subagent_type', '?')} "
                  f"working_dir={'yes' if call_args.get('working_dir') else 'no'} len={len(prompt)}")
            print(f"    {redact(str(call_args.get('description', '')))[:160]}")
            limit = args.full and len(prompt) or args.max_chars
            print("    " + prompt[:limit].replace("\n", "\n    "))
    print(f"\ntotal delegations: {total}")
    return 0


def transcripts_in(folder: str, parent: str) -> list[str]:
    """The transcripts a folder holds for that session, or every one of them with no session named."""
    return sorted(glob.glob(os.path.join(folder, f"*{parent}*" if parent else "*", "*.jsonl")))


def pick_store(base: str, parent: str, others: list[str]) -> str:
    """`base` when it holds this session, else the first of `others` that does.

    Whether the folder holds anything is a different question from whether it holds this session, and
    answering it instead reports no transcripts for a run that delegated: a session id is unique across
    stores, so the search has to be for the id.
    """
    if parent and not transcripts_in(base, parent):
        for other in others:
            if transcripts_in(other, parent):
                return other
    return base


def cmd_subagents(args) -> int:
    base = args.dir or os.path.expanduser(f"~/.qwen/projects/{slug(project_root(args.project))}/subagents")
    # Every other command takes a transcript path, so this one usually runs from wherever the retro skill
    # lives rather than from the project: with no --dir, let a store that actually holds the session answer.
    others = [] if args.dir else sorted(glob.glob(os.path.expanduser("~/.qwen/projects/*/subagents")))
    base = pick_store(base, args.parent, others)
    files = transcripts_in(base, args.parent)
    rows = []
    for path in files:
        counts: collections.Counter = collections.Counter()
        shells: collections.Counter = collections.Counter()
        errors: list[str] = []
        stamps: list[str] = []
        for rec in records(path):
            stamps.append(rec.get("timestamp", ""))
            for name, call_args, _ in calls(rec):
                counts[name] += 1
                if name == "run_shell_command":
                    cmd = str(call_args.get("command", "")).strip()
                    shells[command_word(cmd)] += 1
                    for pat in args.watch or []:
                        if re.search(pat, cmd):
                            errors.append(f"{pat} -> {redact(cmd)[:150]}")
        span = [s for s in stamps if s]
        rows.append((min(span) if span else "?", max(span) if span else "?",
                     sum(counts.values()), counts.most_common(4), shells.most_common(4), errors))
    print(f"subagent transcripts: {len(rows)}  store: {base}")
    total_min = total_calls = 0.0
    for start, end, n, mix, shells, errors in sorted(rows):
        dur = minutes(start, end)
        total_min += dur or 0
        total_calls += n
        print(f"\n{start}  {dur:6.1f}min  calls={n}")
        print(f"  mix: {mix}")
        if shells:
            print(f"  shell: {shells}")
        for line in errors[:args.max_errors]:
            print(f"  WATCH {line}")
    print(f"\ntotals: {total_min/60:.1f} agent-hours, {int(total_calls)} subagent calls")
    return 0


def cmd_grep(args) -> int:
    pat = re.compile(args.pattern, re.I)
    hits = 0
    for rec in records(args.transcript):
        chunks: list[str] = []
        for name, call_args, _ in calls(rec):
            if name == "run_shell_command":
                chunks.append("CMD: " + str(call_args.get("command", "")))
        for part in rec.get("message", {}).get("parts", []) if isinstance(rec.get("message"), dict) else []:
            if part.get("text"):
                chunks.append("TEXT: " + part["text"])
        tr = rec.get("toolCallResult") or {}
        display = tr.get("resultDisplay")
        if isinstance(display, str):
            chunks.append("RESULT: " + display)
        elif display is not None:
            # Most results are structured rather than text. In this session's own transcript, 293 of 400
            # sampled results were dicts (output, exitCode, directory, fileDiff) and only 107 were strings,
            # so reading the string case alone skipped the bulk of what a retrospective goes looking for.
            chunks.append("RESULT: " + json.dumps(display, ensure_ascii=False))
        for field in ("error", "errorType", "status", "executionStatus", "artifacts"):
            value = tr.get(field)
            if value in (None, "", {}, []):
                continue
            chunks.append(f"RESULT_{field}: " + (value if isinstance(value, str)
                                                 else json.dumps(value, ensure_ascii=False)))
        for chunk in chunks:
            # Redaction runs on the whole chunk before any window is cut from it. A block pattern needs the
            # BEGIN marker to recognise a key, so a match deep inside one would otherwise print the body the
            # marker belongs to. Nothing else is cut first: bounding the text before the search would drop an
            # incident in a long record and print "0 hits" as if the transcript were clean, which is the same
            # wrong answer as a green gate whose last step never ran. Output stays bounded by the window size
            # and --max-hits. A secret the pattern itself was meant to match is therefore never echoed.
            chunk = redact(chunk)
            for m in pat.finditer(chunk):
                seg = chunk[max(0, m.start() - 200): m.start() + 300].replace("\n", " ")
                print(f"{rec.get('timestamp')} {chunk.split(':')[0]}: ...{seg}...")
                hits += 1
                if hits >= args.max_hits:
                    return 0
    print(f"({hits} hits)")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("locate", help="list candidate session transcripts")
    p.add_argument("--project", help="project root (default: cwd)")
    p.set_defaults(func=cmd_locate)

    p = sub.add_parser("stats", help="call mix, failures, user messages")
    p.add_argument("transcript")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("briefs", help="delegation prompts")
    p.add_argument("transcript")
    p.add_argument("--max-chars", type=int, default=1200)
    p.add_argument("--full", action="store_true")
    p.set_defaults(func=cmd_briefs)

    p = sub.add_parser("subagents", help="per-subagent cost and watched commands")
    p.add_argument("parent", nargs="?", help="parent session id (basename prefix)")
    p.add_argument("--dir", help="subagents root override")
    p.add_argument("--project", help="project root for the default subagents dir")
    p.add_argument("--watch", action="append", default=[], help="regex; repeatable")
    p.add_argument("--max-errors", type=int, default=5)
    p.set_defaults(func=cmd_subagents)

    p = sub.add_parser("grep", help="redacted fragments matching a pattern")
    p.add_argument("transcript")
    p.add_argument("pattern")
    p.add_argument("--max-hits", type=int, default=40)
    p.set_defaults(func=cmd_grep)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
