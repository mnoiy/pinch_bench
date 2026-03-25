#!/usr/bin/env python3
"""
Generate a local HTML report from a PinchBench results JSON file.

Usage:
    python3 scripts/generate_report.py results/0013_vllm-....json
    python3 scripts/generate_report.py results/0013_vllm-....json -o report.html
"""

from __future__ import annotations

import argparse
import json
import sys
import time as _time
from collections import defaultdict
from pathlib import Path

# Category display metadata
CATEGORY_META = {
    "basic":                  {"emoji": "🔧", "label": "BASIC"},
    "calendar":               {"emoji": "📅", "label": "CALENDAR"},
    "research":               {"emoji": "🔍", "label": "RESEARCH"},
    "writing":                {"emoji": "✍️",  "label": "WRITING"},
    "coding":                 {"emoji": "💻", "label": "CODING"},
    "comprehension":          {"emoji": "📖", "label": "COMPREHENSION"},
    "context":                {"emoji": "🧠", "label": "CONTEXT"},
    "file_ops":               {"emoji": "📁", "label": "FILE_OPS"},
    "complex":                {"emoji": "🔗", "label": "COMPLEX"},
    "creative":               {"emoji": "🎨", "label": "CREATIVE"},
    "content_transformation": {"emoji": "🔄", "label": "CONTENT_TRANSFORMATION"},
    "synthesis":              {"emoji": "🔬", "label": "SYNTHESIS"},
    "organization":           {"emoji": "📬", "label": "ORGANIZATION"},
    "memory":                 {"emoji": "🧠", "label": "MEMORY"},
    "data_analysis":          {"emoji": "📊", "label": "DATA_ANALYSIS"},
}

GRADING_TYPE_LABEL = {
    "automated": "automated",
    "llm_judge": "llm judge",
    "hybrid":    "hybrid",
}

GRADING_TYPE_COLOR = {
    "automated": "#2563eb",
    "llm_judge": "#7c3aed",
    "hybrid":    "#0891b2",
}


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _score_color(pct: float) -> str:
    if pct >= 0.9:  return "#16a34a"
    if pct >= 0.7:  return "#65a30d"
    if pct >= 0.5:  return "#d97706"
    if pct > 0:     return "#ea580c"
    return "#dc2626"


def _status_emoji(pct: float, timed_out: bool, status: str) -> str:
    if timed_out:       return "⏱️"
    if status == "error": return "💥"
    if pct >= 0.8:      return "✅"
    if pct >= 0.4:      return "⚠️"
    return "❌"


def _progress_bar(pct: float, width: int = 180) -> str:
    filled = max(0, min(width, int(pct * width)))
    color = _score_color(pct)
    return (
        f'<div class="pbar-bg" style="width:{width}px;">'
        f'<div class="pbar-fill" style="width:{filled}px;background:{color};"></div>'
        f'</div>'
    )


def _task_data(t: dict) -> dict:
    grading = t.get("grading", {})
    runs = grading.get("runs", [])
    run0 = runs[0] if runs and isinstance(runs[0], dict) else {}
    frontmatter = t.get("frontmatter", {})
    mean = float(grading.get("mean", run0.get("score", 0.0)))
    grading_type = run0.get("grading_type") or frontmatter.get("grading_type", "")
    # Compute mean breakdown across all runs
    breakdown_means: dict = {}
    if runs:
        all_keys: set = set()
        for run in runs:
            if isinstance(run, dict):
                all_keys.update(run.get("breakdown", {}).keys())
        for key in all_keys:
            values = [
                float(run["breakdown"][key])
                for run in runs
                if isinstance(run, dict) and key in run.get("breakdown", {})
                and isinstance(run["breakdown"][key], (int, float))
            ]
            if values:
                breakdown_means[key] = sum(values) / len(values)
    return {
        "task_id":      t.get("task_id", ""),
        "name":         frontmatter.get("name", t.get("task_id", "")),
        "category":     frontmatter.get("category", ""),
        "grading_type": grading_type,
        "mean":         mean,
        "std":          float(grading.get("std", 0.0)),
        "runs":         runs,
        "runs_count":   len(runs),
        "breakdown":    breakdown_means,
        "exec_time":    float(t.get("execution_time") or 0.0),
        "tokens":       int((t.get("usage") or {}).get("total_tokens", 0)),
        "status":       t.get("status", ""),
        "timed_out":    bool(t.get("timed_out", False)),
    }


