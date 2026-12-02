import argparse
import html
import json
import sys
from pathlib import Path
from string import Template

from nis2check.analyse_agents import analyser_agent
from nis2check.historique import comparer_analyses, lire_historique


def esc(value):
    return html.escape(str(value), quote=True)


def pct(value):
    return "—" if value is None else f"{value}%"


def score_class(value):
    if value is None:
        return "muted"
    if value >= 80:
        return "green"
    if value >= 50:
        return "blue"
    return "coral"


def risk_level(score):
    """Retourne un niveau de risque indicatif dérivé du score technique."""
    if score is None:
        return "indetermine"
    if score >= 80:
        return "faible"
    if score >= 50:
        return "modere"
    return "eleve"


def platform_info(value):
    platform = str(value or "unknown").lower()
    allowed = {"linux": "linux", "windows": "windows"}
    css_class = allowed.get(platform, "other")
    label = {
        "linux": "Linux",
        "windows": "Windows",
    }.get(platform, platform.title() or "Inconnu")
    icon = "▣" if platform == "windows" else "⌘" if platform == "linux" else "▤"
    return label, css_class, icon


def machine_row(machine, index):
    asset = machine.get("asset") or {}
    score = machine.get("score_technique")
    issues = machine.get("controles_problematiques", 0)
    label, platform_class, icon = platform_info(asset.get("platform"))
    platform_value = str(asset.get("platform") or "unknown").lower()
    platform_filter = (
        platform_value
        if platform_value in {"linux", "windows"}
        else "other"
    )
    risk_filter = risk_level(score)

    return f"""
    <tr data-machine-row
        data-platform="{esc(platform_filter)}"
        data-risk="{esc(risk_filter)}">
      <td><input class="machine-select" type="checkbox" data-select-machine="{index}" aria-label="Sélectionner {esc(asset.get('hostname', 'Machine inconnue'))}"></td>
      <td><span class="device-icon {platform_class}">{icon}</span></td>
      <td>
        <button class="machine-link" type="button" data-machine-index="{index}">
          <strong>{esc(asset.get('hostname', 'Machine inconnue'))}</strong>
          <small>{esc(asset.get('asset_id', '—'))}</small>
        </button>
      </td>
      <td><span class="platform-tag {platform_class}">{esc(label)}</span></td>
      <td><span class="score-value {score_class(score)}">{pct(score)}</span></td>
      <td><span class="issue-number {'has-issues' if issues else 'clean'}">{esc(issues)}</span></td>
      <td class="date">{esc(machine.get('collected_at', '—'))}</td>
    </tr>"""


def action_row(action):
    severity = str(action.get("severity", "low")).lower()
    labels = {
        "critical": "Critique",
        "high": "Élevée",
        "medium": "Moyenne",
        "low": "Faible",
    }
    safe_severity = severity if severity in labels else "low"

    return f"""
    <div class="action-row">
      <div class="severity-mark {safe_severity}"></div>
      <div class="action-copy">
        <strong>{esc(action.get('hostname', 'Machine inconnue'))}</strong>
        <span>{esc(action.get('control_id', ''))} · {esc(action.get('message', ''))}</span>
      </div>
      <span class="severity-label {safe_severity}">{labels.get(severity, 'Inconnue')}</span>
    </div>"""


def preparer_historique_machine(historique, asset_id):
    """Prépare les anciennes analyses et leurs comparaisons."""
    machine = historique.get("machines", {}).get(asset_id)

    if not machine:
        return {
            "disponible": False,
            "analyses": [],
            "comparaisons": [],
        }

    snapshots = machine.get("snapshots", [])

    analyses = [
        analyser_agent(snapshot)
        for snapshot in snapshots
    ]

    comparaisons = [
        comparer_analyses(snapshots[index - 1], snapshots[index])
        for index in range(1, len(snapshots))
    ]

    return {
        "disponible": True,
        "analyses": [
            {
                "date": analyse["collected_at"],
                "score": analyse["score_technique"],
                "couverture": analyse["taux_couverture"],
                "controles_problematiques": analyse["controles_problematiques"],
                "total_controles": analyse["total_controles"],
            }
            for analyse in analyses
        ],
        "comparaisons": comparaisons,
    }


