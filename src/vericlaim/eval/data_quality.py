"""Data-quality report: official synthetic dataset, generated dev/test splits, VehiDE.

Checks, all recomputed from the files on every run:

- official dataset: required fields, policies joined, attachments present on disk, claims that
  share the same file (byte-identical attachments), duplicate ids;
- generated splits: missing or malformed fields, label balance (routes, decisions, scenarios,
  perturbations, fraud patterns), byte-identical files inside a split;
- leakage between dev and test: shared claim or policy ids, byte-identical attachments,
  identical descriptions, identical (scenario, amount, dates) cases;
- VehiDE: read from ``results/vision/vehide_dataset.json`` once the Kaggle outputs are imported.

The hand-labelled cases and their labels are not read here.

Usage:
    python -m vericlaim.eval.data_quality   # results/data_quality.json + results/data_quality.md
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from .. import config, intake

logger = logging.getLogger(__name__)
REQUIRED = ("claim_id", "policy_id", "incident.date", "incident.type", "incident.description", "attachments")
OPTIONAL = ("estimated_amount_eur", "declared_at")


def _get(record: dict[str, Any], dotted: str) -> Any:
    value: Any = record
    for key in dotted.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _ref(att: Any) -> str:
    return att if isinstance(att, str) else att.get("path", "")


def _sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _valid_iso(value: Any) -> bool:
    try:
        date.fromisoformat(str(value))
    except ValueError:
        return False
    return True


def claims_quality(claims_path: Path, policies_path: Path) -> dict[str, Any]:
    """Field completeness, policy join, attachments on disk and shared files for one claims file."""
    claims = json.loads(claims_path.read_text(encoding="utf-8"))
    policies = {p["policy_id"] for p in json.loads(policies_path.read_text(encoding="utf-8"))}
    base = claims_path.parent
    missing = Counter()
    optional_missing = Counter()
    malformed_dates, attachments, absent = [], 0, []
    by_hash: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for c in claims:
        for f in REQUIRED:
            if _get(c, f) in (None, "", []):
                missing[f] += 1
        for f in OPTIONAL:
            if _get(c, f) in (None, ""):
                optional_missing[f] += 1
        if _get(c, "incident.date") and not _valid_iso(_get(c, "incident.date")):
            malformed_dates.append(c["claim_id"])
        for att in c.get("attachments") or []:
            attachments += 1
            sha = _sha((base / _ref(att)).resolve())
            if sha is None:
                absent.append(f"{c['claim_id']}:{_ref(att)}")
            else:
                by_hash[sha].append((c["claim_id"], Path(_ref(att)).name))
    ids = Counter(c["claim_id"] for c in claims)
    shared = {h: refs for h, refs in by_hash.items() if len({cid for cid, _ in refs}) > 1}
    return {
        "claims": len(claims),
        "duplicate_claim_ids": sorted(i for i, n in ids.items() if n > 1),
        "missing_required_fields": dict(missing),
        "missing_optional_fields": dict(optional_missing),
        "malformed_incident_dates": malformed_dates,
        "claims_without_known_policy": sorted(
            c["claim_id"] for c in claims if c.get("policy_id") not in policies
        ),
        "attachments": attachments,
        "attachments_absent_on_disk": absent,
        "files_shared_by_several_claims": len(shared),
        "shared_files": {
            refs[0][1]: sorted({cid for cid, _ in refs}) for refs in shared.values() if len(shared) <= 10
        },
        "_shared": shared,
        "_hashes": set(by_hash),
        "_by_hash": dict(by_hash),
        "_descriptions": Counter(_get(c, "incident.description") or "" for c in claims),
        "_ids": set(ids),
        "_policies": {c.get("policy_id") for c in claims},
    }


def _uninformative_files(label: dict[str, Any]) -> list[str]:
    """Files whose content carries no case-specific information: undamaged or unusable photos,
    unreadable estimates. Identical copies of them across claims are expected."""
    truth = label["truth"]
    files = [p["file"] for p in truth["photos"] if p["damage"] == "none" or not p["usable"]]
    est = truth.get("estimate")
    if est and not est["readable"]:
        files.append(f"repair-estimate.{est['format']}")
    return files


def split_quality(split_dir: Path) -> dict[str, Any]:
    """Claims quality plus label balance of one generated split."""
    out = claims_quality(split_dir / "claims.json", split_dir / "policies.json")
    labels = json.loads((split_dir / "labels.json").read_text(encoding="utf-8"))
    claims = {c["claim_id"]: c for c in json.loads((split_dir / "claims.json").read_text(encoding="utf-8"))}
    out["routes"] = dict(Counter(lb["expected"]["route"] for lb in labels))
    out["decisions"] = dict(Counter(lb["expected"]["decision"] for lb in labels))
    out["scenarios"] = dict(Counter(lb["scenario"] for lb in labels))
    out["perturbations"] = dict(Counter(lb["perturbation"] or "none" for lb in labels))
    out["fraud_patterns"] = sum(bool(lb["expected"]["fraud_pattern"]) for lb in labels)
    blank = {(lb["claim_id"], f) for lb in labels for f in _uninformative_files(lb)}
    out["_blank"] = blank
    out["shared_groups_all_uninformative"] = sum(
        all(ref in blank for ref in refs) for refs in out["_shared"].values()
    )
    out["held_out_cases"] = sum(bool(lb["held_out"]) for lb in labels)
    out["claims_without_attachments_by_scenario"] = dict(
        Counter(lb["scenario"] for lb in labels if not claims[lb["claim_id"]].get("attachments"))
    )
    out["_cases"] = {
        (
            lb["scenario"],
            claims[lb["claim_id"]].get("estimated_amount_eur"),
            _get(claims[lb["claim_id"]], "incident.date"),
            (lb["truth"].get("estimate") or {}).get("date"),
        )
        for lb in labels
    }
    return out


def leakage(dev: dict[str, Any], test: dict[str, Any]) -> dict[str, Any]:
    """What dev and test share."""
    shared_desc = set(dev["_descriptions"]) & set(test["_descriptions"])
    return {
        "shared_claim_ids": len(dev["_ids"] & test["_ids"]),
        "shared_policy_ids": len(dev["_policies"] & test["_policies"]),
        "byte_identical_attachments": len(dev["_hashes"] & test["_hashes"]),
        "byte_identical_attachments_all_uninformative": sum(
            all(ref in dev["_blank"] for ref in dev["_by_hash"][h])
            and all(ref in test["_blank"] for ref in test["_by_hash"][h])
            for h in dev["_hashes"] & test["_hashes"]
        ),
        "identical_cases_scenario_amount_dates": len(dev["_cases"] & test["_cases"]),
        "test_claims_with_a_description_seen_in_dev": sum(
            n for d, n in test["_descriptions"].items() if d in shared_desc
        ),
        "distinct_descriptions": {"dev": len(dev["_descriptions"]), "test": len(test["_descriptions"])},
    }


def build() -> dict[str, Any]:
    """Run every check; generated splits and VehiDE are skipped when absent."""
    report: dict[str, Any] = {
        "official": claims_quality(
            config.SYNTHETIC_DIR / "claims.json", config.SYNTHETIC_DIR / "policies.json"
        )
    }
    sample = intake.load_sample_claim()
    official_files = report["official"]["_hashes"]
    sample_hashes = {_sha((Path(sample["_base_dir"]) / _ref(a)).resolve()) for a in sample["attachments"]}
    report["official"]["sample_claim_files_also_in_official_claims"] = len(sample_hashes & official_files)
    splits = {s: config.GENERATED_DIR / s for s in ("dev", "test")}
    for name, path in splits.items():
        if (path / "labels.json").is_file():
            report[name] = split_quality(path)
    if "dev" in report and "test" in report:
        report["leakage_dev_test"] = leakage(report["dev"], report["test"])
        report["leakage_dev_test"]["official_files_in_generated_splits"] = len(
            official_files & (report["dev"]["_hashes"] | report["test"]["_hashes"])
        )
    vehide = config.VISION_RESULTS_DIR / "vehide_dataset.json"
    report["vehide"] = json.loads(vehide.read_text(encoding="utf-8")) if vehide.is_file() else None
    return {
        k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} if isinstance(v, dict) else v
        for k, v in report.items()
    }


def _table(rows: dict[str, Any], head: tuple[str, str]) -> str:
    lines = [f"| {head[0]} | {head[1]} |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(rows.items(), key=lambda kv: (-kv[1], kv[0]))]
    return "\n".join(lines)


def _list(values: list[str]) -> str:
    return ", ".join(f"`{v}`" for v in values) if values else "aucun"


def to_markdown(r: dict[str, Any]) -> str:
    """French Markdown rendering of the report (every number comes from ``r``)."""
    o = r["official"]
    out = [
        "# Qualité des données",
        "",
        "Généré par `python -m vericlaim.eval.data_quality` (ne pas éditer à la main). "
        "Les cas étiquetés à la main et leurs labels ne sont pas lus ici.",
        "",
        "## Jeu synthétique officiel (`data/synthetic-dataset/`)",
        "",
        f"- Dossiers : {o['claims']} ; identifiants en double : {_list(o['duplicate_claim_ids'])}.",
        f"- Champs obligatoires manquants : {o['missing_required_fields'] or 'aucun'} ; "
        f"champs optionnels absents : {o['missing_optional_fields'] or 'aucun'}.",
        f"- Dates d'incident mal formées : {_list(o['malformed_incident_dates'])} ; "
        f"dossiers sans police connue : {_list(o['claims_without_known_policy'])}.",
        f"- Pièces jointes : {o['attachments']}, "
        f"absentes du disque : {_list(o['attachments_absent_on_disk'])}.",
        f"- Fichiers identiques partagés par plusieurs dossiers : {o['files_shared_by_several_claims']} "
        f"({'; '.join(f'`{f}` : ' + ', '.join(c) for f, c in o['shared_files'].items()) or 'aucun'}). "
        "Construction du jeu officiel : CLM-SYN-003 reprend la photo de CLM-SYN-001 (signal "
        "« photo déjà fournie », D-12). Le dossier de démonstration `data/sample-claim/` reprend "
        f"{o['sample_claim_files_also_in_official_claims']} fichier(s) des dossiers officiels : "
        "il est exclu de l'historique des photos.",
        "",
    ]
    for name in ("dev", "test"):
        if name not in r:
            continue
        s = r[name]
        out += [
            f"## Split généré `{name}` ({s['claims']} dossiers)",
            "",
            f"- Champs obligatoires manquants : {s['missing_required_fields'] or 'aucun'} "
            "(dossiers sans pièce jointe, par scénario : "
            f"{s['claims_without_attachments_by_scenario'] or 'aucun'}) ; "
            f"dates d'incident mal formées (perturbation voulue) : {len(s['malformed_incident_dates'])} ; "
            "pièces listées absentes du disque (perturbation voulue) : "
            f"{len(s['attachments_absent_on_disk'])}.",
            f"- Dossiers avec un motif de fraude : {s['fraud_patterns']} ; "
            f"dossiers avec une perturbation réservée au test : {s['held_out_cases']}.",
            f"- Fichiers identiques entre dossiers du même split : {s['files_shared_by_several_claims']}, "
            f"dont {s['shared_groups_all_uninformative']} ne contiennent que des pièces sans information "
            "propre au dossier (photo sans dommage ou inutilisable, devis illisible), rendues à l'identique.",
            "",
            _table(s["routes"], ("Routage attendu", "Dossiers")),
            "",
            _table(s["decisions"], ("Décision attendue", "Dossiers")),
            "",
            _table(s["scenarios"], ("Scénario", "Dossiers")),
            "",
            _table(s["perturbations"], ("Perturbation", "Dossiers")),
            "",
        ]
    if "leakage_dev_test" in r:
        lk = r["leakage_dev_test"]
        out += [
            "## Fuites entre dev et test",
            "",
            f"- Identifiants de dossier communs : {lk['shared_claim_ids']} ; polices communes : "
            f"{lk['shared_policy_ids']}.",
            f"- Pièces jointes identiques octet pour octet : {lk['byte_identical_attachments']}, dont "
            f"{lk['byte_identical_attachments_all_uninformative']} sans information propre au dossier "
            "(photo sans dommage ou inutilisable, devis illisible).",
            f"- Cas identiques (scénario, montant, dates) : {lk['identical_cases_scenario_amount_dates']}.",
            f"- Fichiers du jeu officiel présents dans les splits générés : "
            f"{lk['official_files_in_generated_splits']}.",
            f"- Dossiers test dont la description existe mot pour mot en dev : "
            f"{lk['test_claims_with_a_description_seen_in_dev']} (descriptions distinctes : "
            f"{lk['distinct_descriptions']['dev']} en dev, {lk['distinct_descriptions']['test']} en test). "
            "Attendu : les descriptions viennent de gabarits communs ; c'est une limite de réalisme, "
            "pas une fuite de labels (les labels dépendent du scénario latent, pas du texte).",
            "",
        ]
    out += ["## VehiDE", ""]
    v = r["vehide"]
    if v is None:
        out += ["_En attente de l'import des sorties Kaggle (`scripts/import_kaggle_outputs.py`)._", ""]
    else:
        out += [
            f"- Fichiers d'annotations : {v['annotation_files']} ; découpage : {v['split_policy']}.",
            f"- Classes : {', '.join(v['classes'])}.",
            f"- Régions ignorées (forme ou classe illisible) : {v['regions_skipped']} ; noms de fichier "
            f"présents dans les deux fichiers officiels : {v['filenames_in_both_official_splits']}.",
            f"- Orientation EXIF : {v['exif']['rotated_annotated_images']} images annotées tournées de 90° ; "
            f"repère des annotations : {v['exif']['frame']} (votes {v['exif']['box_fit_votes']}).",
            *_unreadable_lines(v.get("unreadable_images")),
            "",
            "| Split | Images | Boîtes | Sans boîte | Manquantes | Retirées (doublon du test) "
            "| Boîtes rognées |",
            "|---|---|---|---|---|---|---|",
        ]
        for name, s in v["splits"].items():
            out.append(
                f"| {name} | {s['images']} | {s['boxes']} | {s['images_without_boxes']} "
                f"| {s['images_missing']} "
                f"| {s.get('images_removed_as_test_duplicates', 0)} | {s['boxes_clipped']} |"
            )
        classes = v["classes"]
        out += ["", "| Classe | " + " | ".join(v["splits"]) + " |", "|---|" + "---|" * len(v["splits"])]
        for c in classes:
            out.append(
                f"| {c} | " + " | ".join(str(s["per_class"].get(c, 0)) for s in v["splits"].values()) + " |"
            )
        out.append("")
    return "\n".join(out)


def _unreadable_lines(block: dict[str, Any] | None) -> list[str]:
    """Unreadable VehiDE images (truncated or corrupt files), skipped by the conversion."""
    if block is None:
        return []
    lines = [
        "- Images illisibles ignorées (fichier tronqué ou corrompu, jamais chargées à moitié) : "
        f"{block['count']}."
    ]
    lines += [
        f"  - `{u['split']}` : `{u.get('source') or u.get('file')}` ({u['reason']})" for u in block["files"]
    ]
    return lines


def main() -> None:
    """Write ``results/data_quality.json`` and ``results/data_quality.md``."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = build()
    config.RESULTS_DIR.mkdir(exist_ok=True)
    (config.RESULTS_DIR / "data_quality.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8"
    )
    (config.RESULTS_DIR / "data_quality.md").write_text(to_markdown(report), encoding="utf-8")
    logger.info("Wrote results/data_quality.json and results/data_quality.md")


if __name__ == "__main__":
    main()
