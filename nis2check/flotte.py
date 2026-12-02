
import argparse
import json
import sys

from collections import Counter
from datetime import datetime
from pathlib import Path

from nis2check.normalisation import charger_resultat_agent
from nis2check.analyse_agents import analyser_agent
from nis2check.historique import enregistrer_analyse


SEVERITES = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


def convertir_date(date):
    return datetime.fromisoformat(
        date.replace("Z", "+00:00")
    )


def analyser_flotte(
    dossier,
    fichier_sortie=None,
    fichier_historique=None
):
    dossier = Path(dossier)

    if not dossier.exists():
        raise ValueError(
            f"Dossier introuvable : {dossier}"
        )

    if not dossier.is_dir():
        raise ValueError(
            f"Le chemin indiqué n'est pas un dossier : {dossier}"
        )

    sortie = (
        Path(fichier_sortie).resolve()
        if fichier_sortie else None
    )

    historique = (
        Path(fichier_historique).resolve()
        if fichier_historique else None
    )

    if sortie is not None and sortie == historique:
        raise ValueError(
            "Le rapport global et le fichier historique "
            "doivent être deux fichiers différents."
        )

    fichiers = sorted(
        fichier for fichier in dossier.glob("*.json")
        if fichier.is_file()
        and (sortie is None or fichier.resolve() != sortie)
        and (historique is None or fichier.resolve() != historique)
    )

    machines = {}
    fichiers_invalides = []
    doublons = []

    analyses_enregistrees = 0
    doublons_historique = 0

    for fichier in fichiers:
        try:
            resultat = charger_resultat_agent(fichier)
            analyse = analyser_agent(resultat)

            asset_id = resultat["asset"]["asset_id"]
            date_collecte = resultat["collected_at"]
            date = convertir_date(date_collecte)

        except (ValueError, OSError) as erreur:
            fichiers_invalides.append({
                "fichier": str(fichier),
                "erreur": str(erreur),
            })
            continue

        # Enregistrement facultatif dans l'historique.
        # Une erreur d'historique interrompt l'analyse
        # au lieu de classer le rapport comme invalide.
        if historique is not None:
            resultat_historique = enregistrer_analyse(
                fichier,
                historique
            )

            if resultat_historique["enregistre"]:
                analyses_enregistrees += 1
            else:
                doublons_historique += 1

        nouvelle_machine = {
            "date": date,
            "fichier": str(fichier),
            "collected_at": date_collecte,
            "analyse": analyse,
        }

        if asset_id not in machines:
            machines[asset_id] = nouvelle_machine
            continue

        ancienne_machine = machines[asset_id]

        if date >= ancienne_machine["date"]:
            fichier_ecarte = ancienne_machine["fichier"]
            machines[asset_id] = nouvelle_machine
            fichier_conserve = str(fichier)
        else:
            fichier_ecarte = str(fichier)
            fichier_conserve = ancienne_machine["fichier"]

        doublons.append({
            "asset_id": asset_id,
            "fichier_conserve": fichier_conserve,
            "fichier_ecarte": fichier_ecarte,
        })

    analyses = [
        {
            "collected_at": machine["collected_at"],
            **machine["analyse"],
        }
        for machine in machines.values()
    ]

    total_controles = sum(
        machine["total_controles"]
        for machine in analyses
    )

    controles_evalues = sum(
        machine["controles_evalues"]
        for machine in analyses
    )

    controles_reussis = sum(
        machine["controles_reussis"]
        for machine in analyses
    )

    controles_applicables = sum(
        machine["total_controles"]
        - machine["controles_ignores"]
        - machine["controles_non_applicables"]
        for machine in analyses
    )

    score_global = (
        round(controles_reussis / controles_evalues * 100)
        if controles_evalues else None
    )

    couverture_globale = (
        round(controles_evalues / controles_applicables * 100)
        if controles_applicables else None
    )

    plateformes = Counter(
        machine["asset"]["platform"]
        for machine in analyses
    )

    statuts = Counter()
    severites = Counter()

    actions_prioritaires = []

    for machine in analyses:
        statuts.update(machine["statuts"])
        severites.update(machine["severites"])

        for action in machine["actions_correctives"]:
            actions_prioritaires.append({
                "asset_id": machine["asset"]["asset_id"],
                "hostname": machine["asset"]["hostname"],
                **action,
            })

    actions_prioritaires.sort(
        key=lambda action: (
            -SEVERITES[action["severity"]],
            action["asset_id"],
            action["control_id"],
        )
    )

    def niveau_risque(machine):
        score = machine["score_technique"]

        actions_critiques = sum(
            1 for action in machine["actions_correctives"]
            if action["severity"] == "critical"
        )

        return (
            score is None,
            score if score is not None else 101,
            -actions_critiques,
            -machine["controles_problematiques"],
            machine["asset"]["asset_id"],
        )

    analyses.sort(key=niveau_risque)

    rapport = {
        "nombre_fichiers": len(fichiers),
        "nombre_rapports_invalides": len(fichiers_invalides),
        "nombre_doublons": len(doublons),
        "nombre_machines": len(analyses),
        "repartition_plateformes": dict(plateformes),
        "score_global": score_global,
        "taux_couverture_global": couverture_globale,
        "total_controles": total_controles,
        "controles_evalues": controles_evalues,
        "controles_reussis": controles_reussis,
        "controles_problematiques": sum(
            machine["controles_problematiques"]
            for machine in analyses
        ),
        "statuts": dict(statuts),
        "severites": dict(severites),
        "machines": analyses,
        "actions_prioritaires": actions_prioritaires,
        "fichiers_invalides": fichiers_invalides,
        "doublons": doublons,
    }

    if historique is not None:
        rapport["historique"] = {
            "actif": True,
            "fichier": str(historique),
            "analyses_enregistrees": analyses_enregistrees,
            "doublons_ignores": doublons_historique,
        }

    return rapport


def main():
    parser = argparse.ArgumentParser(
        description="Gestion et analyse du parc informatique NIS2-Check."
    )

    parser.add_argument(
        "dossier",
        help="Dossier contenant les rapports JSON des agents."
    )

    parser.add_argument(
        "-o",
        "--output",
        help="Chemin du rapport JSON global à générer."
    )

    parser.add_argument(
        "--history",
        help="Chemin du fichier JSON conservant l'historique des analyses."
    )

    args = parser.parse_args()

    try:
        rapport = analyser_flotte(
            args.dossier,
            args.output,
            args.history
        )

        contenu = json.dumps(
            rapport,
            indent=2,
            ensure_ascii=False
        )

        if args.output:
            chemin = Path(args.output)
            chemin.parent.mkdir(
                parents=True,
                exist_ok=True
            )
            chemin.write_text(
                contenu + "\n",
                encoding="utf-8"
            )
            print(f"Rapport du parc généré : {chemin}")
        else:
            print(contenu)

        if rapport.get("historique"):
            print(
                "Analyses enregistrées dans l'historique : "
                f"{rapport['historique']['analyses_enregistrees']}"
            )
            print(
                "Doublons historiques ignorés : "
                f"{rapport['historique']['doublons_ignores']}"
            )

    except (ValueError, OSError) as erreur:
        print(f"ERREUR : {erreur}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
