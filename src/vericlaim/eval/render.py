"""Render Markdown templates whose numbers all come from ``results/`` (never typed by hand).

Templates:
    docs/templates/*.md.tmpl    -> docs/*.md            (for example the model card)
    report/templates/*.md.tmpl  -> report/sections/*.md (report sections)

Placeholders:
    {{SOURCE:dotted.path|FORMAT}}  a value from a results file or from ``config``;
    {{table:NAME}}                 a Markdown table built from the results (see ``table``).

SOURCE: metrics, tuning, zone, quality, vision, vehide_dataset, final, config. FORMAT: pct, pct0, dec1,
dec2, dec3, int, raw (a list renders as backticked items, or "aucun"). VehiDE values (vision,
vehide_dataset) and final-split values (final) render as a visible "to be completed" mark until the
Kaggle outputs are imported or the final split is drawn;
any other missing value is an error, so a typo in a template can never produce a silent blank.

Usage:
    python -m vericlaim.eval.render
"""

from __future__ import annotations

import ast
import datetime as dt
import json
import logging
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import config

logger = logging.getLogger(__name__)

SOURCES: dict[str, Path] = {
    "metrics": config.RESULTS_DIR / "metrics.json",
    "tuning": config.RESULTS_DIR / "tuning.json",
    "zone": config.RESULTS_DIR / "eval" / "zone-dev.json",
    "quality": config.RESULTS_DIR / "data_quality.json",
    "vision": config.VISION_RESULTS_DIR / "vehide_metrics.json",
    "vehide_dataset": config.VISION_RESULTS_DIR / "vehide_dataset.json",
    "final": config.RESULTS_DIR / "metrics-final.json",
    "agreement": config.RESULTS_DIR / "hand-labelled-agreement.json",
    "bootstrap_test": config.RESULTS_DIR / "bootstrap-test.json",
    "bootstrap_final": config.RESULTS_DIR / "bootstrap-final.json",
    "real_photos": config.VISION_RESULTS_DIR / "real-photo-demo.json",
    "onnx_backend": config.VISION_RESULTS_DIR / "onnx-backend.json",
}
PENDING = "_(à compléter après l'import Kaggle)_"
PENDING_SOURCES = {
    "vision": PENDING,
    "vehide_dataset": PENDING,
    "final": "_(à compléter après le gel du code)_",
    "bootstrap_final": "_(à compléter après le gel du code)_",
    "real_photos": PENDING,
    "onnx_backend": PENDING,
}
PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+):([A-Za-z0-9_.\-]+)(?:\|([a-z0-9_]+))?\s*\}\}")
# README blocks rendered in place, between <!-- results:start --> and <!-- results:end -->.
README = config.ROOT / "README.md"
README_BLOCKS = {
    "results": config.ROOT / "docs" / "templates" / "readme" / "results.md.tmpl",
    "deployment": config.ROOT / "docs" / "templates" / "readme" / "deployment.md.tmpl",
}
# VehiDE class names (Vietnamese) with their meaning, for the tables.
VEHIDE_CLASS_FR = {
    "be_den": "feu cassé",
    "mat_bo_phan": "pièce manquante",
    "mop_lom": "bosse",
    "rach": "déchirure",
    "thung": "perforation",
    "tray_son": "rayure de peinture",
    "vo_kinh": "vitre brisée",
}
TEMPLATE_DIRS = {
    config.ROOT / "docs" / "templates": config.ROOT / "docs",
    config.ROOT / "report" / "templates": config.ROOT / "report" / "sections",
}


class RenderError(ValueError):
    """A placeholder points to a value that does not exist."""


class Pending(str):
    """A value whose source file does not exist yet (rendered as a visible mark)."""


def _fr(value: float, digits: int) -> str:
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


FORMATS: dict[str, Callable[[Any], str]] = {
    "pct": lambda v: f"{_fr(100 * v, 1)} %",
    "pct0": lambda v: f"{_fr(100 * v, 0)} %",
    "dec1": lambda v: _fr(v, 1),
    "dec2": lambda v: _fr(v, 2),
    "dec3": lambda v: _fr(v, 3),
    "int": lambda v: _fr(v, 0),
    "raw": lambda v: (", ".join(f"`{x}`" for x in v) or "aucun") if isinstance(v, list) else str(v),
}
MOROCCO_UTC_OFFSET = dt.timedelta(hours=1)
FRENCH_MONTHS = (
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre"
).split()


