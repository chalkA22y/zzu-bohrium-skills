"""Compose the editable manuscript and structured tables from extracted facts.

All numbers come from Fact.value. Missing elements become explicit 'pending
author confirmation' text. No value is synthesised.
"""
from __future__ import annotations

import csv
import io
import re
from typing import Any, Dict, List, Optional, Tuple

from .extract import (Extraction, Fact, human, canon, _has_code_version,
                      _has_data_access, _has_repeats, _has_baseline_protocol)
from .ingest import Source


def _safe_text(s: Any) -> str:
    s = str(s)
    return "".join(ch if (ch >= " " or ch in "\n\t") else " " for ch in s)


def _cite(f: Dict[str, Any]) -> str:
    return f"[{f.get('source_id','?')}:{f.get('locator','?')}]"


def _v(f: Dict[str, Any]) -> str:
    v = str(f.get("value", "")).strip()
    u = str(f.get("unit", "")).strip()
    if u and not v.lower().endswith(u.lower()):
        return f"{v} {u}"
    return v


def _pname(p: Dict[str, Any]) -> str:
    base = human(p.get("name", ""))
    scope = str(p.get("scope") or "")
    if scope and scope not in {"train", ""}:
        return f"{base}（{scope}）"
    return base


def _md_cell(s: Any) -> str:
    return _safe_text(s).replace("|", "\\|").replace("\n", " ").strip()


def _dedupe(items: List[Dict[str, Any]], key: str = "canonical") -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for it in items:
        k = (it.get(key) or canon(it.get("name", "")), str(it.get("value", "")).lower())
        if k in seen:
            continue
        seen.add(k)
        out.append(it)
    return out