def _build_task_summary(tasks_data: list) -> str:
    items = []
    for td in tasks_data:
        pct = td["mean"]
        color = _score_color(pct)
        icon = _status_emoji(pct, td["timed_out"], td["status"])
        items.append(
            f'<div class="ts-item" title="{_esc(td["name"])} — {pct:.1%}">'
            f'<span class="ts-icon">{icon}</span>'
            f'<span class="ts-id">{_esc(td["task_id"])}</span>'
            f'<span class="ts-pct" style="color:{color};">{pct:.0%}</span>'
            f'</div>'
        )
    return "\n".join(items)


def _build_grading_type_stats(tasks_data: list) -> str:
    agg: dict = defaultdict(lambda: {"score": 0.0, "count": 0})
    for td in tasks_data:
        gt = td["grading_type"]
        if gt:
            agg[gt]["score"] += td["mean"]
            agg[gt]["count"] += 1
    items = []
    for gt in ["automated", "llm_judge", "hybrid"]:
        if gt not in agg:
            continue
        pct = agg[gt]["score"] / agg[gt]["count"] if agg[gt]["count"] > 0 else 0.0
        color = _score_color(pct)
        gt_label = GRADING_TYPE_LABEL.get(gt, gt)
        gt_color = GRADING_TYPE_COLOR.get(gt, "#6b7280")
        bar = _progress_bar(pct, width=120)
        items.append(
            f'<div class="gt-item">'
            f'<span class="type-badge" style="background:{gt_color};font-size:12px;padding:2px 10px;">{gt_label}</span>'
            f'<div class="gt-bar-row">{bar}'
            f'<span class="gt-pct" style="color:{color};">{pct:.1%}</span>'
            f'<span class="gt-sub">{agg[gt]["score"]:.2f}&thinsp;/&thinsp;{float(agg[gt]["count"]):.1f}'
            f' &nbsp;({agg[gt]["count"]} task{"s" if agg[gt]["count"] != 1 else ""})</span>'
            f'</div>'
            f'</div>'
        )
    return "\n".join(items)


def _build_category_grid(tasks_data: list) -> str:
    cats: dict = defaultdict(lambda: {"score": 0.0, "count": 0})
    for td in tasks_data:
        c = td["category"]
        cats[c]["score"] += td["mean"]
        cats[c]["count"] += 1

    items = []
    for cat, agg in sorted(cats.items()):
        meta = CATEGORY_META.get(cat, {"emoji": "📌", "label": cat.upper()})
        pct = agg["score"] / agg["count"] if agg["count"] > 0 else 0.0
        color = _score_color(pct)
        items.append(
            f'<div class="cat-pill">'
            f'<span class="cat-label">{meta["label"]}</span>'
            f'<span class="cat-pct" style="color:{color};">{pct:.0%}</span>'
            f'<span class="cat-sub">({agg["count"]} task{"s" if agg["count"]!=1 else ""}) '
            f'{agg["score"]:.1f}&thinsp;/&thinsp;{float(agg["count"]):.1f}</span>'
            f'</div>'
        )
    return "\n".join(items)


