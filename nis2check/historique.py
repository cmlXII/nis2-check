
import json
from datetime import datetime
from pathlib import Path

from nis2check.normalisation import charger_resultat_agent


def convertir_date(date):
    """Convertit une date ISO 8601 en date comparable."""
    try:
        resultat = datetime.fromisoformat(
            date.replace("Z", "+00:00")
        )
    except (ValueError, AttributeError) as erreur:
        raise ValueError(
            f"Date de collecte invalide : {date}"
        ) from erreur

    if resultat.tzinfo is None:
        raise ValueError(
            "La date de collecte doit contenir un fuseau horaire."
        )

    return resultat


def lire_historique(chemin):
    """Charge l'historique depuis un fichier JSON."""
    chemin = Path(chemin)

    if not chemin.exists():
        return {"machines": {}}

    try:
        with chemin.open(encoding="utf-8") as fichier:
            historique = json.load(fichier)
    except json.JSONDecodeError as erreur:
        raise ValueError(
            f"Fichier d'historique JSON invalide : {erreur}"
        ) from erreur
    except OSError as erreur:
        raise ValueError(
            f"Impossible de lire l'historique : {erreur}"
        ) from erreur

    if (
        not isinstance(historique, dict)
        or not isinstance(historique.get("machines"), dict)
    ):
        raise ValueError("Structure d'historique invalide.")

    for asset_id, machine in historique["machines"].items():
        if (
            not isinstance(machine, dict)
            or not isinstance(machine.get("asset"), dict)
            or not isinstance(machine.get("snapshots"), list)
        ):
            raise ValueError(
                f"Historique invalide pour la machine : {asset_id}"
            )

    return historique


def sauvegarder_historique(historique, chemin):
    """Sauvegarde l'historique de manière atomique."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)

    temporaire = chemin.with_suffix(chemin.suffix + ".tmp")

    try:
        temporaire.write_text(
            json.dumps(
                historique,
                indent=2,
                ensure_ascii=False
            ) + "\n",
            encoding="utf-8"
        )
        temporaire.replace(chemin)
    except OSError as erreur:
        raise ValueError(
            f"Impossible de sauvegarder l'historique : {erreur}"
        ) from erreur
    finally:
        if temporaire.exists():
            temporaire.unlink()


def meme_diagnostic(snapshot, resultat):
    """Détecte un diagnostic identique, indépendamment du fuseau horaire."""
    if convertir_date(snapshot["collected_at"]) != convertir_date(
        resultat["collected_at"]
    ):
        return False

    ancien = {
        cle: valeur
        for cle, valeur in snapshot.items()
        if cle != "collected_at"
    }

    nouveau = {
        cle: valeur
        for cle, valeur in resultat.items()
        if cle != "collected_at"
    }

    return ancien == nouveau


def enregistrer_analyse(rapport, chemin_historique):
    """Valide et enregistre un nouveau diagnostic."""
    resultat = charger_resultat_agent(rapport)

    asset_id = resultat["asset"]["asset_id"]
    convertir_date(resultat["collected_at"])

    historique = lire_historique(chemin_historique)

    machine = historique["machines"].setdefault(
        asset_id,
        {
            "asset": resultat["asset"],
            "snapshots": []
        }
    )

    for snapshot in machine["snapshots"]:
        if meme_diagnostic(snapshot, resultat):
            return {
                "enregistre": False,
                "raison": "diagnostic_deja_present",
                "asset_id": asset_id
            }

    machine["asset"] = resultat["asset"]
    machine["snapshots"].append(resultat)

    machine["snapshots"].sort(
        key=lambda snapshot: convertir_date(
            snapshot["collected_at"]
        )
    )

    sauvegarder_historique(
        historique,
        chemin_historique
    )

    return {
        "enregistre": True,
        "asset_id": asset_id,
        "nombre_analyses": len(machine["snapshots"])
    }


def comparer_analyses(ancienne, recente):
    """Compare deux diagnostics d'une même machine."""
    if ancienne["asset"]["asset_id"] != recente["asset"]["asset_id"]:
        raise ValueError(
            "Impossible de comparer deux machines différentes."
        )

    if convertir_date(ancienne["collected_at"]) > convertir_date(
        recente["collected_at"]
    ):
        raise ValueError(
            "Le diagnostic récent est antérieur à l'ancien."
        )

    anciens_controles = {
        controle["control_id"]: controle
        for controle in ancienne["checks"]
    }

    nouveaux_controles = {
        controle["control_id"]: controle
        for controle in recente["checks"]
    }

    ameliorations = []
    degradations = []
    changements = []

    for control_id in sorted(
        anciens_controles.keys() | nouveaux_controles.keys()
    ):
        ancien = anciens_controles.get(control_id)
        nouveau = nouveaux_controles.get(control_id)

        if ancien is None:
            changements.append({
                "control_id": control_id,
                "type": "nouveau_controle",
                "nouveau_statut": nouveau["status"]
            })
            continue

        if nouveau is None:
            changements.append({
                "control_id": control_id,
                "type": "controle_absent",
                "ancien_statut": ancien["status"]
            })
            continue

        ancien_statut = ancien["status"]
        nouveau_statut = nouveau["status"]

        if ancien_statut == nouveau_statut:
            continue

        changement = {
            "control_id": control_id,
            "ancien_statut": ancien_statut,
            "nouveau_statut": nouveau_statut
        }

        if (
            ancien_statut in {"echec", "attention", "non_verifie"}
            and nouveau_statut == "ok"
        ):
            ameliorations.append(changement)
        elif (
            ancien_statut == "ok"
            and nouveau_statut in {"echec", "attention", "non_verifie"}
        ):
            degradations.append(changement)
        else:
            changements.append(changement)

    return {
        "asset_id": recente["asset"]["asset_id"],
        "ancienne_date": ancienne["collected_at"],
        "nouvelle_date": recente["collected_at"],
        "ameliorations": ameliorations,
        "degradations": degradations,
        "autres_changements": changements
    }


def obtenir_historique_machine(chemin_historique, asset_id):
    """Récupère les diagnostics d'une machine."""
    historique = lire_historique(chemin_historique)
    machine = historique["machines"].get(asset_id)

    if machine is None:
        raise ValueError(
            f"Aucun historique trouvé pour la machine : {asset_id}"
        )

    return machine["snapshots"]