def _preferred_params(ext: Extraction) -> List[Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for p in ext.parameters:
        key = f"{p.get('canonical') or canon(p.get('name',''))}::{p.get('scope') or 'train'}"
        groups.setdefault(key, []).append(p)
    rows = []
    conflict_names = {c["parameter"] for c in ext.conflicts}
    preferred_by_name: Dict[str, Dict[str, Any]] = {}
    for c in ext.conflicts:
        preferred_by_name[c["parameter"]] = c.get("preferred", {})
    for name, items in groups.items():
        pref = items[0]
        if name in preferred_by_name:
            pv = str(preferred_by_name[name].get("value", ""))
            ps = preferred_by_name[name].get("source", "")
            match = [i for i in items if str(i.get("value")) == pv and i.get("source_id") == ps]
            if match:
                pref = match[0]
        else:
            pref = items[0]
        row = dict(pref)
        if name in conflict_names:
            row["status"] = "conflict"
            alts = []
            for c in ext.conflicts:
                if c["parameter"] == name:
                    alts = [f"{x['value']}@{x['source']}:{x['locator']}" for x in c["candidates"]]
            row["notes"] = "冲突值：" + "; ".join(alts)
        rows.append(row)
    rows.sort(key=lambda r: (r.get("name", "").lower()))
    return rows


def _clean_metrics(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Keep one row per base metric, preferring test > val > train and the last log line."""
    best: Dict[str, Dict[str, Any]] = {}
    for i, f in enumerate(items):
        c = f.get("canonical") or canon(f.get("name", ""))
        parts = c.split("_")
        base = parts[-1] if parts and parts[0] in {"train", "val", "test", "valid"} and len(parts) > 1 else c
        stage = 3 if c.startswith("test") else (2 if c.startswith("val") or c.startswith("valid") else 1)
        is_main = 0 if str(f.get("scope") or "") == "baseline" else 1
        prio = (is_main, stage, i)
        cur = best.get(base)
        if cur is None or prio > cur[0]:
            best[base] = (prio, i, f)
    return [v[2] for v in sorted(best.values(), key=lambda x: x[1])]


def _source_legend(sources: List[Source]) -> List[Dict[str, Any]]:
    return [{"id": s.sid, "path": s.path, "kind": s.kind, "role": s.role,
             "readable": s.readable, "lines": s.line_count} for s in sources]


def _render_zh(ext: Extraction, sources: List[Source], meta: Dict[str, Any]) -> str:
    L: List[str] = []
    title = meta.get("title") or "方法与实验章节（依据材料自动整理稿）"
    L.append(f"# {title}")
    L.append("")
    L.append(f"> 生成方式：确定性管线从 {len([s for s in sources if s.role != 'task'])} 个材料来源抽取；"
             f"正文数值均附来源定位 `[来源:位置]`；材料未给出的内容标注为“待作者确认”，不补造数值。")
    L.append("")

    L.append("## 3.1 方法概览")
    L.append("")
    L.append(f"本稿依据任务说明与随附材料整理，覆盖步骤、实验设置、参数、数据集与划分、"
             f"对照实验、可复现性与限制六类要素。参数表 {len(_preferred_params(ext))} 行、"
             f"数据集/划分条目 {len(_dedupe(ext.datasets)) + len(_dedupe(ext.splits))} 条、"
             f"基线 {len(_dedupe(ext.baselines))} 条、评价指标 {len(_dedupe(ext.metrics))} 条、"
             f"命令 {len(ext.commands)} 条。"
             f"材料间的取值冲突 {len(ext.conflicts)} 处、待确认缺口 {len(ext.gaps)} 项，"
             f"均在第 3.8/3.9 节列出。")
    L.append("")
    cov = ext.coverage()
    zh_labels = [("steps", "步骤"), ("experimental_setup", "实验设置"),
                 ("parameters", "参数"), ("datasets", "数据集与划分"),
                 ("baselines", "对照实验"),
                 ("reproducibility_and_limitations", "复现与限制")]
    L.append("**六类要素覆盖自查**（“满足”=子项齐全，“部分”=有内容但缺子项，“缺失”=无内容）")
    L.append("")
    L.append("| 要素 | 条目数 | 状态 | 缺失子项 |")
    L.append("|---|---|---|---|")
    for key, label in zh_labels:
        v = cov.get(key, {})
        status = "满足" if v.get("complete") else ("部分" if v.get("covered") else "缺失")
        miss = "、".join(v.get("missing_subitems") or []) or "—"
        L.append(f"| {label} | {v.get('count', 0)} | {status} | {_md_cell(miss)} |")
    L.append("")

    L.append("## 3.2 数据与划分")
    L.append("")
    if ext.datasets:
        for f in _dedupe(ext.datasets, key="canonical"):
            L.append(f"- {human(f['name'])}：{_v(f)}（来源 {_cite(f)}）")
    else:
        L.append("- 数据集名称、版本与规模：**材料未提供，待作者确认**（见 3.9）。")
    if ext.splits:
        for f in _dedupe(ext.splits, key="canonical"):
            L.append(f"- {human(f['name'])}：{_v(f)}（来源 {_cite(f)}）")
    else:
        L.append("- 训练/验证/测试划分比例与随机方式：**材料未提供，待作者确认**（见 3.9）。")
    L.append("")

    L.append("## 3.3 实验设置")
    L.append("")
    sub = [("硬件", ext.hardware), ("软件与环境", ext.software), ("随机种子", ext.seeds)]
    for label, items in sub:
        L.append(f"**{label}**")
        L.append("")
        if items:
            for f in _dedupe(items, key="canonical"):
                L.append(f"- {human(f['name'])}：{_v(f)}（来源 {_cite(f)}）")
        else:
            L.append(f"- **材料未提供，待作者确认**。")
        L.append("")
    reps = [p for p in ext.parameters if p.get("canonical") in {"repeats", "n_repeats", "runs", "num_seeds"}]
    L.append("**重复次数**")
    L.append("")
    if reps:
        for f in reps:
            L.append(f"- {human(f['name'])}：{_v(f)}（来源 {_cite(f)}）")
    else:
        L.append("- **材料未给出重复次数，待作者确认**。")
    L.append("")

    L.append("## 3.4 训练与评测步骤")
    L.append("")
    if ext.steps:
        for s in sorted(ext.steps, key=lambda x: x["order"]):
            cite = f"`[{s['source_id']}:{s['locator']}]`"
            if s.get("derived"):
                L.append(f"{s['order']}. **{s['text']}**（由材料条目整合） {cite}")
                L.append(f"   - 输入：{s.get('input') or '—'}")
                L.append(f"   - 操作：{s.get('operation') or s['text']}")
                L.append(f"   - 输出：{s.get('output') or '—'}")
                L.append(f"   - 判断条件：{s.get('decision') or '—'}")
            elif s.get("phase") == "command":
                L.append(f"{s['order']}. 运行命令：`{s['text']}` {cite}")
            else:
                L.append(f"{s['order']}. {s['text']} {cite}")
    else:
        L.append("**材料未提供可执行步骤，待作者确认**。")
    L.append("")

    rows = _preferred_params(ext)
    L.append("## 3.5 参数配置")
    L.append("")
    if rows:
        L.append("| 参数 | 取值 | 单位 | 作用对象 | 来源 | 状态 |")
        L.append("|---|---|---|---|---|---|")
        for p in rows:
            status = {"verified": "已核验", "conflict": "来源冲突", "unverified": "待核验",
                      "derived": "推导"}.get(p.get("status", ""), p.get("status", ""))
            L.append(f"| {_md_cell(_pname(p))} | {_md_cell(_v(p))} | "
                     f"{_md_cell(p.get('unit','') or '—')} | {_md_cell(p.get('target','') or '—')} | "
                     f"{_cite(p)} | {status} |")
    else:
        L.append("**材料未提供可核验的参数，待作者确认**。")
    if ext.conflicts:
        L.append("")
        L.append("> 注：下表参数在材料间取值不一致，正文采用首个可核验/配置来源的值，差异保留待作者裁定。")
    L.append("")

    L.append("## 3.6 基线与评价指标")
    L.append("")
    L.append("**基线**")
    L.append("")
    if ext.baselines:
        for f in _dedupe(ext.baselines, key="canonical"):
            L.append(f"- {_v(f)}（来源 {_cite(f)}）")
    else:
        L.append("- **材料未给出基线对象及版本，待作者确认**；因此与基线的比较目前不可核验。")
    bm = getattr(ext, "baseline_metrics", [])
    if bm:
        for f in bm:
            L.append(f"- 基线评测值：{human(f['name'])} = {_v(f)}（来源 {_cite(f)}）")
    L.append("")
    L.append("**评价指标**")
    L.append("")
    if ext.metrics:
        for f in _dedupe(ext.metrics, key="canonical"):
            L.append(f"- {human(f['name'])}：{_v(f)}（来源 {_cite(f)}）")
    else:
        L.append("- **材料未给出评价指标与统计方式，待作者确认**。")
    L.append("")

    L.append("## 3.7 可复现性清单")
    L.append("")
    L.append("| 复现要素 | 状态 | 依据 |")
    L.append("|---|---|---|")
    commit_facts = [f for f in ext.software if "commit" in str(f.get("name", "")).lower()
                    or "git" in str(f.get("name", "")).lower()] + [
                    f for f in ext.commands if "git checkout" in str(f.get("value", "")).lower()]
    data_access_facts = [f for f in (ext.datasets + ext.commands)
                         if _has_data_access(ext)]
    checks = [
        ("代码提交/版本", _has_code_version(ext), commit_facts),
        ("运行环境", bool(ext.software), ext.software),
        ("硬件资源", bool(ext.hardware), ext.hardware),
        ("数据获取方式", _has_data_access(ext), data_access_facts),
        ("数据版本", bool(ext.datasets), ext.datasets),
        ("数据划分", bool(ext.splits), ext.splits),
        ("训练/评测命令", bool(ext.commands), ext.commands),
        ("随机种子", bool(ext.seeds), ext.seeds),
        ("重复次数", _has_repeats(ext), reps),
        ("评测指标", bool(ext.metrics), ext.metrics),
    ]
    for label, ok, items in checks:
        basis = _cite(items[0]) if items else "材料缺失，待确认"
        L.append(f"| {label} | {'已给出' if ok else '待确认'} | {basis} |")
    L.append("")

    L.append("## 3.8 限制条件与失效场景")
    L.append("")
    if ext.limitations:
        for f in ext.limitations:
            L.append(f"- {_v(f)}（来源 {_cite(f)}）")
    else:
        L.append("- 材料未显式声明限制条件。**需作者补充具体失效场景与适用范围**，"
                 "例如：数据分布偏移、样本量不足、单硬件配置、未覆盖的语言/领域等；"
                 "在此之前不应将结论外推到材料未覆盖的条件。")
    L.append("")

    L.append("## 3.9 待作者确认与材料缺口")
    L.append("")
    if ext.gaps:
        L.append("| # | 类别 | 严重度 | 待确认问题 | 证据 |")
        L.append("|---|---|---|---|---|")
        for i, g in enumerate(ext.gaps, 1):
            L.append(f"| {i} | {_md_cell(g['category'])} | {g['severity']} | "
                     f"{_md_cell(g['question'])} | {_md_cell(g.get('evidence','') or '—')} |")
    else:
        L.append("- 未发现材料缺口（仅代表材料层面完整，不代表科学结论正确）。")
    L.append("")

    L.append("## 附录 A：来源图例")
    L.append("")
    L.append("| 来源 ID | 文件 | 类型 | 用途 | 可读 | 行数 |")
    L.append("|---|---|---|---|---|---|")
    for s in sources:
        L.append(f"| {s.sid} | {_md_cell(s.path)} | {s.kind} | {s.role} | "
                 f"{'是' if s.readable else '否'} | {s.line_count} |")
    L.append("")
    return "\n".join(L)


def _render_en(ext: Extraction, sources: List[Source], meta: Dict[str, Any]) -> str:
    L: List[str] = []
    title = meta.get("title_en") or "Methods and Experimental Setup (source-grounded draft)"
    L.append(f"# {title}")
    L.append("")
    L.append(f"> Generated by a deterministic pipeline from {len([s for s in sources if s.role != 'task'])} "
             "material sources. Every value carries a `[source:locator]` citation; "
             "missing elements are marked as pending author confirmation instead of being invented.")
    L.append("")
    L.append("## 3.1 Overview")
    L.append("")
    L.append(f"Extracted {len(ext.parameters)} parameter records "
             f"({len(_preferred_params(ext))} de-duplicated table rows), {len(ext.datasets)+len(ext.splits)} "
             f"dataset/split records, {len(ext.baselines)} baselines, {len(ext.metrics)} metrics, "
             f"{len(ext.commands)} commands; {len(ext.conflicts)} source conflicts and "
             f"{len(ext.gaps)} open gaps are listed in 3.8/3.9.")
    L.append("")
    cov = ext.coverage()
    en_labels = [("steps", "Steps"), ("experimental_setup", "Experimental setup"),
                 ("parameters", "Parameters"), ("datasets", "Datasets & splits"),
                 ("baselines", "Baselines"),
                 ("reproducibility_and_limitations", "Reproducibility & limitations")]
    L.append("**Six-element coverage self-check** (complete = all sub-items present; "
             "partial = content but missing sub-items; missing = none)")
    L.append("")
    L.append("| Element | Records | Status | Missing sub-items |")
    L.append("|---|---|---|---|")
    for key, label in en_labels:
        v = cov.get(key, {})
        status = "complete" if v.get("complete") else ("partial" if v.get("covered") else "missing")
        miss = ", ".join(v.get("missing_subitems") or []) or "-"
        L.append(f"| {label} | {v.get('count', 0)} | {status} | {_md_cell(miss)} |")
    L.append("")
    L.append("## 3.2 Data and Splits")
    L.append("")
    if ext.datasets:
        for f in _dedupe(ext.datasets, key="canonical"):
            L.append(f"- {human(f['name'])}: {_v(f)} (source {_cite(f)})")
    else:
        L.append("- Dataset name/version/size: **not provided, pending author confirmation**.")
    if ext.splits:
        for f in _dedupe(ext.splits, key="canonical"):
            L.append(f"- {human(f['name'])}: {_v(f)} (source {_cite(f)})")
    else:
        L.append("- Train/validation/test split ratios and randomisation: **not provided, pending confirmation**.")
    L.append("")
    L.append("## 3.3 Experimental Setup")
    L.append("")
    for label, items in [("Hardware", ext.hardware), ("Software/environment", ext.software), ("Seeds", ext.seeds)]:
        L.append(f"**{label}**")
        L.append("")
        if items:
            for f in _dedupe(items, key="canonical"):
                L.append(f"- {human(f['name'])}: {_v(f)} (source {_cite(f)})")
        else:
            L.append("- **not provided, pending author confirmation**.")
        L.append("")
    reps = [p for p in ext.parameters if p.get("canonical") in {"repeats", "n_repeats", "runs", "num_seeds"}]
    if reps:
        L.append("**Repetitions**: " + "; ".join(f"{_v(f)} ({_cite(f)})" for f in reps))
    else:
        L.append("**Repetitions**: not provided, pending author confirmation.")
    L.append("")
    L.append("## 3.4 Procedure")
    L.append("")
    if ext.steps:
        for s in sorted(ext.steps, key=lambda x: x["order"]):
            cite = f"`[{s['source_id']}:{s['locator']}]`"
            if s.get("derived"):
                L.append(f"{s['order']}. **{s['text']}** (integrated from material records) {cite}")
                L.append(f"   - Input: {s.get('input') or '-'}")
                L.append(f"   - Operation: {s.get('operation') or s['text']}")
                L.append(f"   - Output: {s.get('output') or '-'}")
                L.append(f"   - Decision condition: {s.get('decision') or '-'}")
            elif s.get("phase") == "command":
                L.append(f"{s['order']}. Run command: `{s['text']}` {cite}")
            else:
                L.append(f"{s['order']}. {s['text']} {cite}")
    else:
        L.append("**No executable procedure found in the material; pending author confirmation.**")
    L.append("")
    rows = _preferred_params(ext)
    L.append("## 3.5 Parameters")
    L.append("")
    if rows:
        L.append("| Parameter | Value | Unit | Target | Source | Status |")
        L.append("|---|---|---|---|---|---|")
        for p in rows:
            L.append(f"| {_md_cell(_pname(p))} | {_md_cell(_v(p))} | "
                     f"{_md_cell(p.get('unit','') or '-')} | {_md_cell(p.get('target','') or '-')} | "
                     f"{_cite(p)} | {p.get('status','')} |")
    else:
        L.append("**No verifiable parameters found; pending author confirmation.**")
    L.append("")
    L.append("## 3.6 Baselines and Metrics")
    L.append("")
    if ext.baselines:
        for f in _dedupe(ext.baselines, key="canonical"):
            L.append(f"- {_v(f)} (source {_cite(f)})")
    else:
        L.append("- **No baseline/version found; comparisons are not verifiable yet.**")
    for f in getattr(ext, "baseline_metrics", []):
        L.append(f"- Baseline value: {human(f['name'])} = {_v(f)} (source {_cite(f)})")
    if ext.metrics:
        for f in _dedupe(ext.metrics, key="canonical"):
            L.append(f"- {human(f['name'])}: {_v(f)} (source {_cite(f)})")
    else:
        L.append("- **No evaluation metric/statistics found.**")
    L.append("")
    L.append("## 3.7 Reproducibility Checklist")
    L.append("")
    L.append("| Item | Status | Evidence |")
    L.append("|---|---|---|")
    commit_facts = [f for f in ext.software if "commit" in str(f.get("name", "")).lower()
                    or "git" in str(f.get("name", "")).lower()] + [
                    f for f in ext.commands if "git checkout" in str(f.get("value", "")).lower()]
    data_access_facts = [f for f in (ext.datasets + ext.commands)
                         if _has_data_access(ext)]
    checks = [
        ("Code commit/version", _has_code_version(ext), commit_facts),
        ("Environment", bool(ext.software), ext.software),
        ("Hardware", bool(ext.hardware), ext.hardware),
        ("Data access route", _has_data_access(ext), data_access_facts),
        ("Dataset version", bool(ext.datasets), ext.datasets),
        ("Splits", bool(ext.splits), ext.splits),
        ("Train/eval commands", bool(ext.commands), ext.commands),
        ("Random seed", bool(ext.seeds), ext.seeds),
        ("Repetitions", _has_repeats(ext), reps),
        ("Evaluation metric", bool(ext.metrics), ext.metrics),
    ]
    for label, ok, items in checks:
        basis = _cite(items[0]) if items else "missing, pending confirmation"
        L.append(f"| {label} | {'provided' if ok else 'pending'} | {basis} |")
    L.append("")
    L.append("## 3.8 Limitations and Failure Modes")
    L.append("")
    if ext.limitations:
        for f in ext.limitations:
            L.append(f"- {_v(f)} (source {_cite(f)})")
    else:
        L.append("- No explicit limitations in the material. **Author must state concrete failure scenarios and scope**; "
                 "until then conclusions must not be extrapolated beyond the supplied conditions.")
    L.append("")
    L.append("## 3.9 Pending Author Confirmation and Gaps")
    L.append("")
    if ext.gaps:
        L.append("| # | Category | Severity | Question | Evidence |")
        L.append("|---|---|---|---|---|")
        for i, g in enumerate(ext.gaps, 1):
            L.append(f"| {i} | {_md_cell(g['category'])} | {g['severity']} | "
                     f"{_md_cell(g['question'])} | {_md_cell(g.get('evidence','') or '-')} |")
    else:
        L.append("- No material gaps detected.")
    L.append("")
    L.append("## Appendix A: Source Legend")
    L.append("")
    L.append("| ID | File | Kind | Role | Readable | Lines |")
    L.append("|---|---|---|---|---|---|")
    for s in sources:
        L.append(f"| {s.sid} | {_md_cell(s.path)} | {s.kind} | {s.role} | "
                 f"{'yes' if s.readable else 'no'} | {s.line_count} |")
    L.append("")
    return "\n".join(L)


def _param_csv(ext: Extraction) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, escapechar="\\", quoting=csv.QUOTE_MINIMAL)
    w.writerow(["name", "display_name", "value", "unit", "target", "source_id", "locator", "quote", "status", "notes"])
    for p in _preferred_params(ext):
        w.writerow([_safe_text(p.get("name", "")), human(_safe_text(p.get("name", ""))),
                    _safe_text(p.get("value", "")), _safe_text(p.get("unit", "")),
                    _safe_text(p.get("target", "")), _safe_text(p.get("source_id", "")),
                    _safe_text(p.get("locator", "")), _safe_text(p.get("quote", "")),
                    _safe_text(p.get("status", "")), _safe_text(p.get("notes", ""))])
    return buf.getvalue()


def _dataset_csv(ext: Extraction) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, escapechar="\\", quoting=csv.QUOTE_MINIMAL)
    w.writerow(["category", "name", "value", "unit", "source_id", "locator", "quote", "status"])
    for cat, items in (("dataset", ext.datasets), ("split", ext.splits),
                       ("baseline", ext.baselines), ("metric", ext.metrics),
                       ("hardware", ext.hardware), ("software", ext.software),
                       ("seed", ext.seeds), ("command", ext.commands)):
        for f in items:
            w.writerow([cat, _safe_text(f.get("name", "")), _safe_text(f.get("value", "")),
                        _safe_text(f.get("unit", "")), _safe_text(f.get("source_id", "")),
                        _safe_text(f.get("locator", "")), _safe_text(f.get("quote", "")),
                        _safe_text(f.get("status", ""))])
    return buf.getvalue()


def compose(ext: Extraction, sources: List[Source], meta: Dict[str, Any], lang: str = "zh") -> Dict[str, Any]:
    baseline_metrics = [m for m in ext.metrics if str(m.get("scope") or "") == "baseline"]
    ext.metrics = _clean_metrics([m for m in ext.metrics if str(m.get("scope") or "") != "baseline"])
    ext.baseline_metrics = baseline_metrics
    bilingual = bool(meta.get("bilingual"))
    if bilingual:
        manuscript = (_render_zh(ext, sources, meta) + "\n\n---\n\n"
                      + _render_en(ext, sources, meta))
    elif lang == "en":
        manuscript = _render_en(ext, sources, meta)
    else:
        manuscript = _render_zh(ext, sources, meta)

    params_md = ["| 参数 | 取值 | 单位 | 作用对象 | 来源 | 状态 |", "|---|---|---|---|---|---|"]
    for p in _preferred_params(ext):
        params_md.append(f"| {_md_cell(_pname(p))} | {_md_cell(_v(p))} | "
                         f"{_md_cell(p.get('unit','') or '—')} | {_md_cell(p.get('target','') or '—')} | "
                         f"{_cite(p)} | {p.get('status','')} |")
    params_table_md = "\n".join(params_md)

    source_map = []
    for f in ext.facts:
        source_map.append({
            "fact_id": f.fid, "type": f.type, "name": f.name, "value": f.value,
            "unit": f.unit, "target": f.target, "source_id": f.source_id,
            "locator": f.locator, "quote": f.quote, "confidence": f.confidence,
            "status": f.status, "notes": f.notes, "scope": f.scope,
            "page": f.page, "value_source_level": f.value_source_level,
        })

    return {
        "manuscript": manuscript,
        "parameter_table": _preferred_params(ext),
        "parameter_table_markdown": params_table_md,
        "parameter_table_csv": _param_csv(ext),
        "elements_csv": _dataset_csv(ext),
        "datasets": _dedupe(ext.datasets, key="canonical"),
        "splits": _dedupe(ext.splits, key="canonical"),
        "baselines": _dedupe(ext.baselines, key="canonical"),
        "metrics": _dedupe(ext.metrics, key="canonical"),
        "baseline_metrics": getattr(ext, "baseline_metrics", []),
        "hardware": _dedupe(ext.hardware, key="canonical"),
        "software": _dedupe(ext.software, key="canonical"),
        "seeds": _dedupe(ext.seeds, key="canonical"),
        "commands": ext.commands,
        "limitations": ext.limitations,
        "steps": ext.steps,
        "conflicts": ext.conflicts,
        "gaps": ext.gaps,
        "source_map": source_map,
        "source_legend": _source_legend(sources),
    }