def _build_task_rows(tasks_data: list) -> str:
    rows = []
    for td in tasks_data:
        pct = td["mean"]
        color = _score_color(pct)
        bar = _progress_bar(pct)
        status_em = _status_emoji(pct, td["timed_out"], td["status"])
        meta = CATEGORY_META.get(td["category"], {"emoji": "📌", "label": td["category"].upper()})
        gt = td["grading_type"]
        gt_label = GRADING_TYPE_LABEL.get(gt, gt)
        gt_color = GRADING_TYPE_COLOR.get(gt, "#6b7280")

        alert_html = ""
        if td["timed_out"]:
            alert_html = '<span class="badge badge-warn">TIMEOUT</span>'
        elif td["status"] == "error":
            alert_html = '<span class="badge badge-err">ERROR</span>'

        # Breakdown mini-table
        bd_html = ""
        if td["breakdown"]:
            bd_items = "".join(
                f'<div class="bd-item">'
                f'<span class="bd-key">{_esc(str(k))}</span>'
                f'<span class="bd-val" style="color:{_score_color(float(v) if isinstance(v,(int,float)) else 0)};">'
                f'{float(v):.2f}</span>'
                f'</div>'
                for k, v in td["breakdown"].items()
            )
            bd_html = f'<div class="bd-col">{bd_items}</div>'

        runs_html = ""
        if td["runs_count"] > 1:
            runs_html = f' <span class="runs-badge">±{td["std"]:.3f} &nbsp;×{td["runs_count"]}</span>'

        # Expandable per-run details
        runs_detail_html = ""
        if td["runs_count"] > 1:
            run_items = []
            for i, run in enumerate(td["runs"], 1):
                if not isinstance(run, dict):
                    continue
                rscore = float(run.get("score", 0.0))
                rcolor = _score_color(rscore)
                rbar = _progress_bar(rscore, width=120)
                rbd = run.get("breakdown", {})
                rnotes = (run.get("notes") or "").strip()
                rbd_html = ""
                if rbd:
                    rbd_items = "".join(
                        f'<span class="bd-item"><span class="bd-key">{_esc(str(k))}</span>'
                        f'<span class="bd-val" style="color:{_score_color(float(v) if isinstance(v,(int,float)) else 0)};">{float(v):.2f}</span></span>'
                        for k, v in rbd.items()
                    )
                    rbd_html = f'<div class="bd-col" style="margin-top:4px;flex-direction:row;flex-wrap:wrap;">{rbd_items}</div>'
                rnotes_html = ""
                if rnotes:
                    rnotes_html = f'<div class="notes" style="margin-top:4px;"><span class="notes-label">Note:</span> {_esc(rnotes)}</div>'
                run_items.append(
                    f'<div class="run-item">'
                    f'<div class="run-header"><span class="run-label">Run {i}</span>{rbar}'
                    f'<span style="font-size:13px;font-weight:700;color:{rcolor};">{rscore:.2f}</span>'
                    f'<span style="font-size:12px;color:{rcolor};">{rscore:.0%}</span></div>'
                    f'{rbd_html}{rnotes_html}</div>'
                )
            _run_sep = '<hr class="run-sep"/>'
            runs_detail_html = (
                f'<details class="runs-detail">'
                f'<summary>▶ {td["runs_count"]} runs &nbsp; mean: <strong>{td["mean"]:.2f}</strong> &nbsp; ±{td["std"]:.3f}</summary>'
                f'<div class="runs-list">{_run_sep.join(run_items)}</div>'
                f'</details>'
            )

        rows.append(f"""
  <div class="task-row">
    <div class="task-left">
      <span class="cat-emoji">{meta["emoji"]}</span>
      <div class="task-info">
        <div class="task-name"><code style="font-family:ui-monospace,SFMono-Regular,monospace;font-size:13px;background:none;">{_esc(td["task_id"])}</code>{alert_html}</div>
        <div class="task-subname" style="font-size:11px;color:#94a3b8;margin-top:1px;">{_esc(td["name"])}</div>
        <div class="task-meta">
          <span class="cat-tag">{_esc(td["category"])}</span>
          <span class="type-badge" style="background:{gt_color};">{gt_label}</span>
        </div>
      </div>
    </div>
    <div class="task-right">
      <div class="score-line">
        {bar}
        <span class="score-num" style="color:{color};">{td["mean"]:.2f}&thinsp;/&thinsp;1.00</span>
        <span class="score-pct" style="color:{color};">{pct:.0%}</span>
        <span class="status-em">{status_em}{runs_html}</span>
      </div>
      {bd_html}
      {runs_detail_html}
    </div>
    <div class="task-stats">
      <div class="stats-lbl">Time</div>
      <div>{td["exec_time"]:.1f}s</div>
      <div class="stats-lbl" style="margin-top:6px;">Tokens</div>
      <div class="tokens-num">{td["tokens"]:,}</div>
    </div>
  </div>""")
    return "\n".join(rows)


