"""Recette et bascule versionnée d'un livrable Qlik dans le simulateur local."""

import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory


VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
EVIDENCE_SCOPE = "simulation_locale"
PAYLOAD_FILE = "kpis_iard.csv"
REPORT_FILE = "recette.json"
MANIFEST_FILE = "manifest.json"


def sha256_hex(data: bytes) -> str:
    return sha256(data).hexdigest()


def read_object(data: bytes, name: str) -> dict:
    try:
        value = json.loads(data)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{name} est illisible.") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{name} doit contenir un objet JSON.")
    return value


def json_bytes(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def verify_report(report_data: bytes, payload_data: bytes, expected_snapshot: date) -> dict:
    report = read_object(report_data, "Le rapport de recette")
    if report.get("snapshot") != expected_snapshot.isoformat():
        raise ValueError("La date d'arrêté de la recette diffère de la date attendue.")
    if not payload_data.strip() or report.get("payload_sha256") != sha256_hex(payload_data):
        raise ValueError("L'empreinte du CSV ne correspond pas au livrable testé.")

    rows = report.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Le rapport ne contient aucun résultat de recette.")
    failed = []
    for row in rows:
        if not isinstance(row, dict) or not {"scenario", "metric", "status", "expected", "actual"} <= row.keys():
            raise ValueError("Une ligne de recette est incomplète.")
        if row["status"] != "PASS" or row["expected"] != row["actual"]:
            failed.append(f"{row['scenario']} / {row['metric']}")
    if failed:
        preview = ", ".join(failed[:5])
        raise ValueError(f"{len(failed)} contrôle(s) bloquant(s) : {preview}.")
    return report


def assess(report_data: bytes, payload_data: bytes, expected_snapshot: date, *,
           now: datetime | None = None, max_age_hours: float = 48) -> dict:
    report = verify_report(report_data, payload_data, expected_snapshot)
    if not math.isfinite(max_age_hours) or not 0 < max_age_hours <= 8760:
        raise ValueError("La durée de validité doit être comprise entre 0 et 8760 heures.")
    try:
        generated_at = datetime.fromisoformat(report.get("generated_at", ""))
    except (TypeError, ValueError) as exc:
        raise ValueError("L'horodatage de la recette est absent ou invalide.") from exc
    if generated_at.tzinfo is None:
        raise ValueError("L'horodatage de la recette doit inclure son fuseau horaire.")
    age = (now or datetime.now(timezone.utc)) - generated_at
    if not -timedelta(minutes=5) <= age <= timedelta(hours=max_age_hours):
        raise ValueError("La recette est expirée ou datée dans le futur.")
    return {
        "decision": "GO", "scope": EVIDENCE_SCOPE, "snapshot": expected_snapshot.isoformat(),
        "checks": len(report["rows"]), "payload_sha256": report["payload_sha256"],
    }


def release_path(state_dir: Path, version: str) -> Path:
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ValueError("L'identifiant de version est invalide.")
    return state_dir / "versions" / version


def verify_release(target: Path) -> tuple[dict, str]:
    manifest_data = (target / MANIFEST_FILE).read_bytes()
    manifest = read_object(manifest_data, "Le manifeste de version")
    report_data = (target / REPORT_FILE).read_bytes()
    payload_data = (target / PAYLOAD_FILE).read_bytes()
    if (manifest.get("version") != target.name or manifest.get("scope") != EVIDENCE_SCOPE
            or manifest.get("report_sha256") != sha256_hex(report_data)
            or manifest.get("payload_sha256") != sha256_hex(payload_data)):
        raise ValueError("L'intégrité de la version n'est pas vérifiée.")
    try:
        snapshot = date.fromisoformat(manifest.get("snapshot", ""))
    except (TypeError, ValueError) as exc:
        raise ValueError("La date d'arrêté du manifeste est invalide.") from exc
    verify_report(report_data, payload_data, snapshot)
    return manifest, sha256_hex(manifest_data)


def status(state_dir: Path) -> dict:
    pointer = state_dir / "active.json"
    if not pointer.exists():
        return {"status": "EMPTY", "scope": EVIDENCE_SCOPE}
    active = read_object(pointer.read_bytes(), "Le pointeur de version active")
    manifest, manifest_sha256 = verify_release(release_path(state_dir, active.get("version", "")))
    if not active.get("manifest_sha256") == manifest_sha256 or active.get("snapshot") != manifest["snapshot"]:
        raise ValueError("Le pointeur de version active ne correspond pas au manifeste.")
    return {"status": "ACTIVE", "scope": EVIDENCE_SCOPE, **active}


def activate(state_dir: Path, target: Path, reviewer: str, action: str) -> dict:
    if not reviewer.strip():
        raise ValueError("Le nom du responsable de la recette est obligatoire.")
    manifest, manifest_sha256 = verify_release(target)
    active = {
        "version": target.name, "snapshot": manifest["snapshot"], "manifest_sha256": manifest_sha256,
        "reviewer": reviewer.strip(), "action": action, "at": datetime.now(timezone.utc).isoformat(),
    }
    with TemporaryDirectory(dir=state_dir, prefix=".activation-") as temporary:
        scratch = Path(temporary) / "active.json"
        with scratch.open("wb") as handle:
            handle.write(json_bytes(active))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(scratch, state_dir / "active.json")
    return {"status": "ACTIVE", "scope": EVIDENCE_SCOPE, **active}


def publish(state_dir: Path, version: str, reviewer: str, report_data: bytes, payload_data: bytes,
            expected_snapshot: date, *, max_age_hours: float = 48) -> dict:
    target = release_path(state_dir, version)
    if not reviewer.strip():
        raise ValueError("Le nom du responsable de la recette est obligatoire.")

    def reuse_version() -> dict:
        stamped, _ = verify_release(target)
        if (stamped["snapshot"] != expected_snapshot.isoformat() or stamped["payload_sha256"] != sha256_hex(payload_data)
                or stamped["report_sha256"] != sha256_hex(report_data)):
            raise ValueError("Une autre recette ou un autre CSV occupe déjà cet identifiant de version.")
        active = status(state_dir)
        if active.get("version") == version:
            return active
        assess(report_data, payload_data, expected_snapshot, max_age_hours=max_age_hours)
        return activate(state_dir, target, reviewer, "publish")

    if target.exists():
        return reuse_version()
    evidence = assess(report_data, payload_data, expected_snapshot, max_age_hours=max_age_hours)
    manifest = {"version": version, "report_sha256": sha256_hex(report_data), **evidence}
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".candidate-") as temporary:
        stage = Path(temporary)
        (stage / PAYLOAD_FILE).write_bytes(payload_data)
        (stage / REPORT_FILE).write_bytes(report_data)
        (stage / MANIFEST_FILE).write_bytes(json_bytes(manifest))
        try:
            stage.rename(target)
        except OSError:
            if target.exists():
                return reuse_version()
            raise
    return activate(state_dir, target, reviewer, "publish")


