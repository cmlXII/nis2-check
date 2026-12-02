
import json

import pytest

from nis2check.historique import (
    enregistrer_analyse,
    lire_historique,
    comparer_analyses,
    obtenir_historique_machine,
)


def creer_rapport(date, statut="echec"):
    return {
        "schema_version": "1.0",
        "asset": {
            "asset_id": "PC-001",
            "hostname": "serveur-test",
            "platform": "linux",
            "os_version": "Debian 12",
        },
        "agent": {
            "version": "0.1.0",
        },
        "collected_at": date,
        "checks": [
            {
                "control_id": "FIREWALL-001",
                "status": statut,
                "severity": "high",
                "message": "Vérification du pare-feu",
                "evidence": {"source": "test"},
            }
        ],
    }


def creer_fichier_rapport(tmp_path, rapport, nom):
    fichier = tmp_path / nom
    fichier.write_text(
        json.dumps(rapport),
        encoding="utf-8"
    )
    return fichier


def test_enregistrer_premiere_analyse(tmp_path):
    rapport = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-27T10:00:00Z"),
        "rapport.json"
    )

    historique = tmp_path / "historique.json"

    resultat = enregistrer_analyse(rapport, historique)

    assert resultat["enregistre"] is True
    assert resultat["nombre_analyses"] == 1
    assert historique.exists()


def test_refuser_un_doublon(tmp_path):
    rapport = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-27T10:00:00Z"),
        "rapport.json"
    )

    historique = tmp_path / "historique.json"

    enregistrer_analyse(rapport, historique)
    resultat = enregistrer_analyse(rapport, historique)

    assert resultat["enregistre"] is False
    assert resultat["raison"] == "diagnostic_deja_present"


def test_conserver_plusieurs_analyses(tmp_path):
    historique = tmp_path / "historique.json"

    premier = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-25T10:00:00Z"),
        "premier.json"
    )

    deuxieme = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-27T10:00:00Z", "ok"),
        "deuxieme.json"
    )

    enregistrer_analyse(premier, historique)
    resultat = enregistrer_analyse(deuxieme, historique)

    assert resultat["nombre_analyses"] == 2

    analyses = obtenir_historique_machine(historique, "PC-001")

    assert len(analyses) == 2


def test_classer_analyses_chronologiquement(tmp_path):
    historique = tmp_path / "historique.json"

    ancien = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-25T10:00:00Z"),
        "ancien.json"
    )

    recent = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-27T10:00:00Z"),
        "recent.json"
    )

    enregistrer_analyse(recent, historique)
    enregistrer_analyse(ancien, historique)

    analyses = obtenir_historique_machine(historique, "PC-001")

    assert analyses[0]["collected_at"] == "2026-11-25T10:00:00Z"
    assert analyses[1]["collected_at"] == "2026-11-27T10:00:00Z"


def test_detecter_une_amelioration():
    ancienne = creer_rapport("2026-11-25T10:00:00Z", "echec")
    recente = creer_rapport("2026-11-27T10:00:00Z", "ok")

    resultat = comparer_analyses(ancienne, recente)

    assert len(resultat["ameliorations"]) == 1
    assert len(resultat["degradations"]) == 0


def test_detecter_une_degradation():
    ancienne = creer_rapport("2026-11-25T10:00:00Z", "ok")
    recente = creer_rapport("2026-11-27T10:00:00Z", "echec")

    resultat = comparer_analyses(ancienne, recente)

    assert len(resultat["degradations"]) == 1
    assert len(resultat["ameliorations"]) == 0


def test_historique_machine_introuvable(tmp_path):
    historique = tmp_path / "historique.json"
    historique.write_text(
        json.dumps({"machines": {}}),
        encoding="utf-8"
    )

    with pytest.raises(ValueError):
        obtenir_historique_machine(historique, "PC-INEXISTANT")


def test_historique_inexistant(tmp_path):
    historique = lire_historique(
        tmp_path / "historique_inexistant.json"
    )

    assert historique == {"machines": {}}


def test_conserver_deux_analyses_differentes_meme_date(tmp_path):
    historique = tmp_path / "historique.json"

    premier = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-27T10:00:00Z", "echec"),
        "premier.json"
    )

    deuxieme = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-27T10:00:00Z", "ok"),
        "deuxieme.json"
    )

    enregistrer_analyse(premier, historique)
    resultat = enregistrer_analyse(deuxieme, historique)

    analyses = obtenir_historique_machine(historique, "PC-001")

    assert resultat["enregistre"] is True
    assert len(analyses) == 2


def test_gerer_les_fuseaux_horaires(tmp_path):
    historique = tmp_path / "historique.json"

    premier = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-27T12:00:00+02:00"),
        "premier.json"
    )

    deuxieme = creer_fichier_rapport(
        tmp_path,
        creer_rapport("2026-11-27T11:00:00Z"),
        "deuxieme.json"
    )

    enregistrer_analyse(deuxieme, historique)
    enregistrer_analyse(premier, historique)

    analyses = obtenir_historique_machine(historique, "PC-001")

    assert analyses[0]["collected_at"] == "2026-11-27T12:00:00+02:00"
    assert analyses[1]["collected_at"] == "2026-11-27T11:00:00Z"


def test_refuser_un_historique_json_corrompu(tmp_path):
    historique = tmp_path / "historique.json"
    historique.write_text(
        "{ fichier invalide ",
        encoding="utf-8"
    )

    with pytest.raises(ValueError):
        lire_historique(historique)

def test_detecter_amelioration_depuis_attention():
    ancienne = creer_rapport("2026-11-25T10:00:00Z", "attention")
    recente = creer_rapport("2026-11-27T10:00:00Z", "ok")

    resultat = comparer_analyses(ancienne, recente)

    assert len(resultat["ameliorations"]) == 1
    assert len(resultat["degradations"]) == 0


def test_detecter_un_nouveau_controle():
    ancienne = creer_rapport("2026-11-25T10:00:00Z")
    recente = creer_rapport("2026-11-27T10:00:00Z")

    recente["checks"].append({
        "control_id": "SSH-001",
        "status": "ok",
        "severity": "high",
        "message": "Vérification SSH",
        "evidence": {"source": "test"}
    })

    resultat = comparer_analyses(ancienne, recente)

    assert len(resultat["autres_changements"]) == 1
    assert resultat["autres_changements"][0]["type"] == "nouveau_controle"


def test_detecter_un_controle_absent():
    ancienne = creer_rapport("2026-11-25T10:00:00Z")
    recente = creer_rapport("2026-11-27T10:00:00Z")

    ancienne["checks"].append({
        "control_id": "SSH-001",
        "status": "ok",
        "severity": "high",
        "message": "Vérification SSH",
        "evidence": {"source": "test"}
    })

    resultat = comparer_analyses(ancienne, recente)

    assert len(resultat["autres_changements"]) == 1
    assert resultat["autres_changements"][0]["type"] == "controle_absent"


def test_aucun_changement_si_statut_identique():
    ancienne = creer_rapport("2026-11-25T10:00:00Z", "ok")
    recente = creer_rapport("2026-11-27T10:00:00Z", "ok")

    resultat = comparer_analyses(ancienne, recente)

    assert resultat["ameliorations"] == []
    assert resultat["degradations"] == []
    assert resultat["autres_changements"] == []