def generate_html(data: dict) -> str:
    model = data.get("model", "unknown")
    run_id = data.get("run_id", "")
    suite = data.get("suite", "all")
    benchmark_version = data.get("benchmark_version", "")
    ts = data.get("timestamp", 0)
    timestamp_str = _time.strftime("%Y-%m-%d %H:%M:%S UTC", _time.gmtime(float(ts))) if ts else ""
    efficiency = data.get("efficiency", {})

    # Deduplicate: when --runs>1 each task_id appears multiple times in JSON
    # grading.runs already contains all per-run details, so keep first occurrence
    seen_task_ids: set = set()
    unique_tasks = []
    for t in data.get("tasks", []):
        tid = t.get("task_id", "")
        if tid not in seen_task_ids:
            seen_task_ids.add(tid)
            unique_tasks.append(t)
    tasks_data = [_task_data(t) for t in unique_tasks]

    all_means = [td["mean"] for td in tasks_data]
    num_tasks = len(all_means)
    total_score = sum(all_means)
    overall_pct = total_score / num_tasks if num_tasks > 0 else 0.0
    overall_color = _score_color(overall_pct)

    total_tokens = efficiency.get("total_tokens", 0)
    total_cost = efficiency.get("total_cost_usd", 0.0)
    total_exec = efficiency.get("total_execution_time_seconds", 0.0)
    score_1k = efficiency.get("score_per_1k_tokens")

    grading_type_stats_html = _build_grading_type_stats(tasks_data)
    category_grid_html = _build_category_grid(tasks_data)
    task_summary_html = _build_task_summary(tasks_data)
    task_rows_html = _build_task_rows(tasks_data)

    bv_html = f'<div class="meta-item"><span class="meta-key">Benchmark Version</span><code>{_esc(benchmark_version)}</code></div>' if benchmark_version else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PinchBench — {_esc(model)}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#f3f4f6;color:#111827;}}

