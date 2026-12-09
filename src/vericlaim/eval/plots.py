"""Static figures of the evaluation bench -> results/plots/*.png.

Every figure is drawn from ``results/metrics.json``, ``results/eval/*-cases.json`` and
``results/tuning.json``, so it can be regenerated without rerunning the pipeline:
``python -m vericlaim.eval.plots``. matplotlib is imported lazily: without it, the
bench still writes every number and only the figures are skipped.

Palette: a validated colour-blind-safe categorical order (blue, then orange), one
sequential blue ramp for counts, text in neutral inks.
"""

from __future__ import annotations

import json
import logging
import random
from pathlib import Path
from typing import Any

from .. import config

log = logging.getLogger(__name__)

PLOTS_DIR = config.RESULTS_DIR / "plots"
SERIES = ["#257de0", "#f47230"]  # categorical slots 1-2
SEQUENTIAL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"
STAGE_LABELS = {
    "intake": "Intake",
    "form_agent": "Agent formulaire",
    "document_agent": "Agent document",
    "image_agent": "Agent image",
    "fraud_consistency": "Fraude / cohérence",
    "contract_reasoner": "Recherche de clauses",
    "arbiter": "Arbitre",
}


def _style(plt) -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "text.color": TEXT,
            "axes.labelcolor": TEXT_2,
            "axes.edgecolor": GRID,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "xtick.color": TEXT_2,
            "ytick.color": TEXT_2,
            "figure.dpi": 110,
            "savefig.dpi": 160,
            "savefig.bbox": "tight",
        }
    )


def _save(fig, name: str) -> Path:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    path = PLOTS_DIR / name
    fig.savefig(path, metadata={"Software": None})
    return path


def errors_by_stage(plt, metrics: dict[str, Any]) -> Path:
    """Wrong outcomes on test, attributed to the first stage that went wrong."""
    test = metrics["test"]["errors_by_stage"]
    dev_total = sum(metrics["dev"]["errors_by_stage"].values())
    stages = list(STAGE_LABELS)[::-1]
    values = [test[s] for s in stages]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.barh([STAGE_LABELS[s] for s in stages], values, color=SERIES[0], height=0.6)
    for y, v in enumerate(values):
        ax.text(v + 0.3, y, str(v), va="center", color=TEXT, fontsize=9)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("dossiers mal décidés (split test)")
    n_err = sum(values)
    ax.set_title(
        f"Erreurs par étape du pipeline — test : {n_err} / {metrics['test']['n']}, dev : {dev_total} / "
        f"{metrics['dev']['n']}",
        loc="left",
        fontsize=11,
    )
    return _save(fig, "errors_by_stage.png")


def fraud_scores(plt, rows: list[dict[str, Any]]) -> Path:
    """Fraud score of every test case, split by whether a fraud review was expected."""
    rng = random.Random(config.SEED)
    groups = [
        ("revue fraude attendue", [r["fraud_score"] for r in rows if r["expected_route"] == "fraud_review"]),
        ("autre route attendue", [r["fraud_score"] for r in rows if r["expected_route"] != "fraud_review"]),
    ]
    fig, ax = plt.subplots(figsize=(7, 3.4))
    for i, (name, scores) in enumerate(groups):
        ys = [i + rng.uniform(-0.18, 0.18) for _ in scores]
        ax.scatter(
            scores, ys, s=30, color=SERIES[i], alpha=0.75, edgecolors="white", linewidths=0.8, zorder=3
        )
        ax.text(1.02, i, f"{name}\n(n={len(scores)})", va="center", fontsize=9, color=TEXT)
    for thr, label in (
        (config.FRAUD_LOW_MAX, "seuil faible / moyen"),
        (config.FRAUD_HIGH_MIN, "seuil élevé"),
    ):
        ax.axvline(thr, color=TEXT_2, linewidth=1, linestyle="--", zorder=2)
        ax.text(thr, 1.45, f"{label} {thr:g}", ha="center", fontsize=8, color=TEXT_2)
    ax.set_xlim(-0.02, 1.0)
    ax.set_ylim(-0.5, 1.6)
    ax.set_yticks([])
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("score de risque de fraude (noisy-OR, dans [0, 1])")
    ax.set_title("Score de fraude de chaque dossier — split test", loc="left", fontsize=11)
    return _save(fig, "fraud_scores_test.png")


