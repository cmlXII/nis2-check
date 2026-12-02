
from collections import defaultdict


STATUTS_PROBLEMATIQUES = {"echec", "attention"}
STATUTS_A_VERIFIER = {"non_verifie"}

ORDRE_SEVERITES = {
    "critical": 4,
    "high": 3,
    "medium": 2,
    "low": 1,
}


def comparer_machines(machines, asset_ids=None):
    """
    Compare toutes les machines ou une sélection d'équipements.

    Args:
        machines: liste des analyses issues du rapport global.
        asset_ids: liste facultative des identifiants à comparer.

    Returns:
        Dictionnaire contenant le classement, les indicateurs
        et les contrôles communs.
    """

    if not isinstance(machines, list):
        raise ValueError("La liste des machines est invalide.")

    machines_par_id = {}

    for machine in machines:
        asset = machine.get("asset", {})
        asset_id = asset.get("asset_id")

        if not asset_id:
            raise ValueError(
                "Une machine ne possède pas d'asset_id."
            )

        if asset_id in machines_par_id:
            raise ValueError(
                f"Identifiant de machine en double : {asset_id}"
            )

        machines_par_id[asset_id] = machine

    if asset_ids is None:
        selection = list(machines_par_id.values())
    else:
        if not isinstance(asset_ids, list):
            raise ValueError(
                "La sélection doit être une liste d'asset_id."
            )

        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError(
                "La sélection contient des identifiants en double."
            )

        inconnus = [
            asset_id for asset_id in asset_ids
            if asset_id not in machines_par_id
        ]

        if inconnus:
            raise ValueError(
                "Machines introuvables : " + ", ".join(inconnus)
            )

        selection = [
            machines_par_id[asset_id]
            for asset_id in asset_ids
        ]

    controles = defaultdict(list)

    for machine in selection:
        asset = machine["asset"]

        for controle in machine.get("controles", []):
            controle_id = controle["control_id"]

            controles[controle_id].append({
                "asset_id": asset["asset_id"],
                "hostname": asset["hostname"],
                "platform": asset["platform"],
                "status": controle["status"],
                "severity": controle["severity"],
                "message": controle["message"],
            })

    controles_communs = []

    for control_id, occurrences in controles.items():
        problemes = [
            occurrence for occurrence in occurrences
            if occurrence["status"] in STATUTS_PROBLEMATIQUES
        ]

        verifications = [
            occurrence for occurrence in occurrences
            if occurrence["status"] in STATUTS_A_VERIFIER
        ]

        if len(problemes) >= 2:
            controles_communs.append({
                "control_id": control_id,
                "type": "problematique",
                "nombre_machines": len(problemes),
                "severity": max(
                    (item["severity"] for item in problemes),
                    key=lambda severity: ORDRE_SEVERITES.get(
                        severity, 0
                    ),
                ),
                "machines": problemes,
            })

        elif len(verifications) >= 2:
            controles_communs.append({
                "control_id": control_id,
                "type": "non_verifie",
                "nombre_machines": len(verifications),
                "severity": max(
                    (item["severity"] for item in verifications),
                    key=lambda severity: ORDRE_SEVERITES.get(
                        severity, 0
                    ),
                ),
                "machines": verifications,
            })

    controles_communs.sort(
        key=lambda item: (
            -ORDRE_SEVERITES.get(item["severity"], 0),
            -item["nombre_machines"],
            item["control_id"],
        )
    )

    def classement_risque(machine):
        score = machine.get("score_technique")

        critiques = sum(
            1 for action in machine.get(
                "actions_correctives", []
            )
            if action.get("severity") == "critical"
        )

        return (
            score is None,
            score if score is not None else 101,
            -critiques,
            -machine.get("controles_problematiques", 0),
            machine["asset"]["asset_id"],
        )

    classement = sorted(selection, key=classement_risque)

    scores = [
        machine["score_technique"]
        for machine in selection
        if machine.get("score_technique") is not None
    ]

    couvertures = [
        machine["taux_couverture"]
        for machine in selection
        if machine.get("taux_couverture") is not None
    ]

    return {
        "nombre_machines": len(selection),
        "nombre_scores_disponibles": len(scores),
        "score_moyen": (
            round(sum(scores) / len(scores))
            if scores else None
        ),
        "couverture_moyenne": (
            round(sum(couvertures) / len(couvertures))
            if couvertures else None
        ),
        "machines": classement,
        "controles_communs": controles_communs,
    }