def generer_dashboard(report, historique=None):
    """Génère le tableau de bord HTML du parc informatique."""
    historique = historique or {"machines": {}}

    machines = []
    for machine in report.get("machines") or []:
        copie = dict(machine)
        asset_id = (copie.get("asset") or {}).get("asset_id")
        copie["historique"] = preparer_historique_machine(
            historique, asset_id
        ) if asset_id else {
            "disponible": False,
            "analyses": [],
            "comparaisons": [],
        }
        machines.append(copie)

    actions = report.get("actions_prioritaires") or []
    score = report.get("score_global")
    coverage = report.get("taux_couverture_global")

    score_value = 0 if score is None else max(0, min(100, score))
    score_text = pct(score)
    coverage_text = pct(coverage)

    risk_text = (
        "Données à compléter" if score is None
        else "Très bonne maîtrise" if score >= 80
        else "Quelques points à suivre" if score >= 50
        else "Des actions sont nécessaires"
    )

    machines_count = report.get("nombre_machines", len(machines))
    issues_count = report.get("controles_problematiques", 0)

    platforms = report.get("repartition_plateformes") or {}
    linux = platforms.get("linux", 0)
    windows = platforms.get("windows", 0)
    other = sum(
        value for key, value in platforms.items()
        if key not in ("linux", "windows")
    )
    max_platforms = max(1, linux + windows + other)

    rows = "".join(
        machine_row(machine, index)
        for index, machine in enumerate(machines)
    )

    if not rows:
        rows = (
            '<tr><td colspan="7" class="empty">'
            'Aucun équipement importé pour le moment.</td></tr>'
        )

    action_html = "".join(action_row(action) for action in actions[:6])

    if not action_html:
        action_html = (
            '<div class="empty-actions">'
            'Tout est calme : aucune action corrective prioritaire détectée.'
            '</div>'
        )

    critical = sum(
        1 for action in actions
        if action.get("severity") == "critical"
    )
    high = sum(
        1 for action in actions
        if action.get("severity") == "high"
    )

    collected = max(
        (machine.get("collected_at", "") for machine in machines),
        default="",
    )
    collected_display = (
        esc(collected.replace("T", " ").replace("Z", " UTC"))
        if collected else "Aucune collecte"
    )

    machines_json = json.dumps(
        machines,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    machines_json = (
        machines_json
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )

    template = Template(r"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>NIS2-Check · Santé du parc</title>
<style>
:root {
  --bg:#f5f9fd; --white:#fff; --ink:#263b56; --muted:#91a1b5;
  --line:#eaf0f6; --blue:#6e9fe9; --blue2:#477fcf;
  --blue-pale:#edf5ff; --mint:#7fc8b7; --mint-pale:#edf8f5;
  --coral:#e78b91; --coral-pale:#fff1f1;
  --amber:#e7b66e; --shadow:0 10px 35px rgba(74,111,153,.055);
}
* { box-sizing:border-box }
body {
  margin:0; background:var(--bg); color:var(--ink);
  font-family:Arial,sans-serif; font-size:13px;
}
.shell {
  max-width:1580px; margin:auto; min-height:100vh;
  display:grid; grid-template-columns:218px 1fr;
}
aside {
  background:rgba(255,255,255,.92); border-right:1px solid var(--line);
  padding:28px 17px; display:flex; flex-direction:column;
}
.logo { display:flex; align-items:center; gap:11px; padding:2px 9px 39px }
.logo-symbol {
  width:37px; height:37px; border-radius:13px;
  background:linear-gradient(145deg,#a8d0ff,#6598e7);
  display:grid; place-items:center; color:white; font-size:20px; font-weight:800;
}
.logo-name { font-size:16px; font-weight:800 }
.logo-name span { color:var(--blue2) }
.logo-sub {
  font-size:9px; color:#a4b1c1; letter-spacing:.13em;
  text-transform:uppercase; margin-top:3px;
}
.nav-caption {
  font-size:9px; color:#a9b5c3; letter-spacing:.14em;
  font-weight:800; padding:0 12px; margin:0 0 10px;
}
.nav {
  display:block; padding:12px 13px; margin:3px 0;
  border-radius:12px; color:#91a0b2; font-weight:650;
  text-decoration:none; font-size:12px;
}
.nav.active { background:var(--blue-pale); color:var(--blue2) }
.aside-note {
  margin-top:auto; background:#f4f8fd; border-radius:14px;
  padding:15px 13px; color:#98a7b8; font-size:10px; line-height:1.7;
}
.aside-note strong { display:block; color:#526a86; font-size:11px }
main { padding:30px 38px 42px; min-width:0 }
.topline { display:flex; justify-content:space-between; margin-bottom:32px }
.crumb { font-size:11px; color:#a1afbf }
.crumb b { color:#60758f }
.intro {
  display:flex; justify-content:space-between; align-items:end;
  gap:18px; margin-bottom:23px;
}
.kicker {
  font-size:9px; text-transform:uppercase; letter-spacing:.16em;
  color:var(--blue2); font-weight:800; margin-bottom:9px;
}
h1 { font-size:25px; margin:0; font-weight:800 }
.intro p { color:#94a3b5; margin:8px 0 0; font-size:11px }
.updated { font-size:10px; color:#a4b1c0; padding-bottom:3px }
.quick-stats {
  display:grid; grid-template-columns:1.25fr 1fr 1fr;
  gap:15px; margin-bottom:17px;
}
.stat {
  background:white; border:1px solid var(--line); border-radius:17px;
  padding:17px 19px; box-shadow:var(--shadow);
  display:flex; align-items:center; gap:14px; min-height:91px;
}
.stat-icon {
  width:39px; height:39px; border-radius:13px;
  background:var(--blue-pale); color:#6f9fe5;
  display:grid; place-items:center; font-size:17px; flex:none;
}
.stat:nth-child(2) .stat-icon { background:var(--mint-pale); color:#73b9a8 }
.stat:nth-child(3) .stat-icon { background:var(--coral-pale); color:#d9868c }
.stat-label { font-size:10px; color:#99a8b8; font-weight:600 }
.stat-value { font-size:23px; font-weight:800; margin-top:3px }
.stat-hint { font-size:9px; color:#a6b2c0; margin-top:2px }
.feature-grid {
  display:grid; grid-template-columns:minmax(0,1.55fr) minmax(260px,.85fr);
  gap:16px;
}
.surface {
  background:white; border:1px solid var(--line); border-radius:19px;
  box-shadow:var(--shadow); padding:21px; min-width:0;
}
.surface-head {
  display:flex; justify-content:space-between; align-items:start;
  gap:12px; margin-bottom:19px;
}
.surface-title { font-size:13px; font-weight:800 }
.surface-desc { font-size:9px; color:#a0adbd; margin-top:5px }
.soft-tag {
  font-size:9px; font-weight:700; color:#6d98d5;
  background:#f0f6ff; padding:7px 10px; border-radius:20px;
}
.health-content {
  display:grid; grid-template-columns:150px 1fr;
  align-items:center; gap:25px;
}
.donut {
  width:142px; height:142px; border-radius:50%;
  display:grid; place-items:center; position:relative;
  background:conic-gradient(#77a8ed $score_value%,#eef3f8 0);
}
.donut:before {
  content:""; position:absolute; inset:10px; background:white; border-radius:50%;
}
.donut-center { position:relative; text-align:center }
.donut-center strong { display:block; font-size:28px }
.donut-center span { display:block; font-size:9px; color:#9eacbc }
.health-copy h3 { font-size:15px; margin:0 0 7px }
.health-copy p { font-size:10px; line-height:1.8; color:#9aa8b8; margin:0 }
.mini-legend { display:flex; gap:15px; flex-wrap:wrap; margin-top:19px }
.legend { display:flex; align-items:center; gap:6px; color:#9caaba; font-size:9px }
.legend i { width:7px; height:7px; border-radius:50%; background:#77a8ed }
.legend:last-child i { background:#eef3f8 }
.body-visual {
  background:linear-gradient(145deg,#f5faff,#f9fcff);
  border-radius:15px; padding:17px; min-height:202px;
}
.platform-list { margin-top:20px }
.platform-row {
  display:flex; justify-content:space-between; align-items:center;
  margin:13px 0; font-size:10px;
}
.platform-name { display:flex; align-items:center; gap:8px; color:#8294a9 }
.platform-name i { width:8px; height:8px; border-radius:3px; background:#80a9e7 }
.platform-row:nth-child(2) .platform-name i { background:#8bcabb }
.platform-row:nth-child(3) .platform-name i { background:#cdd9e7 }
.platform-row b { font-size:11px; color:#526a85 }
.platform-track { height:5px; background:#eaf1f8; border-radius:10px; margin-top:6px; overflow:hidden }
.platform-track span { display:block; height:100%; background:#80a9e7 }
.platform-row:nth-child(2) .platform-track span { background:#8bcabb }
.platform-row:nth-child(3) .platform-track span { background:#cdd9e7 }
.section { margin-top:17px }
.table-surface { padding:19px 21px }
.table-wrap { overflow-x:auto }
.device-filters {
  display:grid;
  grid-template-columns:minmax(180px,1.5fr) repeat(2,minmax(150px,1fr));
  gap:10px;
  margin:0 0 15px;
}
.filter-control {
  width:100%;
  min-width:0;
  border:1px solid var(--line);
  border-radius:10px;
  padding:10px 12px;
  background:#fbfdff;
  color:#526a85;
  font:inherit;
  font-size:11px;
  outline:none;
}
.filter-control:focus {
  border-color:#80a9e7;
  box-shadow:0 0 0 3px #80a9e722;
}
.filter-summary {
  display:flex;
  justify-content:space-between;
  align-items:center;
  gap:10px;
  margin:0 0 10px;
  color:#91a0b2;
  font-size:10px;
}
tr[hidden] { display:none }
.filter-empty td {
  padding:22px;
  text-align:center;
  color:#91a0b2;
}
@media(max-width:650px) {
  .device-filters { grid-template-columns:1fr }
  .filter-summary { align-items:flex-start; flex-direction:column }
}
table { border-collapse:collapse; width:100%; white-space:nowrap; text-align:left }
th {
  font-size:9px; color:#a5b1bf; text-transform:uppercase;
  letter-spacing:.1em; padding:11px 10px; border-bottom:1px solid #eef2f7;
}
td { padding:13px 10px; border-bottom:1px solid #f1f4f8; font-size:10px; color:#8495a9 }
tr:last-child td { border-bottom:0 }
.device-icon {
  width:28px; height:28px; display:grid; place-items:center;
  border-radius:9px; font-size:13px;
}
.device-icon.linux { background:#eff6ff; color:#6c9bdd }
.device-icon.windows { background:#eef8f5; color:#70b5a5 }
.device-icon.other { background:#f2f5f8; color:#8798aa }
.machine-link {
  border:0; background:transparent; padding:0;
  text-align:left; cursor:pointer; font:inherit;
}
.machine-link strong { display:block; color:#4c627d; font-size:10px }
.machine-link small { display:block; color:#a8b4c1; font-size:9px; margin-top:4px }
.machine-link:hover strong { color:var(--blue2); text-decoration:underline }
.machine-link:focus-visible { outline:2px solid var(--blue); outline-offset:4px }
.platform-tag { padding:5px 8px; border-radius:7px; font-size:9px; font-weight:700 }
.platform-tag.linux { background:#eff6ff; color:#6d98d6 }
.platform-tag.windows { background:#eef8f5; color:#70ad9e }
.platform-tag.other { background:#f2f5f8; color:#8798aa }
.score-value { font-weight:800 }
.green { color:#70b7a5 }
.blue { color:#6595dc }
.coral { color:#dc858b }
.muted { color:#aab5c1 }
.issue-number {
  display:inline-grid; place-items:center; min-width:22px;
  height:22px; border-radius:8px; font-weight:800;
}
.has-issues { background:#fff0f0; color:#d98289 }
.clean { background:#edf8f4; color:#70b7a5 }
.date { color:#a6b2bf; font-size:9px }
.actions-layout { display:grid; grid-template-columns:1.4fr .8fr; gap:16px }
.action-row {
  display:flex; align-items:center; gap:11px;
  padding:11px 0; border-bottom:1px solid #f1f4f8;
}
.action-row:last-child { border:0 }
.severity-mark { width:4px; height:30px; border-radius:8px; background:#d9e4ef }
.severity-mark.critical { background:#e58b91 }
.severity-mark.high { background:#e9aa79 }
.severity-mark.medium { background:#e7c17d }
.severity-mark.low { background:#84c5b5 }
.action-copy { min-width:0; flex:1 }
.action-copy strong { display:block; font-size:10px; color:#536982 }
.action-copy span { display:block; font-size:9px; color:#9ba9b8; margin-top:4px; white-space:normal; line-height:1.5 }
.severity-label { font-size:8px; font-weight:800; padding:5px 7px; border-radius:6px; background:#f3f6fa; color:#8798aa }
.severity-label.critical { background:#fff0f0; color:#d98289 }
.severity-label.high { background:#fff4ed; color:#d99a70 }
.severity-label.medium { background:#fff8eb; color:#c99e56 }
.severity-label.low { background:#edf8f4; color:#70b7a5 }
.summary-box {
  background:linear-gradient(145deg,#f0f6ff,#f8fbff);
  border-radius:15px; padding:17px; height:100%;
}
.summary-box h3 { margin:0; font-size:12px }
.summary-box p { color:#94a4b6; font-size:9px; line-height:1.7; margin:8px 0 16px }
.summary-line {
  display:flex; justify-content:space-between; padding:9px 0;
  border-top:1px solid #e7eff8; font-size:9px; color:#8b9db2;
}
.summary-line strong { color:#526b87; font-size:10px }
.empty,.empty-actions { text-align:center; padding:23px; color:#a2afbd; font-size:10px }
.footnote { text-align:center; color:#aab5c1; font-size:9px; margin-top:24px }

/* Fiche machine */
.detail-panel { display:none; margin-top:18px }
.detail-panel.open { display:block }
.detail-top { display:flex; justify-content:space-between; gap:16px; margin-bottom:18px }
.detail-identity { display:flex; align-items:center; gap:13px; min-width:0 }
.detail-icon {
  width:46px; height:46px; border-radius:14px;
  display:grid; place-items:center; font-size:19px;
  background:#eff6ff; color:#6c9bdd; flex:none;
}
.detail-icon.windows { background:#eef8f5; color:#70b5a5 }
.detail-identity h2 { font-size:19px; margin:0; color:#344b67; overflow-wrap:anywhere }
.detail-identity p { font-size:10px; color:#99a8b8; margin:5px 0 0 }
.close-detail {
  border:1px solid var(--line); background:#fff; border-radius:10px;
  padding:8px 12px; color:#71849a; cursor:pointer; font-size:10px;
}
.detail-metrics {
  display:grid; grid-template-columns:repeat(4,minmax(0,1fr));
  gap:11px; margin-bottom:16px;
}
.detail-metric { background:#f8fbff; border:1px solid #edf2f8; border-radius:13px; padding:13px }
.detail-metric span { display:block; font-size:9px; color:#9aa9b9 }
.detail-metric strong { display:block; font-size:17px; color:#526b87; margin-top:5px }
.detail-grid { display:grid; grid-template-columns:minmax(0,1.4fr) minmax(240px,.8fr); gap:14px }
.detail-section-title { font-size:12px; font-weight:800; color:#536982; margin:0 0 12px }
.control-list { display:grid; gap:9px }
.control-card { border:1px solid #edf1f6; border-radius:12px; padding:13px }
.control-head { display:flex; justify-content:space-between; gap:10px; align-items:center }
.control-id { font-size:10px; font-weight:800; color:#526982 }
.status-pill,.severity-pill { font-size:8px; font-weight:800; border-radius:20px; padding:5px 8px; white-space:nowrap }
.status-ok { background:#edf8f4; color:#70ad9e }
.status-echec { background:#fff0f0; color:#d98289 }
.status-attention { background:#fff7eb; color:#c99e56 }
.status-non_verifie { background:#f1f5fa; color:#8798aa }
.status-ignore,.status-non_applicable { background:#f3f5f8; color:#96a3b2 }
.control-message { font-size:10px; color:#8294a9; line-height:1.6; margin:9px 0 0 }
.control-meta { display:flex; gap:8px; flex-wrap:wrap; margin-top:9px }
.severity-pill { background:#f4f6f9; color:#8393a6 }
.evidence { margin-top:11px; background:#f7f9fc; border-radius:9px; padding:10px; overflow:auto }
.evidence-label { font-size:8px; text-transform:uppercase; letter-spacing:.1em; color:#9aa9b9; font-weight:800; margin-bottom:6px }
.evidence pre { margin:0; color:#637991; font:10px/1.6 monospace; white-space:pre-wrap; overflow-wrap:anywhere }
.detail-side { display:grid; align-content:start; gap:12px }
.info-list { display:grid; gap:9px }
.info-row {
  display:flex; justify-content:space-between; gap:12px;
  border-bottom:1px solid #f0f3f7; padding-bottom:8px; font-size:9px;
}
.info-row span { color:#9aa9b9 }
.info-row strong { color:#526b87; text-align:right; overflow-wrap:anywhere }
.detail-actions { display:grid; gap:8px }
.detail-action { border-left:3px solid #e58b91; background:#fff8f8; padding:10px; border-radius:0 9px 9px 0 }
.detail-action strong { display:block; color:#536982; font-size:9px }
.detail-action span { display:block; color:#9ba9b8; font-size:9px; line-height:1.5; margin-top:4px }
.detail-empty { padding:15px; text-align:center; color:#9eacbc; background:#f8fafc; border-radius:10px; font-size:10px }

/* Historique */
.history-panel { margin-top:14px }
.history-summary { display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin-bottom:16px }
.history-stat { background:#f8fbff; border:1px solid #edf2f8; border-radius:12px; padding:12px }
.history-stat span { display:block; color:#9aa9b9; font-size:9px }
.history-stat strong { display:block; margin-top:5px; color:#526b87; font-size:18px }
.history-chart {
  width:100%; min-height:190px; background:#f8fbff;
  border:1px solid #edf2f8; border-radius:13px; padding:10px;
}
.history-chart svg { display:block; width:100%; height:180px; overflow:visible }
.chart-grid { stroke:#e7eef6; stroke-width:1 }
.chart-line { fill:none; stroke:#6e9fe9; stroke-width:3; stroke-linecap:round; stroke-linejoin:round }
.chart-point { fill:#fff; stroke:#6e9fe9; stroke-width:3 }
.chart-label { fill:#91a1b5; font-size:10px }
.history-changes { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:13px }
.change-box { padding:13px; border-radius:12px; background:#f8fbff }
.change-box.good { background:#edf8f5 }
.change-box.bad { background:#fff1f1 }
.change-box h4 { margin:0 0 8px; font-size:10px; color:#536982 }
.change-item { font-size:9px; color:#8294a9; padding:5px 0; border-top:1px solid #e8eef5; line-height:1.5 }
.history-dates { margin-top:12px; display:grid; gap:7px }
.history-date { display:flex; justify-content:space-between; gap:10px; font-size:9px; color:#91a1b5; padding:7px 0; border-bottom:1px solid #f0f3f7 }
.history-date strong { color:#526b87 }
.machine-select { width:15px; height:15px; accent-color:var(--blue2); cursor:pointer }
.comparison-toolbar { display:flex; justify-content:space-between; align-items:center; gap:14px; flex-wrap:wrap; margin-bottom:13px }
.comparison-buttons { display:flex; gap:8px; flex-wrap:wrap }
.comparison-button { border:1px solid var(--line); border-radius:9px; padding:9px 12px; font:inherit; font-size:10px; font-weight:700; cursor:pointer }
.comparison-button.secondary { background:#fff; color:#71849a }
.comparison-button.primary { background:#477fcf; color:white; border-color:#477fcf }
.comparison-button:disabled { opacity:.5; cursor:not-allowed }
.comparison-hint,.comparison-footnote { color:#9aa8b8; font-size:9px; line-height:1.6; margin:0 }
.comparison-message { padding:15px; border-radius:11px; background:#f8fbff; color:#8495a9; font-size:10px }
.comparison-metrics { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; margin:14px 0 }
.comparison-metric { padding:13px; border:1px solid #edf2f8; border-radius:12px; background:#f8fbff }
.comparison-metric span { display:block; color:#9aa9b9; font-size:9px }
.comparison-metric strong { display:block; color:#526b87; font-size:19px; margin-top:5px }
.comparison-result-grid { display:grid; grid-template-columns:minmax(0,1.35fr) minmax(240px,.8fr); gap:18px; margin-top:17px }
.comparison-table { white-space:normal }
.comparison-table td { vertical-align:top }
.comparison-common-list { display:grid; gap:8px }
.comparison-common-item { padding:11px; border:1px solid #edf1f6; border-radius:10px }
.comparison-common-item strong { display:block; color:#536982; font-size:10px }
.comparison-common-item span { display:block; color:#91a1b5; font-size:9px; line-height:1.5; margin-top:5px }
.comparison-common-item .common-type { color:#c98970; font-weight:700 }
@media(max-width:1050px) {
  .comparison-result-grid { grid-template-columns:1fr }

  .shell { grid-template-columns:190px 1fr }
  main { padding:25px 23px }
  .feature-grid,.detail-grid { grid-template-columns:1fr }
}
@media(max-width:760px) {
  .shell { display:block }
  aside { padding:13px 17px; border-right:0; border-bottom:1px solid var(--line) }
  .logo { padding:0 }
  .nav-caption,.nav,.aside-note { display:none }
  main { padding:22px 15px }
  .topline { margin-bottom:24px }
  .intro { align-items:start; flex-direction:column }
  .quick-stats { grid-template-columns:1fr 1fr }
  .quick-stats .stat:first-child { grid-column:span 2 }
  .actions-layout { grid-template-columns:1fr }
  .detail-metrics { grid-template-columns:1fr 1fr }
}
@media(max-width:430px) {
  h1 { font-size:21px }
  .surface { padding:16px }
  .health-content { grid-template-columns:1fr; justify-items:center; text-align:center }
  .mini-legend { justify-content:center }
  .detail-top { align-items:flex-start }
  .detail-identity h2 { font-size:16px }
  .history-summary { grid-template-columns:1fr 1fr }
  .history-changes { grid-template-columns:1fr }
}
@media print {
  body { background:white }
  aside,.close-detail { display:none }
  .shell { display:block }
  main { padding:10px }
  .surface,.stat { box-shadow:none; break-inside:avoid }
  .detail-panel { display:block }
}
</style>
</head>
<body>
<div class="shell">
<aside>
  <div class="logo">
    <div class="logo-symbol">N</div>
    <div>
      <div class="logo-name">NIS2<span>-Check</span></div>
      <div class="logo-sub">Security workspace</div>
    </div>
  </div>
  <div class="nav-caption">Menu principal</div>
  <a class="nav active" href="#overview">⌂ &nbsp; Vue d'ensemble</a>
  <a class="nav" href="#devices">▦ &nbsp; Équipements</a>
  <a class="nav" href="#actions">◇ &nbsp; Actions à mener</a>
  <div class="aside-note">
    <strong>Votre espace de sécurité</strong>
    Une lecture simple et centralisée de l'état de vos équipements.
  </div>
</aside>
<main id="overview">
  <div class="topline">
    <div class="crumb">Espace de travail&nbsp; / &nbsp;<b>Vue d'ensemble</b></div>
  </div>
  <section class="intro">
    <div>
      <div class="kicker">Bonjour, bienvenue sur votre espace</div>
      <h1>Gardez un œil sur votre parc.</h1>
      <p>Voici les derniers indicateurs de sécurité de votre environnement informatique.</p>
    </div>
    <div class="updated">Dernière collecte : $collected_display</div>
  </section>
  <section class="quick-stats">
    <div class="stat">
      <div class="stat-icon">◉</div>
      <div>
        <div class="stat-label">Indice de sécurité</div>
        <div class="stat-value $score_class">$score_text</div>
        <div class="stat-hint">$risk_text</div>
      </div>
    </div>
    <div class="stat">
      <div class="stat-icon">▣</div>
      <div>
        <div class="stat-label">Équipements suivis</div>
        <div class="stat-value">$machines_count</div>
        <div class="stat-hint">Machines dans votre inventaire</div>
      </div>
    </div>
    <div class="stat">
      <div class="stat-icon">⌁</div>
      <div>
        <div class="stat-label">Points à examiner</div>
        <div class="stat-value $issues_class">$issues_count</div>
        <div class="stat-hint">$critical critique(s) · $high élevée(s)</div>
      </div>
    </div>
  </section>
  <section class="feature-grid">
    <article class="surface">
      <div class="surface-head">
        <div>
          <div class="surface-title">État de santé du parc</div>
          <div class="surface-desc">Synthèse des contrôles techniques évalués</div>
        </div>
        <span class="soft-tag">Vue globale</span>
      </div>
      <div class="health-content">
        <div class="donut">
          <div class="donut-center">
            <strong>$score_text</strong>
            <span>Indice global</span>
          </div>
        </div>
        <div class="health-copy">
          <h3>$risk_text</h3>
          <p>Votre indice correspond à la part des contrôles réussis parmi les contrôles effectivement évalués. Les vérifications non réalisées restent visibles dans les actions à suivre.</p>
          <div class="mini-legend">
            <span class="legend"><i></i>Réussis</span>
            <span class="legend"><i></i>Autres contrôles évalués</span>
          </div>
        </div>
      </div>
    </article>
    <article class="body-visual">
      <div class="surface-title">Environnement informatique</div>
      <div class="surface-desc">Répartition de vos équipements</div>
      <div class="platform-list">
        <div class="platform-row"><div class="platform-name"><i></i>Linux</div><b>$linux</b></div>
        <div class="platform-track"><span style="width:$linux_width%"></span></div>
        <div class="platform-row"><div class="platform-name"><i></i>Windows</div><b>$windows</b></div>
        <div class="platform-track"><span style="width:$windows_width%"></span></div>
        <div class="platform-row"><div class="platform-name"><i></i>Autres</div><b>$other</b></div>
        <div class="platform-track"><span style="width:$other_width%"></span></div>
      </div>
    </article>
  </section>
  <section class="section surface table-surface" id="devices">
    <div class="surface-head">
      <div>
        <div class="surface-title">Vos équipements</div>
        <div class="surface-desc">Sélectionnez une machine pour ouvrir sa fiche technique et son historique</div>
      </div>
      <span class="soft-tag" id="machine-count-tag">$machines_count équipement(s)</span>
    </div>
    <div class="device-filters">
      <input
        class="filter-control"
        type="search"
        id="machine-search"
        placeholder="Rechercher un nom ou un identifiant..."
        aria-label="Rechercher un équipement"
      >
      <select class="filter-control" id="platform-filter" aria-label="Filtrer par système">
        <option value="all">Tous les systèmes</option>
        <option value="linux">Linux</option>
        <option value="windows">Windows</option>
        <option value="other">Autres</option>
      </select>
      <select class="filter-control" id="risk-filter" aria-label="Filtrer par risque">
        <option value="all">Tous les niveaux de risque</option>
        <option value="faible">Risque faible</option>
        <option value="modere">Risque modéré</option>
        <option value="eleve">Risque élevé</option>
        <option value="indetermine">Indéterminé</option>
      </select>
    </div>
    <div class="filter-summary">
      <span id="machine-count" aria-live="polite">$machines_count équipement(s) affiché(s)</span>
      <span>Le niveau de risque est indicatif et dérivé de l'indice technique.</span>
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th><input type="checkbox" id="select-all-machines" aria-label="Tout sélectionner"></th><th></th><th>Nom de l'équipement</th><th>Système</th><th>Indice</th><th>À examiner</th><th>Collecte</th></tr></thead>
        <tbody id="machine-table-body">
          $rows
          <tr id="filter-empty" class="filter-empty" hidden>
            <td colspan="7">Aucun équipement ne correspond à ces filtres.</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
  <section class="section surface" id="comparison-section">
    <div class="surface-head">
      <div>
        <div class="surface-title">Comparaison des équipements</div>
        <div class="surface-desc">Sélectionnez plusieurs machines pour comparer leur niveau de sécurité et leurs contrôles.</div>
      </div>
      <span class="soft-tag" id="comparison-selection-count">0 machine(s) sélectionnée(s)</span>
    </div>
    <div class="comparison-toolbar">
      <div class="comparison-buttons">
        <button type="button" class="comparison-button secondary" id="select-all-button">Tout sélectionner</button>
        <button type="button" class="comparison-button secondary" id="deselect-all-button">Tout désélectionner</button>
        <button type="button" class="comparison-button primary" id="compare-machines-button">Comparer les équipements</button>
      </div>
      <p class="comparison-hint">La comparaison est indicative. Un score doit toujours être lu avec son taux de couverture.</p>
    </div>
    <div id="comparison-message" class="comparison-message" aria-live="polite">Sélectionnez au moins deux machines pour lancer une comparaison.</div>
    <div id="comparison-results" hidden>
      <div class="comparison-metrics" id="comparison-metrics"></div>
      <div class="comparison-result-grid">
        <div>
          <h3 class="detail-section-title">Classement des machines</h3>
          <div class="table-wrap">
            <table class="comparison-table">
              <thead><tr><th>Machine</th><th>Plateforme</th><th>Score</th><th>Couverture</th><th>Points à examiner</th><th>Non vérifiés</th></tr></thead>
              <tbody id="comparison-machine-rows"></tbody>
            </table>
          </div>
        </div>
        <div>
          <h3 class="detail-section-title">Contrôles communs</h3>
          <div id="comparison-common-controls" class="comparison-common-list"></div>
        </div>
      </div>
      <p class="comparison-footnote">Le classement place en premier les machines ayant le score technique le plus faible. Les machines sans score exploitable sont placées à la fin.</p>
    </div>
  </section>
  <section class="detail-panel surface" id="machine-detail" aria-live="polite">
    <div class="detail-top">
      <div class="detail-identity">
        <div class="detail-icon" id="detail-icon">▤</div>
        <div>
          <div class="kicker">Fiche technique de l'équipement</div>
          <h2 id="detail-hostname">Machine</h2>
          <p id="detail-subtitle"></p>
        </div>
      </div>
      <button class="close-detail" type="button" id="close-detail">Fermer la fiche ✕</button>
    </div>
    <div class="detail-metrics" id="detail-metrics"></div>
    <div class="detail-grid">
      <section class="surface">
        <h3 class="detail-section-title">Contrôles techniques</h3>
        <div class="control-list" id="detail-controls"></div>
      </section>
      <div class="detail-side">
        <section class="surface">
          <h3 class="detail-section-title">Informations système</h3>
          <div class="info-list" id="detail-system"></div>
        </section>
        <section class="surface">
          <h3 class="detail-section-title">Actions correctives</h3>
          <div class="detail-actions" id="detail-actions"></div>
        </section>
      </div>
    </div>
    <section class="surface history-panel">
      <div class="surface-head">
        <div>
          <div class="surface-title">Évolution de la sécurité</div>
          <div class="surface-desc">Historique des collectes et évolution des contrôles</div>
        </div>
        <span class="soft-tag" id="history-count">Historique</span>
      </div>
      <div id="history-content"></div>
    </section>
  </section>
  <section class="section actions-layout" id="actions">
    <article class="surface">
      <div class="surface-head">
        <div>
          <div class="surface-title">Points à examiner</div>
          <div class="surface-desc">Actions correctives classées par niveau de gravité</div>
        </div>
        <span class="soft-tag">$actions_count action(s)</span>
      </div>
      $action_html
    </article>
    <article class="summary-box">
      <h3>Qualité des données</h3>
      <p>Un suivi fiable commence par des collectes valides et récentes. Les rapports incorrects et doublons sont signalés séparément.</p>
      <div class="summary-line"><span>Couverture des contrôles</span><strong>$coverage_text</strong></div>
      <div class="summary-line"><span>Rapports invalides</span><strong>$invalid_count</strong></div>
      <div class="summary-line"><span>Doublons détectés</span><strong>$duplicate_count</strong></div>
    </article>
  </section>
  <div class="footnote">NIS2-Check · Évaluation technique de la sécurité informatique · Ce rapport ne constitue pas une certification de conformité NIS2.</div>
</main>
</div>
<script id="machine-data" type="application/json">$machines_json</script>
<script>
(function() {
  "use strict";

  const machines = JSON.parse(document.getElementById("machine-data").textContent);
  const panel = document.getElementById("machine-detail");
  const byId = (id) => document.getElementById(id);
  const ns = "http://www.w3.org/2000/svg";

  function addInfo(container, label, value) {
    const row = document.createElement("div");
    row.className = "info-row";
    const left = document.createElement("span");
    left.textContent = label;
    const right = document.createElement("strong");
    right.textContent = value === null || value === undefined || value === ""
      ? "Non renseigné" : String(value);
    row.append(left, right);
    container.appendChild(row);
  }

  function severityLabel(value) {
    return ({critical:"Critique",high:"Élevée",medium:"Moyenne",low:"Faible"})[value]
      || "Non renseignée";
  }

  function statusLabel(value) {
    return ({
      ok:"Réussi",echec:"Échec",attention:"Attention",
      non_verifie:"Non vérifié",ignore:"Ignoré",
      non_applicable:"Non applicable"
    })[value] || value || "Inconnu";
  }

  function addEmpty(container, message) {
    const empty = document.createElement("div");
    empty.className = "detail-empty";
    empty.textContent = message;
    container.appendChild(empty);
  }

  function svgElement(name, attributes) {
    const element = document.createElementNS(ns, name);
    Object.entries(attributes || {}).forEach(([key, value]) => {
      element.setAttribute(key, String(value));
    });
    return element;
  }

  function formatDate(value) {
    if (!value) return "Date inconnue";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleString("fr-FR");
  }

  function renderHistory(machine) {
    const container = byId("history-content");
    container.replaceChildren();

    const history = machine.historique || {};
    const analyses = Array.isArray(history.analyses) ? history.analyses : [];
    const comparisons = Array.isArray(history.comparaisons)
      ? history.comparaisons : [];

    byId("history-count").textContent = analyses.length + " analyse(s)";

    if (!analyses.length) {
      addEmpty(
        container,
        "Aucun historique disponible. Lancez plusieurs collectes avec l'option --history pour suivre l'évolution."
      );
      return;
    }

    const validScores = analyses.filter(
      item => typeof item.score === "number"
    );
    const firstScore = validScores.length ? validScores[0].score : null;
    const lastScore = validScores.length
      ? validScores[validScores.length - 1].score : null;
    const delta = firstScore !== null && lastScore !== null
      ? lastScore - firstScore : null;

    const summary = document.createElement("div");
    summary.className = "history-summary";

    const values = [
      ["Analyses", analyses.length],
      ["Score actuel", lastScore === null ? "—" : lastScore + "%"],
      ["Évolution", delta === null ? "—" : (delta > 0 ? "+" : "") + delta + " pts"]
    ];

    values.forEach(([label, value]) => {
      const card = document.createElement("div");
      card.className = "history-stat";
      const name = document.createElement("span");
      name.textContent = label;
      const number = document.createElement("strong");
      number.textContent = String(value);
      card.append(name, number);
      summary.appendChild(card);
    });
    container.appendChild(summary);

    const chart = document.createElement("div");
    chart.className = "history-chart";

    if (validScores.length >= 2) {
      const svg = svgElement("svg", {
        viewBox: "0 0 600 180",
        role: "img",
        "aria-label": "Évolution du score technique"
      });

      [0, 25, 50, 75, 100].forEach(value => {
        const y = 145 - value * 1.25;
        svg.appendChild(svgElement("line", {
          x1: 42, y1: y, x2: 580, y2: y, class: "chart-grid"
        }));
        const label = svgElement("text", {
          x: 8, y: y + 4, class: "chart-label"
        });
        label.textContent = value + "%";
        svg.appendChild(label);
      });

      const points = validScores.map((item, index) => {
        const x = validScores.length === 1
          ? 300 : 45 + index * (525 / (validScores.length - 1));
        const y = 145 - Math.max(0, Math.min(100, item.score)) * 1.25;
        return {x, y, item};
      });

      const line = svgElement("polyline", {
        points: points.map(point => point.x + "," + point.y).join(" "),
        class: "chart-line"
      });
      svg.appendChild(line);

      points.forEach(point => {
        svg.appendChild(svgElement("circle", {
          cx: point.x, cy: point.y, r: 5, class: "chart-point"
        }));
      });

      const firstLabel = svgElement("text", {
        x: 42, y: 169, class: "chart-label"
      });
      firstLabel.textContent = "Début";
      svg.appendChild(firstLabel);

      const lastLabel = svgElement("text", {
        x: 580, y: 169, class: "chart-label", "text-anchor": "end"
      });
      lastLabel.textContent = "Dernière collecte";
      svg.appendChild(lastLabel);

      chart.appendChild(svg);
    } else {
      const message = document.createElement("div");
      message.className = "detail-empty";
      message.textContent = validScores.length === 1
        ? "Une seule collecte disponible. Une deuxième collecte permettra d'afficher une courbe d'évolution."
        : "Aucun score exploitable dans les collectes.";
      chart.appendChild(message);
    }

    container.appendChild(chart);

    const latest = comparisons.length
      ? comparisons[comparisons.length - 1] : null;

    if (latest) {
      const changes = document.createElement("div");
      changes.className = "history-changes";

      const improved = document.createElement("div");
      improved.className = "change-box good";
      const improvedTitle = document.createElement("h4");
      improvedTitle.textContent =
        "Améliorations (" + latest.ameliorations.length + ")";
      improved.appendChild(improvedTitle);

      if (!latest.ameliorations.length) {
        const item = document.createElement("div");
        item.className = "change-item";
        item.textContent = "Aucune amélioration détectée sur cette comparaison.";
        improved.appendChild(item);
      } else {
        latest.ameliorations.forEach(change => {
          const item = document.createElement("div");
          item.className = "change-item";
          item.textContent = change.control_id + " : "
            + statusLabel(change.ancien_statut) + " → "
            + statusLabel(change.nouveau_statut);
          improved.appendChild(item);
        });
      }

      const degraded = document.createElement("div");
      degraded.className = "change-box bad";
      const degradedTitle = document.createElement("h4");
      degradedTitle.textContent =
        "Dégradations (" + latest.degradations.length + ")";
      degraded.appendChild(degradedTitle);

      if (!latest.degradations.length) {
        const item = document.createElement("div");
        item.className = "change-item";
        item.textContent = "Aucune dégradation détectée sur cette comparaison.";
        degraded.appendChild(item);
      } else {
        latest.degradations.forEach(change => {
          const item = document.createElement("div");
          item.className = "change-item";
          item.textContent = change.control_id + " : "
            + statusLabel(change.ancien_statut) + " → "
            + statusLabel(change.nouveau_statut);
          degraded.appendChild(item);
        });
      }

      changes.append(improved, degraded);
      container.appendChild(changes);
    } else {
      addEmpty(
        container,
        "Une deuxième collecte sera nécessaire pour comparer les contrôles."
      );
    }

    const dates = document.createElement("div");
    dates.className = "history-dates";

    analyses.slice().reverse().forEach((analysis, index) => {
      const row = document.createElement("div");
      row.className = "history-date";

      const date = document.createElement("span");
      date.textContent = formatDate(analysis.date);

      const score = document.createElement("strong");
      score.textContent = analysis.score === null
        ? "Score indisponible" : analysis.score + "%";

      row.append(date, score);
      dates.appendChild(row);
    });

    container.appendChild(dates);
  }

  function openMachine(index) {
    const machine = machines[index];
    if (!machine) return;

    const asset = machine.asset || {};
    const agent = machine.agent || {};
    const platform = String(asset.platform || "").toLowerCase();
    const controls = Array.isArray(machine.controles) ? machine.controles : [];
    const actions = Array.isArray(machine.actions_correctives)
      ? machine.actions_correctives : [];

    byId("detail-hostname").textContent =
      asset.hostname || "Machine inconnue";
    byId("detail-subtitle").textContent =
      (asset.asset_id || "Identifiant indisponible")
      + " · " + (asset.platform || "Système inconnu");
    byId("detail-icon").textContent =
      platform === "windows" ? "▣" : platform === "linux" ? "⌘" : "▤";
    byId("detail-icon").className =
      "detail-icon " + (platform === "windows" ? "windows" : "");

    const metrics = byId("detail-metrics");
    metrics.replaceChildren();

    [
      ["Indice technique", machine.score_technique == null ? "—" : machine.score_technique + "%"],
      ["Couverture", machine.taux_couverture == null ? "—" : machine.taux_couverture + "%"],
      ["Contrôles", machine.total_controles ?? controls.length],
      ["Points à examiner", machine.controles_problematiques ?? 0]
    ].forEach(([label, value]) => {
      const card = document.createElement("div");
      card.className = "detail-metric";
      const name = document.createElement("span");
      name.textContent = label;
      const number = document.createElement("strong");
      number.textContent = String(value);
      card.append(name, number);
      metrics.appendChild(card);
    });

    const system = byId("detail-system");
    system.replaceChildren();
    addInfo(system, "Identifiant", asset.asset_id);
    addInfo(system, "Système", asset.platform);
    addInfo(system, "Version OS", asset.os_version);
    addInfo(system, "Version agent", agent.version);
    addInfo(system, "Dernière collecte", machine.collected_at);

    const controlList = byId("detail-controls");
    controlList.replaceChildren();

    if (!controls.length) {
      addEmpty(controlList, "Aucun détail de contrôle disponible dans ce rapport.");
    }

    controls.forEach(control => {
      const card = document.createElement("article");
      card.className = "control-card";

      const head = document.createElement("div");
      head.className = "control-head";

      const id = document.createElement("span");
      id.className = "control-id";
      id.textContent = control.control_id || "Contrôle sans identifiant";

      const status = document.createElement("span");
      const statusValue = String(control.status || "").toLowerCase();
      const allowed = [
        "ok", "echec", "attention", "non_verifie",
        "ignore", "non_applicable"
      ];
      status.className = "status-pill status-"
        + (allowed.includes(statusValue) ? statusValue : "non_verifie");
      status.textContent = statusLabel(statusValue);
      head.append(id, status);
      card.appendChild(head);

      const message = document.createElement("p");
      message.className = "control-message";
      message.textContent = control.message || "Aucun message fourni.";
      card.appendChild(message);

      const meta = document.createElement("div");
      meta.className = "control-meta";
      const severity = document.createElement("span");
      severity.className = "severity-pill";
      severity.textContent = "Gravité : " + severityLabel(control.severity);
      meta.appendChild(severity);
      card.appendChild(meta);

      const evidence = document.createElement("div");
      evidence.className = "evidence";
      const evidenceTitle = document.createElement("div");
      evidenceTitle.className = "evidence-label";
      evidenceTitle.textContent = "Preuves techniques";

      const pre = document.createElement("pre");
      pre.textContent = control.evidence == null
        ? "Aucune preuve fournie par l'agent."
        : JSON.stringify(control.evidence, null, 2);

      evidence.append(evidenceTitle, pre);
      card.appendChild(evidence);
      controlList.appendChild(card);
    });

    const actionList = byId("detail-actions");
    actionList.replaceChildren();

    if (!actions.length) {
      addEmpty(actionList, "Aucune action corrective prioritaire détectée.");
    }

    actions.forEach(action => {
      const item = document.createElement("div");
      item.className = "detail-action";

      const title = document.createElement("strong");
      title.textContent =
        (action.control_id || "Contrôle") + " · " + severityLabel(action.severity);

      const description = document.createElement("span");
      description.textContent =
        action.message || "Aucune recommandation détaillée fournie.";

      item.append(title, description);
      actionList.appendChild(item);
    });

    renderHistory(machine);

    panel.classList.add("open");
    panel.scrollIntoView({behavior:"smooth", block:"start"});
  }

  // Recherche et filtres de la liste des équipements.
  const searchInput = byId("machine-search");
  const platformFilter = byId("platform-filter");
  const riskFilter = byId("risk-filter");
  const machineRows = Array.from(
    document.querySelectorAll("#machine-table-body tr[data-machine-row]")
  );
  const filterEmpty = byId("filter-empty");

  function applyMachineFilters() {
    const query = searchInput.value.trim().toLocaleLowerCase("fr");
    const selectedPlatform = platformFilter.value;
    const selectedRisk = riskFilter.value;
    let visibleCount = 0;

    machineRows.forEach(row => {
      const button = row.querySelector("[data-machine-index]");
      const index = Number(button.dataset.machineIndex);
      const machine = machines[index] || {};
      const asset = machine.asset || {};

      const searchableText = (
        String(asset.hostname || "") + " " +
        String(asset.asset_id || "")
      ).toLocaleLowerCase("fr");

      const matchesSearch = searchableText.includes(query);
      const matchesPlatform =
        selectedPlatform === "all" ||
        row.dataset.platform === selectedPlatform;
      const matchesRisk =
        selectedRisk === "all" ||
        row.dataset.risk === selectedRisk;

      const visible =
        matchesSearch && matchesPlatform && matchesRisk;

      row.hidden = !visible;
      if (visible) visibleCount++;
    });

    filterEmpty.hidden =
      machineRows.length === 0 || visibleCount !== 0;

    byId("machine-count").textContent =
      visibleCount + " équipement(s) affiché(s)";
    byId("machine-count-tag").textContent =
      visibleCount + " / " + machines.length + " équipement(s)";
  }

  searchInput.addEventListener("input", applyMachineFilters);
  platformFilter.addEventListener("change", applyMachineFilters);
  riskFilter.addEventListener("change", applyMachineFilters);

  // Comparateur multi-équipements : calcul local sur les données du rapport.
  const machineCheckboxes = Array.from(
    document.querySelectorAll("[data-select-machine]")
  );
  const selectAllCheckbox = byId("select-all-machines");
  const selectionCount = byId("comparison-selection-count");
  const comparisonMessage = byId("comparison-message");
  const comparisonResults = byId("comparison-results");

  function selectedIndexes() {
    return machineCheckboxes
      .filter(checkbox => checkbox.checked)
      .map(checkbox => Number(checkbox.dataset.selectMachine));
  }

  function updateSelectionCount() {
    const count = selectedIndexes().length;
    selectionCount.textContent = count + " machine(s) sélectionnée(s)";
    selectAllCheckbox.checked = machineCheckboxes.length > 0
      && count === machineCheckboxes.length;
    selectAllCheckbox.indeterminate = count > 0
      && count < machineCheckboxes.length;
  }

  function setAllMachines(checked) {
    machineCheckboxes.forEach(checkbox => { checkbox.checked = checked; });
    updateSelectionCount();
  }

  machineCheckboxes.forEach(checkbox => {
    checkbox.addEventListener("change", updateSelectionCount);
  });
  selectAllCheckbox.addEventListener("change", () => {
    setAllMachines(selectAllCheckbox.checked);
  });
  byId("select-all-button").addEventListener("click", () => setAllMachines(true));
  byId("deselect-all-button").addEventListener("click", () => setAllMachines(false));

  function metricCard(label, value) {
    const card = document.createElement("div");
    card.className = "comparison-metric";
    const title = document.createElement("span");
    title.textContent = label;
    const number = document.createElement("strong");
    number.textContent = value;
    card.append(title, number);
    return card;
  }

  function renderComparison() {
    const indexes = selectedIndexes();
    if (indexes.length < 2) {
      comparisonResults.hidden = true;
      comparisonMessage.hidden = false;
      comparisonMessage.textContent = indexes.length === 0
        ? "Sélectionnez au moins deux machines pour lancer une comparaison."
        : "Sélectionnez au moins une autre machine pour comparer.";
      return;
    }

    const selected = indexes.map(index => machines[index]).filter(Boolean);
    const validScores = selected
      .map(machine => machine.score_technique)
      .filter(value => typeof value === "number");
    const validCoverages = selected
      .map(machine => machine.taux_couverture)
      .filter(value => typeof value === "number");
    const average = values => values.length
      ? Math.round(values.reduce((sum, value) => sum + value, 0) / values.length) + "%"
      : "—";

    const ordered = selected.slice().sort((a, b) => {
      const scoreA = typeof a.score_technique === "number" ? a.score_technique : 101;
      const scoreB = typeof b.score_technique === "number" ? b.score_technique : 101;
      if (scoreA !== scoreB) return scoreA - scoreB;
      const issuesA = Number(a.controles_problematiques || 0);
      const issuesB = Number(b.controles_problematiques || 0);
      if (issuesA !== issuesB) return issuesB - issuesA;
      return String(a.asset?.asset_id || "").localeCompare(String(b.asset?.asset_id || ""));
    });

    const metrics = byId("comparison-metrics");
    metrics.replaceChildren();
    metrics.append(
      metricCard("Machines comparées", String(selected.length)),
      metricCard("Score technique moyen", average(validScores)),
      metricCard("Couverture moyenne", average(validCoverages))
    );

    const rows = byId("comparison-machine-rows");
    rows.replaceChildren();
    ordered.forEach(machine => {
      const asset = machine.asset || {};
      const row = document.createElement("tr");
      const values = [
        asset.hostname || asset.asset_id || "Machine inconnue",
        asset.platform || "Inconnue",
        typeof machine.score_technique === "number" ? machine.score_technique + "%" : "—",
        typeof machine.taux_couverture === "number" ? machine.taux_couverture + "%" : "—",
        String(machine.controles_problematiques ?? 0),
        String(machine.controles_non_verifies ?? 0)
      ];
      values.forEach(value => {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.appendChild(cell);
      });
      rows.appendChild(row);
    });

    const grouped = new Map();
    selected.forEach(machine => {
      (Array.isArray(machine.controles) ? machine.controles : []).forEach(control => {
        const id = control.control_id || "INCONNU";
        if (!grouped.has(id)) grouped.set(id, []);
        grouped.get(id).push({
          hostname: machine.asset?.hostname || machine.asset?.asset_id || "Machine inconnue",
          status: control.status,
          severity: control.severity
        });
      });
    });

    const common = [];
    grouped.forEach((occurrences, controlId) => {
      const problems = occurrences.filter(item => ["echec", "attention"].includes(item.status));
      const unverified = occurrences.filter(item => item.status === "non_verifie");
      if (problems.length >= 2) {
        common.push({id:controlId, type:"Problème", items:problems});
      } else if (unverified.length >= 2) {
        common.push({id:controlId, type:"Non vérifié", items:unverified});
      }
    });

    const commonContainer = byId("comparison-common-controls");
    commonContainer.replaceChildren();
    if (!common.length) {
      const empty = document.createElement("div");
      empty.className = "detail-empty";
      empty.textContent = "Aucun contrôle problématique ou non vérifié commun détecté.";
      commonContainer.appendChild(empty);
    } else {
      common.forEach(item => {
        const card = document.createElement("div");
        card.className = "comparison-common-item";
        const title = document.createElement("strong");
        title.textContent = item.id;
        const type = document.createElement("span");
        type.className = "common-type";
        type.textContent = item.type + " sur " + item.items.length + " machine(s)";
        const names = document.createElement("span");
        names.textContent = item.items.map(entry => entry.hostname).join(", ");
        card.append(title, type, names);
        commonContainer.appendChild(card);
      });
    }

    comparisonMessage.hidden = true;
    comparisonResults.hidden = false;
  }

  byId("compare-machines-button").addEventListener("click", renderComparison);
  updateSelectionCount();

  document.querySelectorAll("[data-machine-index]").forEach(button => {
    button.addEventListener("click", () => {
      openMachine(Number(button.dataset.machineIndex));
    });
  });

  byId("close-detail").addEventListener("click", () => {
    panel.classList.remove("open");
  });
})();
</script>
</body>
</html>
""")

    return template.substitute(
        score_value=score_value,
        score_text=esc(score_text),
        score_class=score_class(score),
        risk_text=esc(risk_text),
        coverage_text=esc(coverage_text),
        machines_count=esc(machines_count),
        issues_count=esc(issues_count),
        issues_class="coral" if issues_count else "green",
        critical=critical,
        high=high,
        linux=linux,
        windows=windows,
        other=other,
        linux_width=f"{linux / max_platforms * 100:.1f}",
        windows_width=f"{windows / max_platforms * 100:.1f}",
        other_width=f"{other / max_platforms * 100:.1f}",
        collected_display=collected_display,
        rows=rows,
        actions_count=len(actions),
        action_html=action_html,
        invalid_count=esc(report.get("nombre_rapports_invalides", 0)),
        duplicate_count=esc(report.get("nombre_doublons", 0)),
        machines_json=machines_json,
    )


def main():
    parser = argparse.ArgumentParser(
        description="Génération du tableau de bord HTML NIS2-Check."
    )
    parser.add_argument("rapport", help="Chemin du rapport JSON global.")
    parser.add_argument(
        "-o", "--output",
        default="dashboard.html",
        help="Chemin du tableau de bord HTML.",
    )
    parser.add_argument(
        "--history",
        help="Chemin du fichier JSON contenant l'historique des machines.",
    )

    args = parser.parse_args()

    try:
        with Path(args.rapport).open(encoding="utf-8") as file:
            report = json.load(file)

        historique = (
            lire_historique(args.history)
            if args.history
            else {"machines": {}}
        )

        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            generer_dashboard(report, historique),
            encoding="utf-8",
        )

        print(f"Tableau de bord généré : {output}")

        if args.history:
            print(f"Historique chargé : {args.history}")

    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        print(f"ERREUR : {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