/* ── NAV ── */
.nav{{background:#0f172a;padding:14px 32px;display:flex;align-items:center;gap:12px;}}
.nav-logo{{color:#f8fafc;font-size:20px;font-weight:800;letter-spacing:-0.5px;}}
.nav-logo span{{color:#f97316;}}

/* ── HERO ── */
.hero{{background:linear-gradient(135deg,#0f172a 0%,#1e1b4b 60%,#312e81 100%);color:white;padding:48px 32px 40px;}}
.hero-model{{font-size:28px;font-weight:800;letter-spacing:-0.5px;line-height:1.2;}}
.hero-model code{{background:rgba(255,255,255,.12);border-radius:6px;padding:2px 10px;font-size:22px;}}
.hero-badges{{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px;}}
.hero-badge{{background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.2);border-radius:20px;padding:3px 12px;font-size:12px;color:#e0e7ff;}}
.hero-score{{display:flex;align-items:center;gap:24px;margin-top:32px;}}
.hero-pct{{font-size:72px;font-weight:900;line-height:1;color:{overall_color};}}
.hero-detail{{color:#c7d2fe;}}
.hero-detail .raw{{font-size:24px;font-weight:700;color:#e0e7ff;}}
.hero-detail .sub{{font-size:13px;margin-top:4px;}}

/* ── MAIN ── */
.main{{max-width:1040px;margin:0 auto;padding:32px 16px 64px;}}

/* ── CARD ── */
.card{{background:white;border-radius:14px;box-shadow:0 1px 4px rgba(0,0,0,.08);margin-bottom:24px;overflow:hidden;}}
.card-hdr{{padding:18px 24px;border-bottom:1px solid #f1f5f9;font-weight:700;font-size:15px;color:#1e293b;display:flex;align-items:center;gap:8px;}}

/* ── META GRID ── */
.meta-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:0;}}
.meta-item{{padding:18px 24px;border-right:1px solid #f1f5f9;border-bottom:1px solid #f1f5f9;}}
.meta-item:last-child{{border-right:none;}}
.meta-key{{display:block;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#94a3b8;margin-bottom:4px;}}
.meta-item code{{font-size:13px;background:#f8fafc;border-radius:4px;padding:1px 6px;color:#334155;}}

/* ── STATS ROW ── */
.stats-row{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:0;background:#f8fafc;}}
.stat{{padding:20px 24px;background:white;border-right:1px solid #f1f5f9;}}
.stat:last-child{{border-right:none;}}
.stat-lbl{{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#94a3b8;}}
.stat-val{{font-size:26px;font-weight:800;margin-top:4px;}}
.stat-sub{{font-size:11px;color:#94a3b8;margin-top:2px;}}

/* ── CATEGORY GRID ── */
.cat-grid{{display:flex;flex-wrap:wrap;gap:10px;padding:20px 24px;}}
.cat-pill{{background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:10px 16px;min-width:140px;}}
.cat-label{{display:block;font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;color:#64748b;}}
.cat-pct{{display:block;font-size:22px;font-weight:800;margin:2px 0;}}
.cat-sub{{font-size:11px;color:#94a3b8;}}

/* ── TASK ROW ── */
.task-list{{padding:0 0 8px;}}
.task-count{{padding:12px 24px;font-size:13px;color:#64748b;border-bottom:1px solid #f1f5f9;}}
.task-row{{display:grid;grid-template-columns:1fr 2fr auto;gap:16px;align-items:start;padding:16px 24px;border-bottom:1px solid #f8fafc;transition:background .15s;}}
.task-row:hover{{background:#fafbfc;}}
.task-left{{display:flex;gap:12px;align-items:flex-start;}}
.cat-emoji{{font-size:22px;line-height:1;margin-top:2px;flex-shrink:0;}}
.task-name{{font-weight:600;font-size:14px;color:#0f172a;}}
.task-meta{{display:flex;align-items:center;gap:6px;margin-top:5px;flex-wrap:wrap;}}
.cat-tag{{font-size:11px;color:#64748b;background:#f1f5f9;border-radius:4px;padding:1px 7px;}}
.type-badge{{font-size:11px;color:white;border-radius:4px;padding:1px 7px;}}
.badge{{font-size:10px;border-radius:4px;padding:1px 6px;margin-left:4px;vertical-align:middle;}}
.badge-warn{{background:#f97316;color:white;}}
.badge-err{{background:#ef4444;color:white;}}

/* ── SCORE ── */
.score-line{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}}
.pbar-bg{{background:#e2e8f0;border-radius:6px;height:10px;display:inline-block;vertical-align:middle;flex-shrink:0;}}
.pbar-fill{{height:10px;border-radius:6px;}}
.score-num{{font-size:15px;font-weight:700;white-space:nowrap;}}
.score-pct{{font-size:13px;font-weight:600;white-space:nowrap;}}
.status-em{{font-size:16px;}}
.runs-badge{{font-size:11px;color:#94a3b8;background:#f1f5f9;border-radius:4px;padding:1px 6px;}}

/* ── BREAKDOWN ── */
.bd-col{{display:flex;flex-direction:column;gap:4px;margin-top:8px;}}
.bd-item{{display:inline-flex;align-items:center;gap:6px;background:#f8fafc;border-radius:5px;padding:3px 10px;font-size:11px;width:fit-content;}}
.bd-key{{color:#64748b;}}
.bd-val{{font-weight:700;}}
.notes{{margin-top:6px;font-size:12px;color:#475569;line-height:1.5;background:#f8fafc;border-left:3px solid #cbd5e1;padding:4px 10px;border-radius:0 4px 4px 0;}}
.notes-label{{font-weight:700;color:#334155;font-style:normal;}}

/* ── TASK STATS ── */
.task-stats{{text-align:right;font-size:12px;color:#94a3b8;white-space:nowrap;}}
.stats-lbl{{font-size:10px;text-transform:uppercase;letter-spacing:.06em;color:#cbd5e1;}}
.tokens-num{{margin-top:3px;}}

/* ── GRADING TYPE STATS ── */
.gt-grid{{display:flex;flex-direction:column;gap:0;padding:6px 0;}}
.gt-item{{display:flex;align-items:center;gap:14px;padding:12px 24px;border-bottom:1px solid #f1f5f9;}}
.gt-item:last-child{{border-bottom:none;}}
.gt-bar-row{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}}
.gt-pct{{font-size:16px;font-weight:800;white-space:nowrap;}}
.gt-sub{{font-size:12px;color:#94a3b8;}}

/* ── TASK SUMMARY ── */
.task-summary{{display:flex;flex-wrap:wrap;gap:6px;padding:16px 24px;border-bottom:1px solid #f1f5f9;}}
.ts-item{{display:inline-flex;align-items:center;gap:5px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:4px 10px;font-size:12px;cursor:default;}}
.ts-icon{{font-size:12px;line-height:1;}}
.ts-id{{font-family:ui-monospace,SFMono-Regular,monospace;color:#334155;font-size:11px;}}
.ts-pct{{font-weight:700;font-size:11px;margin-left:2px;}}

/* ── RUNS DETAIL ── */
.runs-detail{{margin-top:8px;border:1px solid #e2e8f0;border-radius:8px;overflow:hidden;}}
.runs-detail summary{{padding:6px 12px;font-size:12px;color:#64748b;cursor:pointer;background:#f8fafc;list-style:none;display:flex;align-items:center;gap:8px;user-select:none;}}
.runs-detail summary::-webkit-details-marker{{display:none;}}
.runs-detail[open] summary{{border-bottom:1px solid #e2e8f0;background:#f1f5f9;}}
.runs-list{{padding:10px 12px;display:flex;flex-direction:column;gap:0;}}
.run-item{{padding:8px;background:#fafbfc;border-radius:6px;border:1px solid #f1f5f9;margin-bottom:2px;}}
.run-header{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;}}
.run-label{{font-size:11px;font-weight:600;color:#64748b;background:#e2e8f0;border-radius:3px;padding:1px 6px;flex-shrink:0;}}
.run-sep{{border:none;border-top:1px solid #f1f5f9;margin:4px 0;}}

/* ── LEGEND ── */
.legend{{padding:20px 24px;}}
.legend-item{{display:flex;gap:10px;padding:8px 0;border-bottom:1px solid #f8fafc;font-size:13px;}}
.legend-item:last-child{{border-bottom:none;}}
.legend-badge{{display:inline-block;border-radius:4px;padding:1px 8px;font-size:11px;color:white;font-weight:600;width:80px;text-align:center;flex-shrink:0;}}
.legend-desc{{color:#475569;}}

/* ── FOOTER ── */
.footer{{text-align:center;color:#94a3b8;font-size:12px;padding:32px;}}
.footer a{{color:#6366f1;text-decoration:none;}}
</style>
</head>
<body>

<nav class="nav">
  <div class="nav-logo">Pinch<span>Bench</span> 🦀</div>
</nav>

<div class="hero">
  <div class="hero-model"><code>{_esc(model)}</code></div>
  <div class="hero-badges">
    <span class="hero-badge">Run {_esc(run_id)}</span>
    <span class="hero-badge">Suite: {_esc(suite)}</span>
    {f'<span class="hero-badge">commit: {_esc(benchmark_version)}</span>' if benchmark_version else ""}
    {f'<span class="hero-badge">{timestamp_str}</span>' if timestamp_str else ""}
  </div>
  <div class="hero-score">
    <div class="hero-pct">{overall_pct:.0%}</div>
    <div class="hero-detail">
      <div class="raw">🦀 {total_score:.1f} / {float(num_tasks):.1f}</div>
      <div class="sub">Overall Score &nbsp;·&nbsp; {num_tasks} tasks completed</div>
    </div>
  </div>
</div>

<div class="main">

  <!-- Submission Details -->
  <div class="card">
    <div class="card-hdr">📋 Submission Details</div>
    <div class="meta-grid">
      <div class="meta-item"><span class="meta-key">Model</span><code>{_esc(model)}</code></div>
      <div class="meta-item"><span class="meta-key">Run ID</span><code>{_esc(run_id)}</code></div>
      <div class="meta-item"><span class="meta-key">Suite</span><code>{_esc(suite)}</code></div>
      <div class="meta-item"><span class="meta-key">Timestamp</span><code>{timestamp_str}</code></div>
      {bv_html}
    </div>
  </div>

  <!-- Stats -->
  <div class="card">
    <div class="stats-row">
      <div class="stat">
        <div class="stat-lbl">Overall Score</div>
        <div class="stat-val" style="color:{overall_color};">{overall_pct:.1%}</div>
        <div class="stat-sub">{total_score:.3f} / {float(num_tasks):.1f}</div>
      </div>
      <div class="stat">
        <div class="stat-lbl">Tasks</div>
        <div class="stat-val">{num_tasks}</div>
        <div class="stat-sub">{suite}</div>
      </div>
      <div class="stat">
        <div class="stat-lbl">Exec Time</div>
        <div class="stat-val">{total_exec/60:.1f}<span style="font-size:14px;font-weight:400;">m</span></div>
        <div class="stat-sub">{total_exec:.0f}s total</div>
      </div>
      <div class="stat">
        <div class="stat-lbl">Total Tokens</div>
        <div class="stat-val" style="font-size:20px;">{total_tokens:,}</div>
        <div class="stat-sub">cost: {"${:.4f}".format(total_cost) if total_cost > 0 else "N/A"}</div>
      </div>
      <div class="stat">
        <div class="stat-lbl">Score / 1K Tokens</div>
        <div class="stat-val" style="font-size:20px;">{"%.4f" % score_1k if score_1k else "N/A"}</div>
        <div class="stat-sub">efficiency</div>
      </div>
    </div>
  </div>

  <!-- Grading Type Breakdown -->
  <div class="card">
    <div class="card-hdr">🎯 Grading Type Breakdown</div>
    <div class="gt-grid">
{grading_type_stats_html}
    </div>
  </div>

  <!-- Category Breakdown -->
  <div class="card">
    <div class="card-hdr">📊 Category Breakdown</div>
    <div class="cat-grid">
{category_grid_html}
    </div>
  </div>

  <!-- Task Breakdown -->
  <div class="card">
    <div class="card-hdr">📋 Task Breakdown</div>
    <div class="task-summary">
{task_summary_html}
    </div>
    <div class="task-count">{num_tasks} tasks — click rows below for details</div>
    <div class="task-list">
{task_rows_html}
    </div>
  </div>

  <!-- Legend -->
  <div class="card">
    <div class="card-hdr">💡 Understanding the Scores</div>
    <div class="legend">
      <div class="legend-item">
        <span class="legend-badge" style="background:#2563eb;">automated</span>
        <span class="legend-desc">Deterministic checks (file existence, API calls, format validation)</span>
      </div>
      <div class="legend-item">
        <span class="legend-badge" style="background:#7c3aed;">llm judge</span>
        <span class="legend-desc">Quality assessment by another LLM (coherence, grammar, engagement)</span>
      </div>
      <div class="legend-item">
        <span class="legend-badge" style="background:#0891b2;">hybrid</span>
        <span class="legend-desc">Combination of automated checks and LLM evaluation</span>
      </div>
    </div>
  </div>

</div>

<div class="footer">
  Generated locally from PinchBench results &nbsp;·&nbsp; 🦞 Snip snip — benchmarking one claw at a time
</div>

</body>
</html>"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate HTML report from PinchBench results JSON")
    parser.add_argument("results_json", help="Path to results JSON file")
    parser.add_argument("-o", "--output", help="Output HTML path (default: same dir as JSON with .html extension)")
    args = parser.parse_args()

    results_path = Path(args.results_json)
    if not results_path.exists():
        print(f"Error: file not found: {results_path}", file=sys.stderr)
        sys.exit(1)

    data = json.loads(results_path.read_text(encoding="utf-8"))
    html = generate_html(data)

    out_path = Path(args.output) if args.output else results_path.with_suffix(".html")
    out_path.write_text(html, encoding="utf-8")
    print(f"Report saved to: {out_path}")


if __name__ == "__main__":
    main()