def route_confusion(plt, metrics: dict[str, Any]) -> Path:
    """Expected vs predicted route on test, counts in a sequential blue ramp."""
    from matplotlib.colors import LinearSegmentedColormap

    conf = metrics["test"]["route_confusion"]
    routes = list(conf)
    matrix = [[conf[e][p] for p in routes] for e in routes]
    top = max(max(row) for row in matrix) or 1
    fig, ax = plt.subplots(figsize=(5, 4))
    cmap = LinearSegmentedColormap.from_list("seq", SEQUENTIAL)
    ax.imshow(matrix, cmap=cmap, vmin=0, vmax=top)
    for i, row in enumerate(matrix):
        for j, v in enumerate(row):
            ax.text(
                j, i, str(v), ha="center", va="center", color="white" if v > top * 0.55 else TEXT, fontsize=11
            )
    ax.set_xticks(range(3), routes)
    ax.set_yticks(range(3), routes)
    ax.set_xlabel("route décidée")
    ax.set_ylabel("route attendue")
    ax.grid(False)
    ax.set_title("Matrice de confusion du routage — test", loc="left", fontsize=11)
    return _save(fig, "route_confusion_test.png")


def perturbation_accuracy(plt, metrics: dict[str, Any], held_out: set[str]) -> Path:
    """Outcome accuracy per perturbation type on test; held-out types never seen in dev."""
    by = metrics["test"]["by_perturbation"]
    names = sorted(by, key=lambda k: (k in held_out, k != "none", k))[::-1]
    values = [100 * (by[k]["outcome_accuracy"] or 0) for k in names]
    colours = [SERIES[1] if k in held_out else SERIES[0] for k in names]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(names, values, color=colours, height=0.6)
    for y, (k, v) in enumerate(zip(names, values, strict=True)):
        ax.text(v + 1, y, f"{v:.0f} % (n={by[k]['n']})", va="center", fontsize=9, color=TEXT)
    ax.set_xlim(0, 125)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("dossiers correctement décidés (%)")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in SERIES]
    ax.legend(
        handles,
        ["vue en dev", "réservée au test"],
        loc="upper center",
        bbox_to_anchor=(0.5, -0.14),
        ncol=2,
        frameon=False,
        fontsize=9,
    )
    ax.set_title("Exactitude par type de perturbation — split test", loc="left", fontsize=11)
    return _save(fig, "perturbation_accuracy_test.png")


def tuning_curve(plt, tuning: dict[str, Any]) -> Path:
    """Dev cost of each amount-mismatch ratio; the prior is kept when the curve is flat."""
    sweep = tuning["amount_ratio_sweep"]
    xs = [r["params"]["AMOUNT_MISMATCH_RATIO"] for r in sweep]
    ys = [r["cost"] for r in sweep]
    chosen = tuning["recommended"]["AMOUNT_MISMATCH_RATIO"]
    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    ax.plot(xs, ys, color=SERIES[0], linewidth=2, marker="o", markersize=6, zorder=3)
    ax.axvline(chosen, color=TEXT_2, linestyle="--", linewidth=1)
    ax.text(chosen, max(ys) * 0.95 + 0.1, f" retenu : {chosen:g}", color=TEXT_2, fontsize=9)
    ax.set_xlabel("seuil du ratio montant déclaré / devis")
    ax.set_ylabel("coût sur dev")
    ax.set_title("Réglage sur le split dev (coût : 5 / 3 / 1)", loc="left", fontsize=11)
    return _save(fig, "tuning_amount_ratio_dev.png")


def make_all() -> list[Path]:
    """Draw every figure whose inputs exist. Returns the files written (empty without matplotlib)."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        log.warning("matplotlib is not installed: figures skipped, metrics unaffected.")
        return []
    from .generator import HELD_OUT_PERTURBATIONS

    _style(plt)
    metrics = json.loads((config.RESULTS_DIR / "metrics.json").read_text(encoding="utf-8"))
    rows = json.loads((config.RESULTS_DIR / "eval" / "test-cases.json").read_text(encoding="utf-8"))
    out = [
        errors_by_stage(plt, metrics),
        fraud_scores(plt, rows),
        route_confusion(plt, metrics),
        perturbation_accuracy(plt, metrics, set(HELD_OUT_PERTURBATIONS)),
    ]
    tuning_path = config.RESULTS_DIR / "tuning.json"
    if tuning_path.is_file():
        out.append(tuning_curve(plt, json.loads(tuning_path.read_text(encoding="utf-8"))))
    plt.close("all")
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for p in make_all():
        log.info("wrote %s", p.relative_to(config.ROOT))
