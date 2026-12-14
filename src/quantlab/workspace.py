"""Export a private offline workspace. Only archived results can be replayed."""

import argparse
import json
import os
import subprocess
from html import escape
from pathlib import Path

from quantlab import study_bridge, study_review, study_review_page, workspace_designer, workspace_index
from quantlab import workspace_examples, workspace_results
from quantlab.codec import digest, json_bytes
from quantlab.history_sources import _read


def _demo(mode):
    if mode == "mixed":
        return workspace_examples.mixed()
    if mode == "complete":
        return [workspace_examples.completed(q) for q in study_bridge.ROUTES]
    return [workspace_examples.example("Q1", "REPLAY_FAILED"),
            workspace_examples.completed("Q2", disagreement=True)]


def _practice_review(cards):
    content = "".join(f"""<article id="{c['question']}"><h2>{c['question']} · {c['status'].replace('_',' ')}</h2>
    <p>{escape(' · '.join(c['issues']) or c['next_step'])}</p>
    <a href="index.html#{c['question']}">Back to {c['question']}</a></article>""" for c in cards)
    css = Path(__file__).with_name("history_dashboard.css").read_text()
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Practice review</title><style>{css} article{{margin:2rem 0}}</style>
    <main><h1>Practice evidence review</h1><p>Synthetic rehearsal · Invented inputs</p>{content}</main></html>"""


def export(home, out, *, bundle=None, events=None, extra_events=(), selections=None, demo=None,
           registry=None, command=None):
    parent = out.parent.resolve(strict=True)
    if (out.exists() or out.is_symlink() or not parent.is_dir() or parent.is_relative_to(home.resolve())
            or any((p / ".git").exists() for p in (parent, *parent.parents))):
        raise ValueError("Choose a new private workspace outside Git and the archive")
    links = {"designer": "designer.html"}
    files = {}
    if demo:
        if any((bundle, events, extra_events, selections, registry, command)):
            raise ValueError("Keep synthetic exercises separate from private inputs")
        cards = _demo(demo)
        files["review.html"] = _practice_review(cards).encode()
    else:
        cards = study_bridge.cards(home, bundle=bundle, events=events, extra_events=extra_events,
                                   selections=selections)
        if bundle is not None:
            raw = _read(bundle / "review.json")
            if digest(raw) != cards[0]["pins"]["review"]:
                raise ValueError("Review changed during export")
            files["review.html"] = study_review_page.render(json.loads(raw), workspace=True).encode()
        if registry:
            links["registry"] = workspace_index.local_href(out / "index.html", registry)
        if command:
            links["command"] = workspace_index.local_href(out / "index.html", command)
            text = _read(command).decode()
            if not bundle or any(f"{key.title()} <code>{value}</code>" not in text
                                 for key, value in cards[0]["pins"].items() if key != "review"):
                raise ValueError("Choose a command center matching the Treasury selection")
    if "review.html" in files:
        links["review"] = "review.html"
    files["designer.html"] = workspace_designer.render(cards[1]).encode()
    for card in cards:
        q = card["question"]
        if "study" in card["pins"]:
            links[q] = q + ".html"
            files[links[q]] = workspace_results.render(card).encode()
            if card["result"] is not None:
                files[q + ".json"] = json_bytes(card["result"])
    files["index.html"] = workspace_index.render(cards, links).encode()
    files["handoff.json"] = json_bytes(cards)
    out.mkdir(mode=0o700)
    for name, raw in files.items():
        study_review._write_new(out / name, raw)
    study_review._write_new(out / "SHA256SUMS", study_review.checksums(files))
    return {card["question"]: card["status"] for card in cards}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--demo", choices=("mixed", "complete", "review"))
    for name in ("bundle", "events", "registry", "command"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--extra-events", action="append", type=Path, default=[])
    for q in study_bridge.ROUTES:
        for key in ("release", "registration", "study"):
            parser.add_argument(f"--{q.lower()}-{key}", dest=q + "_" + key)
    args = vars(parser.parse_args())
    selections = {}
    for q in study_bridge.ROUTES:
        selected = {k: v for k in ("release", "registration", "study") if (v := args.pop(q + "_" + k)) is not None}
        if selected:
            selections[q] = selected
    try:
        statuses = export(**args, selections=selections)
    except (OSError, ValueError, KeyError, ArithmeticError, TypeError, IndexError, AttributeError,
            subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Workspace export failed · {exc}\n")
    print(json_bytes(statuses).decode(), end="")
    if not args["demo"] and any(s in ("BLOCKED", "REPLAY_FAILED", "MISSING", "REVIEW") for s in statuses.values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
