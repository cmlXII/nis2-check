
import json

import pytest

from nis2check.flotte import analyser_flotte


def creer_resultat(
    asset_id,
    hostname,
    platform,
    collected_at,
    checks=None
):
    return {
        "schema_version": "1.0",
        "asset": {
            "asset_id": asset_id,
            "hostname": hostname,
            "platform": platform,
            "os_version": "Test OS",
        },
        "agent": {
            "version": "0.1.0"
        },
        "collected_at": collected_at,
        "checks": checks if checks is not None else [
            {
                "control_id": "SSH-001",
                "status": "ok",
                "severity": "high",
                "message": "SSH correctement configuré",
                "evidence": {"source": "test"},
            },
            {
                "control_id": "FIREWALL-001",
                "status": "echec",
                "severity": "critical",
                "message": "Pare-feu désactivé",
                "evidence": {"source": "test"},
            },
        ],
    }


def enregistrer(dossier, nom, resultat):
    chemin = dossier / nom
    chemin.write_text(
        json.dumps(resultat),
        encoding="utf-8"
    )
    return chemin


def test_analyse_parc_linux_windows(tmp_path):
    enregistrer(
        tmp_path,
        "linux.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-27T09:00:00Z",
        ),
    )

    enregistrer(
        tmp_path,
        "windows.json",
        creer_resultat(
            "PC-002",
            "poste-windows",
            "windows",
            "2026-11-27T10:00:00Z",
            checks=[
                {
                    "control_id": "SSH-001",
                    "status": "ok",
                    "severity": "high",
                    "message": "Contrôle réussi",
                    "evidence": {"source": "test"},
                }
            ],
        ),
    )

    rapport = analyser_flotte(tmp_path)

    assert rapport["nombre_machines"] == 2
    assert rapport["repartition_plateformes"] == {
        "linux": 1,
        "windows": 1,
    }
    assert rapport["score_global"] == 67
    assert rapport["taux_couverture_global"] == 100
    assert rapport["controles_problematiques"] == 1


def test_doublon_conserve_rapport_le_plus_recent(tmp_path):
    enregistrer(
        tmp_path,
        "ancien.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-26T09:00:00Z",
        ),
    )

    enregistrer(
        tmp_path,
        "recent.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-27T09:00:00Z",
            checks=[
                {
                    "control_id": "SSH-001",
                    "status": "ok",
                    "severity": "high",
                    "message": "Contrôle réussi",
                    "evidence": {"source": "test"},
                }
            ],
        ),
    )

    rapport = analyser_flotte(tmp_path)

    assert rapport["nombre_machines"] == 1
    assert rapport["nombre_doublons"] == 1
    assert rapport["score_global"] == 100
    assert rapport["machines"][0]["collected_at"] == (
        "2026-11-27T09:00:00Z"
    )


def test_rapport_invalide_ignore(tmp_path):
    enregistrer(
        tmp_path,
        "valide.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-27T09:00:00Z",
        ),
    )

    (tmp_path / "invalide.json").write_text(
        "{ JSON invalide",
        encoding="utf-8"
    )

    rapport = analyser_flotte(tmp_path)

    assert rapport["nombre_machines"] == 1
    assert rapport["nombre_rapports_invalides"] == 1
    assert len(rapport["fichiers_invalides"]) == 1


def test_parc_vide(tmp_path):
    rapport = analyser_flotte(tmp_path)

    assert rapport["nombre_machines"] == 0
    assert rapport["score_global"] is None
    assert rapport["taux_couverture_global"] is None
    assert rapport["machines"] == []
    assert rapport["actions_prioritaires"] == []


def test_dossier_inexistant():
    with pytest.raises(ValueError, match="Dossier introuvable"):
        analyser_flotte("dossier_inexistant_nis2")


