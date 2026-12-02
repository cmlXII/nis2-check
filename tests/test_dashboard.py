
from nis2check.dashboard import generer_dashboard, risk_level


def rapport_test():
    return {
        "nombre_machines": 2,
        "score_global": 50,
        "taux_couverture_global": 100,
        "controles_problematiques": 1,
        "nombre_rapports_invalides": 0,
        "nombre_doublons": 0,
        "repartition_plateformes": {
            "linux": 1,
            "windows": 1,
        },
        "machines": [
            {
                "asset": {
                    "asset_id": "PC-001",
                    "hostname": "serveur-linux",
                    "platform": "linux",
                },
                "score_technique": 0,
                "taux_couverture": 100,
                "controles_problematiques": 1,
                "collected_at": "2026-11-27T10:00:00Z",
            },
            {
                "asset": {
                    "asset_id": "PC-002",
                    "hostname": "poste-windows",
                    "platform": "windows",
                },
                "score_technique": 100,
                "taux_couverture": 100,
                "controles_problematiques": 0,
                "collected_at": "2026-11-27T10:00:00Z",
            },
        ],
        "actions_prioritaires": [
            {
                "hostname": "serveur-linux",
                "asset_id": "PC-001",
                "control_id": "FIREWALL-001",
                "severity": "critical",
                "message": "Pare-feu désactivé",
            }
        ],
    }


def test_generation_html():
    html = generer_dashboard(rapport_test())

    assert "<!doctype html>" in html
    assert "NIS2-Check" in html
    assert "serveur-linux" in html
    assert "poste-windows" in html


def test_affichage_score_global():
    html = generer_dashboard(rapport_test())

    assert "50%" in html
    assert "100%" in html


def test_affichage_actions_correctives():
    html = generer_dashboard(rapport_test())

    assert "FIREWALL-001" in html
    assert "Pare-feu désactivé" in html
    assert "Critique" in html


def test_parc_vide():
    rapport = rapport_test()
    rapport["machines"] = []
    rapport["actions_prioritaires"] = []
    rapport["nombre_machines"] = 0

    html = generer_dashboard(rapport)

    assert "Aucun équipement importé" in html
    assert "Aucune action corrective prioritaire" in html


def test_protection_contenu_html():
    rapport = rapport_test()
    rapport["machines"][0]["asset"]["hostname"] = (
        '<script>alert("test")</script>'
    )

    html = generer_dashboard(rapport)

    assert '<script>alert("test")</script>' not in html
    assert "&lt;script&gt;" in html


def test_affichage_repartition_plateformes():
    html = generer_dashboard(rapport_test())

    assert "Linux" in html
    assert "Windows" in html


def test_score_non_disponible():
    rapport = rapport_test()
    rapport["score_global"] = None

    html = generer_dashboard(rapport)

    assert "Données à compléter" in html
    assert "Indice global" in html


# Tests des niveaux de risque

def test_risque_faible():
    assert risk_level(80) == "faible"
    assert risk_level(100) == "faible"


def test_risque_modere():
    assert risk_level(50) == "modere"
    assert risk_level(79) == "modere"


def test_risque_eleve():
    assert risk_level(0) == "eleve"
    assert risk_level(49) == "eleve"


def test_risque_indetermine():
    assert risk_level(None) == "indetermine"


# Tests des filtres du dashboard

def test_presence_filtres():
    html = generer_dashboard(rapport_test())

    assert 'id="machine-search"' in html
    assert 'id="platform-filter"' in html
    assert 'id="risk-filter"' in html


def test_attributs_filtres_machines():
    html = generer_dashboard(rapport_test())

    assert 'data-machine-row' in html
    assert 'data-platform="linux"' in html
    assert 'data-platform="windows"' in html
    assert 'data-risk="eleve"' in html
    assert 'data-risk="faible"' in html


def test_compteur_et_message_aucun_resultat():
    html = generer_dashboard(rapport_test())

    assert 'id="machine-count"' in html
    assert 'id="machine-count-tag"' in html
    assert 'id="filter-empty"' in html
    assert "Aucun équipement ne correspond à ces filtres." in html


def test_javascript_filtres():
    html = generer_dashboard(rapport_test())

    assert "applyMachineFilters" in html
    assert "matchesSearch" in html
    assert "matchesPlatform" in html
    assert "matchesRisk" in html
    assert 'addEventListener("input", applyMachineFilters)' in html
    assert 'addEventListener("change", applyMachineFilters)' in html