def _heure_ma(value: str) -> str:
    """ISO-8601 timestamp -> '9 décembre 2026 à 22:46, heure marocaine (UTC+1)'."""
    t = dt.datetime.fromisoformat(value).astimezone(dt.timezone(MOROCCO_UTC_OFFSET))
    return f"{t.day} {FRENCH_MONTHS[t.month - 1]} {t.year} à {t:%H:%M}, heure marocaine (UTC+1)"


# Formats that take a string.
TEXT_FORMATS: dict[str, Callable[[Any], str]] = {
    "sha7": lambda v: str(v)[:7],
    "heure_ma": _heure_ma,
}


def load_sources() -> dict[str, Any]:
    """Every results file that exists, plus ``config``."""
    data: dict[str, Any] = {
        name: json.loads(path.read_text(encoding="utf-8")) for name, path in SOURCES.items() if path.is_file()
    }
    data["config"] = config
    protocol = data.get("final", {}).get("protocol", {})
    if protocol.get("frozen_commit"):
        protocol["frozen_commit_time"] = commit_time(protocol["frozen_commit"])
    return data


def commit_time(sha: str) -> str | None:
    """Committer time of ``sha`` (ISO-8601, from ``git show``), or None outside a git checkout."""
    try:
        out = subprocess.run(
            ["git", "show", "-s", "--format=%cI", sha],
            cwd=config.ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip() or None


def lookup(data: dict[str, Any], source: str, path: str) -> Any:
    """The value at ``path`` in ``source``; the pending mark if a pending source is absent."""
    if source not in SOURCES and source != "config":
        raise RenderError(f"unknown source {source!r}")
    if source not in data:
        if source in PENDING_SOURCES:
            return Pending(PENDING_SOURCES[source])
        raise RenderError(f"{SOURCES[source]} is missing: run `make eval` first")
    if source == "config":
        if not hasattr(config, path):
            raise RenderError(f"config has no attribute {path!r}")
        return getattr(config, path)
    value: Any = data[source]
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            raise RenderError(f"{source}:{path} not found")
        value = value[key]
    return value


def fmt(value: Any, style: str | None) -> str:
    """Format one value in French."""
    if isinstance(value, Pending):
        return str(value)
    if style in TEXT_FORMATS:
        return "inconnu" if value is None else TEXT_FORMATS[style](value)
    if value is None:
        return PENDING
    style = style or "raw"
    if style not in FORMATS:
        raise RenderError(f"unknown format {style!r}")
    if style != "raw" and not isinstance(value, int | float):
        raise RenderError(f"format {style!r} needs a number, got {value!r}")
    return FORMATS[style](value)


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #
def _md(head: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def _accuracy_table(block: dict[str, Any], first: str) -> str:
    rows = [[k, v["n"], fmt(v["outcome_accuracy"], "pct")] for k, v in sorted(block.items())]
    return _md([first, "Dossiers", "Correctement décidés"], rows)


def fraud_signal_weights() -> list[dict[str, Any]]:
    """Code, prior weight and material flag of every signal, read from ``fraud.py`` itself."""
    tree = ast.parse((Path(__file__).resolve().parents[1] / "fraud.py").read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "FraudSignal":
            kw = {k.arg: k.value for k in node.keywords}
            if isinstance(kw.get("code"), ast.Constant) and isinstance(kw.get("weight"), ast.Constant):
                material = kw.get("material")
                out.append(
                    {
                        "code": kw["code"].value,
                        "weight": kw["weight"].value,
                        "material": bool(material.value) if isinstance(material, ast.Constant) else False,
                    }
                )
    return sorted(out, key=lambda s: (not s["material"], -s["weight"], s["code"]))


BOOTSTRAP_LABELS = {
    "outcome_accuracy": "Correctement décidés",
    "route_accuracy": "Routage correct",
    "automatic_precision": "Précision des décisions automatiques",
    "human_review_rate": "Taux de revue humaine",
    "required_citation_recall": "Citations requises présentes",
    "fraud_review_precision": "Précision de la revue fraude",
    "fraud_review_recall": "Rappel de la revue fraude",
    "fraud_score_auc": "AUC du score de fraude",
}


def _interval(m: dict[str, Any] | None, style: str) -> str:
    if not m or m.get("estimate") is None:
        return "-"
    text = f"{fmt(m['estimate'], style)} [{fmt(m['low'], style)} ; {fmt(m['high'], style)}]"
    if "rule_of_three_low" in m:
        text += f", au moins {fmt(m['rule_of_three_low'], style)} (règle de trois, n = {m['denominator']})"
    return text


def _bootstrap_table(data: dict[str, Any]) -> str:
    """Estimate and 95 % bootstrap interval of each headline metric, current test and final test."""
    lookup(data, "bootstrap_test", "metrics")
    test = data["bootstrap_test"]["metrics"]
    final = data.get("bootstrap_final", {}).get("metrics")
    rows = []
    for key, label in BOOTSTRAP_LABELS.items():
        style = "dec2" if key == "fraud_score_auc" else "pct"
        rows.append([label, _interval(test.get(key), style), _interval(final.get(key), style) if final
                     else PENDING_SOURCES["bootstrap_final"]])  # fmt: skip
    return _md(["Métrique", "Test (vu pendant le développement)", "Test final (gel)"], rows)


def _kappa(field: dict[str, Any]) -> str:
    return "-" if field.get("kappa") is None else fmt(field["kappa"], "dec2")


def _hand_labelled_table(agree: dict[str, Any], name: str) -> str:
    """Agreement between the labellers and with the pipeline, or the labels case by case."""
    if name == "hand_labelled_agreement":
        pairs = [("auteur / aveugle", agree["overall"])]
        pairs += [(f"pipeline / {k}", v) for k, v in agree.get("pipeline_vs", {}).items()]
        rows = []
        for label, a in pairs:
            f = a["fields"]
            rows.append(
                [label, a["n"], fmt(f["decision"]["agreement"], "pct"), _kappa(f["decision"]),
                 fmt(f["route"]["agreement"], "pct"), _kappa(f["route"]),
                 fmt(f["required_citations"]["agreement"], "pct"),
                 fmt(f["required_citations"]["jaccard_mean"], "dec2")]
            )  # fmt: skip
        head = ["Comparaison", "Dossiers", "Décision", "κ décision", "Routage", "κ routage",
                "Citations identiques", "Jaccard citations"]  # fmt: skip
        return _md(head, rows)
    sets = {**agree.get("labels", {}), "pipeline": agree.get("pipeline", {})}

    def cell(row: dict[str, Any] | None) -> str:
        if not row:
            return "-"
        return f"{row['decision']} / {row['route']} / {' '.join(row['required_citations']) or '-'}"

    cases = sorted(agree.get("pipeline", {}))
    rows = [[f"`{c}`", *(cell(sets[k].get(c)) for k in sets)] for c in cases]
    return _md(["Dossier", *sets], rows)


def table(data: dict[str, Any], name: str) -> str:
    """Build the named table, or the pending mark for VehiDE tables before the import."""
    if name in ("vehide_per_class", "vehide_class_distribution"):
        source = "vision" if name == "vehide_per_class" else "vehide_dataset"
        if source not in data:
            return PENDING
        if name == "vehide_per_class":
            per = data["vision"]["test"]["per_class"]
            rows = [
                [f"`{c}` ({VEHIDE_CLASS_FR.get(c, c)})", fmt(m["precision"], "dec3"),
                 fmt(m["recall"], "dec3"), fmt(m["map50"], "dec3"), fmt(m["map50_95"], "dec3")]
                for c, m in sorted(per.items(), key=lambda kv: -kv[1]["map50"])
            ]  # fmt: skip
            return _md(["Classe", "Précision", "Rappel", "mAP50", "mAP50-95"], rows)
        splits = data["vehide_dataset"]["splits"]
        classes = data["vehide_dataset"]["classes"]
        rows = [
            [f"`{c}` ({VEHIDE_CLASS_FR.get(c, c)})", *(s["per_class"].get(c, 0) for s in splits.values())]
            for c in classes
        ]
        return _md(["Classe", *(f"Boîtes {s}" for s in splits)], rows)
    if name == "bootstrap_ci":
        return _bootstrap_table(data)
    if name in ("hand_labelled_agreement", "hand_labelled_cases"):
        lookup(data, "agreement", "overall")
        return _hand_labelled_table(data["agreement"], name)
    m = lookup(data, "metrics", "test")
    if name == "test_by_scenario":
        return _accuracy_table(m["by_scenario"], "Scénario")
    if name == "test_by_perturbation":
        return _accuracy_table(m["by_perturbation"], "Perturbation")
    if name == "errors_by_stage":
        dev = lookup(data, "metrics", "dev")["errors_by_stage"]
        return _md(
            ["Étape", "Erreurs dev", "Erreurs test"],
            [[k, dev[k], v] for k, v in m["errors_by_stage"].items()],
        )
    if name == "route_confusion_test":
        routes = list(m["route_confusion"])
        rows = [[f"attendu : {r}", *(m["route_confusion"][r].get(c, 0) for c in routes)] for r in routes]
        return _md(["", *(f"obtenu : {c}" for c in routes)], rows)
    if name == "dev_test_summary":
        dev = lookup(data, "metrics", "dev")
        keys = [
            ("Dossiers", "n", "int"),
            ("Correctement décidés", "outcome_accuracy", "pct"),
            ("Précision des décisions automatiques", "automatic_precision", "pct"),
            ("Taux de revue humaine", "human_review_rate", "pct"),
            ("Citations requises présentes", "required_citation_recall", "pct"),
            ("Citations invalides", "invalid_citation_rate", "pct"),
            ("AUC du score de fraude", "fraud_score_auc", "dec2"),
        ]
        rows = [[label, fmt(dev[k], f), fmt(m[k], f)] for label, k, f in keys]
        return _md(["Métrique", "dev", "test"], rows)
    if name == "fraud_signal_weights":
        rows = [[f"`{s['code']}`", fmt(s["weight"], "dec2"), "matériel" if s["material"] else "mineur"]
                for s in fraud_signal_weights()]  # fmt: skip
        return _md(["Signal", "Poids a priori", "Nature"], rows)
    raise RenderError(f"unknown table {name!r}")


def render(text: str, data: dict[str, Any]) -> str:
    """Replace every placeholder of a template."""

    def one(match: re.Match[str]) -> str:
        source, path, style = match.groups()
        if source == "table":
            return table(data, path)
        return fmt(lookup(data, source, path), style)

    out = PLACEHOLDER.sub(one, text)
    if "{{" in out:
        raise RenderError(f"malformed placeholder near: {out[out.index('{{') : out.index('{{') + 60]!r}")
    return out


def render_blocks(text: str, data: dict[str, Any], blocks: dict[str, Path] = README_BLOCKS) -> str:
    """Replace the content between ``<!-- name:start -->`` and ``<!-- name:end -->`` markers.

    Raises:
        RenderError: If a block's markers are missing or out of order.
    """
    for name, tmpl in blocks.items():
        start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
        i, j = text.find(start), text.find(end)
        if i < 0 or j < i:
            raise RenderError(f"markers {start} ... {end} not found")
        body = render(tmpl.read_text(encoding="utf-8"), data).strip()
        text = f"{text[: i + len(start)]}\n{body}\n{text[j:]}"
    return text


def render_all() -> list[Path]:
    """Render every template; return the files written."""
    data = load_sources()
    written = []
    for src_dir, out_dir in TEMPLATE_DIRS.items():
        for tmpl in sorted(src_dir.glob("*.md.tmpl")):
            out_dir.mkdir(parents=True, exist_ok=True)
            out = out_dir / tmpl.name.removesuffix(".tmpl")
            header = f"<!-- Généré depuis {tmpl.relative_to(config.ROOT).as_posix()} : ne pas éditer. -->\n\n"
            out.write_text(header + render(tmpl.read_text(encoding="utf-8"), data), encoding="utf-8")
            written.append(out)
    if README.is_file():
        README.write_text(render_blocks(README.read_text(encoding="utf-8"), data), encoding="utf-8")
        written.append(README)
    return written


def main() -> None:
    """Command line entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for path in render_all():
        logger.info("Wrote %s", path.relative_to(config.ROOT).as_posix())


if __name__ == "__main__":
    main()