def test_export_exclu_de_l_import(tmp_path):
    enregistrer(
        tmp_path,
        "linux.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-27T09:00:00Z",
        ),
    )

    sortie = tmp_path / "rapport_global.json"

    rapport = analyser_flotte(
        tmp_path,
        fichier_sortie=sortie,
    )

    assert rapport["nombre_fichiers"] == 1
    assert rapport["nombre_machines"] == 1


def test_analyse_flotte_enregistre_historique(tmp_path):
    dossier_rapports = tmp_path / "rapports"
    dossier_rapports.mkdir()

    dossier_historique = tmp_path / "historique"
    fichier_historique = dossier_historique / "historique.json"

    enregistrer(
        dossier_rapports,
        "ancien.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-26T09:00:00Z",
        ),
    )

    enregistrer(
        dossier_rapports,
        "recent.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-27T09:00:00Z",
        ),
    )

    rapport = analyser_flotte(
        dossier_rapports,
        fichier_historique=fichier_historique
    )

    assert rapport["nombre_machines"] == 1
    assert rapport["historique"]["actif"] is True
    assert rapport["historique"]["analyses_enregistrees"] == 2

    historique = json.loads(
        fichier_historique.read_text(encoding="utf-8")
    )

    assert len(historique["machines"]["PC-001"]["snapshots"]) == 2


def test_historique_exclu_des_rapports_importes(tmp_path):
    enregistrer(
        tmp_path,
        "linux.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-27T09:00:00Z",
        ),
    )

    fichier_historique = tmp_path / "historique.json"

    analyser_flotte(
        tmp_path,
        fichier_historique=fichier_historique
    )

    rapport = analyser_flotte(
        tmp_path,
        fichier_historique=fichier_historique
    )

    assert rapport["nombre_fichiers"] == 1
    assert rapport["nombre_rapports_invalides"] == 0
    assert rapport["historique"]["analyses_enregistrees"] == 0
    assert rapport["historique"]["doublons_ignores"] == 1


def test_historique_et_export_doivent_etre_differents(tmp_path):
    fichier = tmp_path / "rapport.json"

    with pytest.raises(
        ValueError,
        match="doivent être deux fichiers différents"
    ):
        analyser_flotte(
            tmp_path,
            fichier_sortie=fichier,
            fichier_historique=fichier
        )


def test_doublon_meme_date_conserve_dernier_fichier(tmp_path):
    enregistrer(
        tmp_path,
        "a.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-27T09:00:00Z",
        ),
    )

    enregistrer(
        tmp_path,
        "b.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-27T09:00:00Z",
            checks=[
                {
                    "control_id": "SSH-001",
                    "status": "echec",
                    "severity": "high",
                    "message": "Échec SSH",
                    "evidence": {"source": "test"},
                }
            ],
        ),
    )

    rapport = analyser_flotte(tmp_path)

    assert rapport["nombre_machines"] == 1
    assert rapport["nombre_doublons"] == 1
    assert rapport["machines"][0]["score_technique"] == 0
    assert rapport["machines"][0]["controles_reussis"] == 0


def test_deux_machines_conservees_independamment(tmp_path):
    enregistrer(
        tmp_path,
        "machine1.json",
        creer_resultat(
            "PC-001",
            "serveur-linux",
            "linux",
            "2026-11-27T09:00:00Z",
        ),
    )

    enregistrer(
        tmp_path,
        "machine2.json",
        creer_resultat(
            "PC-002",
            "poste-windows",
            "windows",
            "2026-11-27T09:00:00Z",
            checks=[
                {
                    "control_id": "FIREWALL-001",
                    "status": "ok",
                    "severity": "critical",
                    "message": "Pare-feu actif",
                    "evidence": {"source": "test"},
                }
            ],
        ),
    )

    rapport = analyser_flotte(tmp_path)

    assert rapport["nombre_machines"] == 2

    identifiants = {
        machine["asset"]["asset_id"]
        for machine in rapport["machines"]
    }

    assert identifiants == {"PC-001", "PC-002"}