def rollback(state_dir: Path, version: str, reviewer: str) -> dict:
    return activate(state_dir, release_path(state_dir, version), reviewer, "rollback")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("assess", help="Évaluer une recette et son CSV.")
    release = commands.add_parser("publish", help="Simuler la publication d'une version validée.")
    current = commands.add_parser("status", help="Afficher la version active et vérifier son intégrité.")
    revert = commands.add_parser("rollback", help="Restaurer une version immuable déjà examinée.")
    for command in (check, release):
        command.add_argument("--report", type=Path, default=Path("reports/recette.json"))
        command.add_argument("--payload", type=Path, default=Path("data/qlik/kpis_iard.csv"))
        command.add_argument("--expected-snapshot", type=date.fromisoformat, required=True)
        command.add_argument("--max-age-hours", type=float, default=48)
    for command in (release, current, revert):
        command.add_argument("--state-dir", type=Path, default=Path(".release"))
    for command in (release, revert):
        command.add_argument("--version", required=True)
        command.add_argument("--reviewer", required=True)
    return parser.parse_args()


def main() -> int:
    options = parse_args()
    try:
        if options.command == "status":
            outcome = status(options.state_dir)
        elif options.command == "rollback":
            outcome = rollback(options.state_dir, options.version, options.reviewer)
        else:
            report, payload = options.report.read_bytes(), options.payload.read_bytes()
            if options.command == "assess":
                outcome = assess(report, payload, options.expected_snapshot, max_age_hours=options.max_age_hours)
            else:
                outcome = publish(options.state_dir, options.version, options.reviewer, report, payload,
                                  options.expected_snapshot, max_age_hours=options.max_age_hours)
    except (OSError, ValueError) as exc:
        print(json.dumps({"decision": "NO_GO", "scope": EVIDENCE_SCOPE, "reason": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
