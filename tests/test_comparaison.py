
import pytest

from nis2check.comparaison import comparer_machines


def creer_machine(
    asset_id,
    hostname,
    score,
    couverture,
    controles,
    problemes=0,
    actions=None,
):
    return {
        "asset": {
            "asset_id": asset_id,
            "hostname": hostname,
            "platform": "linux",
        },
        "score_technique": score,
        "taux_couverture": couverture,
        "controles_problematiques": problemes,
        "controles": controles,
        "actions_correctives": actions or [],
    }


def creer_controle(
    control_id,
    status,
    severity="high",
    message="Contrôle de test",
):
    return {
        "control_id": control_id,
        "status": status,
        "severity": severity,
        "message": message,
    }


@pytest.fixture
def parc_test():
    return [
        creer_machine(
            "PC-001",
            "serveur-linux",
            40,
            100,
            [
                creer_controle("SSH-001", "attention"),
                creer_controle(
                    "FIREWALL-001", "non_verifie", "critical"
                ),
            ],
            problemes=1,
        ),
        creer_machine(
            "PC-002",
            "poste-windows",
            80,
            90,
            [
                creer_controle("SSH-001", "echec"),
                creer_controle(
                    "FIREWALL-001", "non_verifie", "critical"
                ),
            ],
            problemes=1,
        ),
        creer_machine(
            "PC-003",
            "poste-bureau",
            100,
            100,
            [
                creer_controle("SSH-001", "ok"),
            ],
        ),
    ]


def test_comparaison_tout_le_parc(parc_test):
    resultat = comparer_machines(parc_test)

    assert resultat["nombre_machines"] == 3
    assert resultat["score_moyen"] == 73
    assert resultat["couverture_moyenne"] == 97


def test_selection_libre(parc_test):
    resultat = comparer_machines(
        parc_test,
        ["PC-001", "PC-003"],
    )

    assert resultat["nombre_machines"] == 2

    identifiants = [
        machine["asset"]["asset_id"]
        for machine in resultat["machines"]
    ]

    assert set(identifiants) == {"PC-001", "PC-003"}


def test_classement_par_vulnerabilite(parc_test):
    resultat = comparer_machines(parc_test)

    identifiants = [
        machine["asset"]["asset_id"]
        for machine in resultat["machines"]
    ]

    assert identifiants == ["PC-001", "PC-002", "PC-003"]


def test_detection_controles_problematiques_communs(parc_test):
    resultat = comparer_machines(parc_test)

    communs = resultat["controles_communs"]

    assert any(
        controle["control_id"] == "SSH-001"
        and controle["type"] == "problematique"
        for controle in communs
    )


def test_detection_controles_non_verifies_communs(parc_test):
    resultat = comparer_machines(parc_test)

    communs = resultat["controles_communs"]

    assert any(
        controle["control_id"] == "FIREWALL-001"
        and controle["type"] == "non_verifie"
        for controle in communs
    )


def test_machine_inconnue_refusee(parc_test):
    with pytest.raises(ValueError, match="Machines introuvables"):
        comparer_machines(parc_test, ["INCONNUE"])


def test_selection_dupliquee_refusee(parc_test):
    with pytest.raises(ValueError, match="identifiants en double"):
        comparer_machines(parc_test, ["PC-001", "PC-001"])


def test_parc_vide():
    resultat = comparer_machines([])

    assert resultat["nombre_machines"] == 0
    assert resultat["score_moyen"] is None
    assert resultat["couverture_moyenne"] is None
    assert resultat["machines"] == []
    assert resultat["controles_communs"] == []


def test_scores_indisponibles():
    machines = [
        creer_machine("PC-001", "machine-a", None, None, []),
        creer_machine("PC-002", "machine-b", None, None, []),
    ]

    resultat = comparer_machines(machines)

    assert resultat["score_moyen"] is None
    assert resultat["couverture_moyenne"] is None
    assert resultat["nombre_scores_disponibles"] == 0


def test_liste_machines_invalide():
    with pytest.raises(ValueError, match="liste des machines"):
        comparer_machines(None)


def test_asset_id_manquant():
    machines = [{"asset": {}, "controles": []}]

    with pytest.raises(ValueError, match="asset_id"):
        comparer_machines(machines)


def test_asset_id_duplique():
    machine = creer_machine("PC-001", "machine-a", 50, 100, [])

    with pytest.raises(ValueError, match="Identifiant.*double"):
        comparer_machines([machine, machine])
