"""Hand-labelled cases: blind cross-labelling, agreement, adjudicated labels.

Protocol (``data/hand-labelled/README.md``):

1. Each team member writes cases (claim, policy, attachments) and labels them in
   ``labels/author-<login>.csv``. The SHA-256 of that file is committed first
   (``labels/author-<login>.sha256``), the file itself only after the blind labels, so
   anyone can check that author labels were not edited after seeing the others.
2. The other member labels the same cases without opening ``labels/``, from the case
   files only: ``python -m vericlaim.eval.handlabel sheet --labeller <login>`` writes an
   empty sheet, filled in and saved as ``labels/blind-<login>.csv``.
3. ``python -m vericlaim.eval.handlabel agree`` reports per-field agreement and Cohen's
   kappa, lists the disagreements and drafts ``labels/final.csv``: agreed labels are
   copied, disagreements are left empty for the two authors to settle together.
4. ``make eval`` scores the pipeline against ``labels/final.csv`` (complete rows only).

The pipeline never reads ``labels/``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
from collections import Counter
from pathlib import Path
from typing import Any

from .. import config, intake

log = logging.getLogger(__name__)

HAND_DIR = config.DATA_DIR / "hand-labelled"
FIELDS = ["claim_id", "decision", "route", "required_citations", "eligible_amount_eur", "notes"]
DECISIONS = {"covered", "not_covered", "undetermined"}
ROUTES = {"automatic", "human_review", "fraud_review"}
COMPARED = ["decision", "route", "required_citations"]


def authors(hand_dir: Path = HAND_DIR) -> dict[str, str]:
    """claim_id -> author login, from ``authors.json``."""
    return json.loads((hand_dir / "authors.json").read_text(encoding="utf-8"))


def read_labels(path: Path) -> dict[str, dict[str, Any]]:
    """Read and validate a label sheet. Empty rows (not labelled yet) are skipped.

    Raises:
        ValueError: If a decision, route or clause id is not a known value.
    """
    out: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if not row.get("decision") and not row.get("route"):
                continue
            decision, route = row["decision"].strip(), row["route"].strip()
            cites = sorted(set(row.get("required_citations", "").replace(",", " ").split()))
            if decision not in DECISIONS or route not in ROUTES:
                raise ValueError(
                    f"{path.name} {row['claim_id']}: unknown decision/route {decision!r}/{route!r}"
                )
            if any(not c.startswith("C-") for c in cites):
                raise ValueError(f"{path.name} {row['claim_id']}: citations must be clause ids, got {cites}")
            amount = row.get("eligible_amount_eur", "").strip()
            out[row["claim_id"].strip()] = {
                "decision": decision,
                "route": route,
                "required_citations": cites,
                "eligible_amount_eur": float(amount) if amount else None,
                "notes": row.get("notes", ""),
            }
    return out


def write_labels(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            cites = r.get("required_citations")
            w.writerow(
                {
                    **{k: r.get(k, "") for k in FIELDS},
                    "required_citations": " ".join(cites) if isinstance(cites, list) else (cites or ""),
                    "eligible_amount_eur": ""
                    if r.get("eligible_amount_eur") is None
                    else r["eligible_amount_eur"],
                }
            )


def sha256(path: Path) -> str:
    """Hash of the file with line endings normalised, so a Windows checkout gives the same value."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    """Agreement corrected for chance between two labellers (None if undefined)."""
    n = len(a)
    if n == 0:
        return None
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in set(a) | set(b)) / (n * n)
    if expected == 1.0:
        return 1.0 if observed == 1.0 else None
    return round((observed - expected) / (1 - expected), 4)


def citation_jaccard(a: list[str], b: list[str]) -> float:
    """Overlap of two clause sets: |a & b| / |a | b|, 1.0 when both are empty."""
    sa, sb = set(a), set(b)
    return 1.0 if not sa | sb else len(sa & sb) / len(sa | sb)


def agreement(author: dict[str, dict], blind: dict[str, dict]) -> dict[str, Any]:
    """Per-field agreement and kappa over the cases labelled by both, plus citation overlap."""
    common = sorted(set(author) & set(blind))
    out: dict[str, Any] = {"n": len(common), "fields": {}, "disagreements": []}
    for field in COMPARED:
        a = [str(author[c][field]) for c in common]
        b = [str(blind[c][field]) for c in common]
        out["fields"][field] = {
            "agreement": round(sum(x == y for x, y in zip(a, b, strict=True)) / len(common), 4)
            if common
            else None,
            "kappa": cohen_kappa(a, b) if field != "required_citations" else None,
        }
    out["fields"]["required_citations"]["jaccard_mean"] = (
        round(
            sum(
                citation_jaccard(author[c]["required_citations"], blind[c]["required_citations"])
                for c in common
            )
            / len(common),
            4,
        )
        if common
        else None
    )
    for c in common:
        diff = {f: (author[c][f], blind[c][f]) for f in COMPARED if author[c][f] != blind[c][f]}
        if diff:
            out["disagreements"].append({"claim_id": c, "author_vs_blind": diff})
    return out


def cmd_sheet(labeller: str, hand_dir: Path = HAND_DIR) -> Path:
    """Empty sheet with the cases the labeller did not write."""
    cases = [c for c, a in sorted(authors(hand_dir).items()) if a != labeller]
    path = hand_dir / "sheets" / f"blind-{labeller}.csv"
    path.parent.mkdir(exist_ok=True)
    write_labels(path, [{"claim_id": c} for c in cases])
    return path


def pipeline_labels(hand_dir: Path = HAND_DIR) -> dict[str, dict[str, Any]]:
    """Run the pipeline on every hand-labelled case; clause citations only, as a label row."""
    from .. import pipeline

    raws = intake.load_synthetic_claims(hand_dir / "claims.json", hand_dir / "policies.json")
    out: dict[str, dict[str, Any]] = {}
    for cid, raw in sorted(raws.items()):
        d = pipeline.process(raw)["decision"]
        out[cid] = {
            "decision": d.decision,
            "route": d.route,
            "required_citations": sorted({c for c in d.citations if c.startswith("C-")}),
            "rule": d.rule,
        }
    return out


def versus_pipeline(labels: dict[str, dict], pipe: dict[str, dict]) -> dict[str, Any]:
    """Agreement of the pipeline with one labeller (labeller first, pipeline second)."""
    out = agreement(labels, pipe)
    common = sorted(set(labels) & set(pipe))
    out["required_citations_included"] = (
        round(
            sum(set(labels[c]["required_citations"]) <= set(pipe[c]["required_citations"]) for c in common)
            / len(common),
            4,
        )
        if common
        else None
    )
    return out


def cmd_agree(
    hand_dir: Path = HAND_DIR,
    results_dir: Path = config.RESULTS_DIR,
    pipe: dict[str, dict] | None = None,
    draft_final: bool = True,
) -> dict[str, Any]:
    """Agreement report for every author/blind pair found, and a draft of final.csv.

    Args:
        hand_dir: Hand-labelled data folder.
        results_dir: Where ``hand-labelled-agreement.json`` is written.
        pipe: Pipeline outputs as label rows (``pipeline_labels``); when given, the
            pipeline is compared with every label file separately.
        draft_final: Write the adjudication draft ``labels/final.csv`` if it is absent.
    """
    labels_dir = hand_dir / "labels"
    case_authors = authors(hand_dir)
    report: dict[str, Any] = {"pairs": {}, "preregistration": {}}
    author_all: dict[str, dict] = {}
    blind_all: dict[str, dict] = {}
    for author in sorted(set(case_authors.values())):
        a_path = labels_dir / f"author-{author}.csv"
        h_path = labels_dir / f"author-{author}.sha256"
        if h_path.is_file() and a_path.is_file():
            report["preregistration"][author] = h_path.read_text(encoding="utf-8").split()[0] == sha256(
                a_path
            )
        if not a_path.is_file():
            continue
        own = {c: v for c, v in read_labels(a_path).items() if case_authors.get(c) == author}
        author_all.update(own)
        for b_path in sorted(labels_dir.glob("blind-*.csv")):
            labeller = b_path.stem.removeprefix("blind-")
            if labeller == author:
                continue
            blind = {c: v for c, v in read_labels(b_path).items() if c in own}
            blind_all.update(blind)
            report["pairs"][f"{author}->{labeller}"] = agreement(own, blind)
    report["overall"] = agreement(author_all, blind_all)
    if pipe is not None:
        report["pipeline"] = {
            cid: {k: v for k, v in row.items() if k != "notes"} for cid, row in sorted(pipe.items())
        }
        report["pipeline_vs"] = {}
        report["labels"] = {}
        for path in sorted(labels_dir.glob("author-*.csv")) + sorted(labels_dir.glob("blind-*.csv")):
            labels = read_labels(path)
            if path.stem.startswith("author-"):
                owner = path.stem.removeprefix("author-")
                labels = {c: v for c, v in labels.items() if case_authors.get(c) == owner}
            report["pipeline_vs"][path.stem] = versus_pipeline(labels, pipe)
            report["labels"][path.stem] = {c: {k: v[k] for k in COMPARED} for c, v in sorted(labels.items())}

        report["automatic_disputed_by_every_labeller"] = [
            cid
            for cid, row in sorted(pipe.items())
            if row["route"] == "automatic"
            and (sets := [v[cid] for v in report["labels"].values() if cid in v])
            and all((x["decision"], x["route"]) != (row["decision"], row["route"]) for x in sets)
        ]

    final_path = labels_dir / "final.csv"
    report["final_labels_present"] = final_path.is_file()
    if draft_final and not final_path.is_file() and author_all:
        rows = []
        for c in sorted(author_all):
            agreed = c in blind_all and all(author_all[c][f] == blind_all[c][f] for f in COMPARED)
            rows.append({"claim_id": c, **author_all[c], "notes": "agreed"} if agreed else {"claim_id": c})
        write_labels(final_path, rows)
        report["final_draft"] = final_path.relative_to(hand_dir).as_posix()
    out = results_dir / "hand-labelled-agreement.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def evaluate_final(hand_dir: Path = HAND_DIR) -> dict[str, Any] | None:
    """Score the pipeline against the adjudicated labels (None if there are none yet)."""
    from .. import pipeline

    final_path = hand_dir / "labels" / "final.csv"
    if not final_path.is_file():
        return None
    final = read_labels(final_path)
    if not final:
        return None
    raws = intake.load_synthetic_claims(hand_dir / "claims.json", hand_dir / "policies.json")
    rows = []
    for cid, lab in sorted(final.items()):
        d = pipeline.process(raws[cid])["decision"]
        rows.append(
            {
                "claim_id": cid,
                "expected_decision": lab["decision"],
                "decision": d.decision,
                "expected_route": lab["route"],
                "route": d.route,
                "outcome_ok": d.decision == lab["decision"] and d.route == lab["route"],
                "citations_ok": set(lab["required_citations"]) <= set(d.citations),
                "rule": d.rule,
            }
        )
    n = len(rows)
    auto = [r for r in rows if r["route"] == "automatic"]
    return {
        "n": n,
        "outcome_accuracy": round(sum(r["outcome_ok"] for r in rows) / n, 4),
        "route_accuracy": round(sum(r["route"] == r["expected_route"] for r in rows) / n, 4),
        "required_citation_recall": round(sum(r["citations_ok"] for r in rows) / n, 4),
        "wrong_automatic_decisions": [r["claim_id"] for r in auto if not r["outcome_ok"]],
        "cases": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Hand-labelled cases: sheets, agreement.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sheet", help="empty blind-labelling sheet for a labeller")
    s.add_argument("--labeller", required=True)
    a = sub.add_parser("agree", help="agreement report (labellers and pipeline) + draft of labels/final.csv")
    a.add_argument("--no-final-draft", action="store_true", help="do not draft labels/final.csv")
    h = sub.add_parser("hash", help="SHA-256 pre-registration of an author label file")
    h.add_argument("--author", required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.cmd == "sheet":
        log.info("Blind sheet: %s", cmd_sheet(args.labeller).relative_to(config.ROOT))
    elif args.cmd == "hash":
        path = HAND_DIR / "labels" / f"author-{args.author}.csv"
        digest = sha256(path)
        (path.with_suffix(".sha256")).write_text(f"{digest}  {path.name}\n", encoding="utf-8")
        log.info("%s  %s", digest, path.name)
    else:
        report = cmd_agree(pipe=pipeline_labels(), draft_final=not args.no_final_draft)
        log.info(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
