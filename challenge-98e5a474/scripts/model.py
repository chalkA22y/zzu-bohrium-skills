# -*- coding: utf-8 -*-
"""图稿规格（diagram spec）的校验与归一化。

spec 是「语言模型抽取结果」与「确定性渲染」之间的契约。渲染前必须过这一层，
把语言模型可能犯的三类错在校验阶段就拦下来，而不是画到图里才发现：

  1. 引用一个不存在的实体（relation.from/to 指到没有的 id）；
  2. 用了一个词表外的关系动词（无法决定画箭头还横杠）；
  3. 图例与实体的类别集合对不上（图例颜色映射与数据逐项不一致）。

本模块只做「结构 + 词表」校验（确定性可判），语义对错（抑制 vs 激活的方向是否
与原文一致）由 SKILL.md 的抽取规则 + traceability 的来源引文兜底。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import vocab

# 允许的顶层键（未知键只警告，不报错——向前兼容）
TOP_KEYS = {
    "diagram_type", "title", "orientation", "font_family",
    "entities", "relations", "containers", "legend", "notes",
}

ENTITY_KEYS = {"id", "label", "type", "container", "shape", "notes", "source", "attribute"}
RELATION_KEYS = {"id", "from", "to", "type", "label", "notes", "source"}
CONTAINER_KEYS = {"id", "label", "color", "notes", "source"}
LEGEND_KEYS = {"category", "label", "color", "notes", "source", "shape", "items"}

# 反向/被动语态的警示模式：抽到「X inhibited by Y」却把方向写反是高频错误，
# 用来源引文里的被动模式做一次低成本回看（只警告，不判定）。
_PASSIVE_HINT = re.compile(r"\b(inhibited|activated|regulated|phosphorylated|blocked|"
                           r"induced|suppressed|produced|degraded)\s+by\s+([A-Za-z0-9][\w\-\.\+\/]{0,31})")


def _issue(level, code, msg, where=None):
    d = {"level": level, "code": code, "message": msg}
    if where:
        d["where"] = where
    return d


def _text_of(x) -> str:
    if isinstance(x, str):
        return x
    if isinstance(x, (list, tuple)):
        return " ".join(str(i) for i in x)
    if isinstance(x, dict):
        return x.get("text", x.get("label", "")) if x else ""
    return str(x)


def _source_of(ent) -> Optional[Dict]:
    s = ent.get("source") if isinstance(ent, dict) else None
    if isinstance(s, (str, list)):
        s = {"quote": _text_of(s)}
    return s if isinstance(s, dict) else None


def normalize_spec(spec: Any) -> Dict[str, Any]:
    """浅归一化：补默认键、整理 entities/relations 字段形态。不改变语义。

    对畸形输入（entities 是字符串 / relations 是 dict / spec 整体非 dict）做防御，
    绝不因语言模型的抽取瑕疵崩溃——坏形态一律降级成空或单项列表。
    """
    if not isinstance(spec, dict):
        return {"diagram_type": "relationship_schematic", "orientation": "top-down",
                "title": "", "entities": [], "relations": [], "containers": [], "legend": []}
    out = dict(spec)
    out.setdefault("diagram_type", "relationship_schematic")
    out.setdefault("orientation", "top-down")
    out.setdefault("title", "")
    out.setdefault("entities", [])
    out.setdefault("relations", [])
    out.setdefault("containers", [])
    out.setdefault("legend", [])
    # 保证是 list（dict → 单元素；None/字符串/其他杂型 → 空列表）
    for k in ("entities", "relations", "containers", "legend"):
        if isinstance(out[k], dict):
            out[k] = [out[k]]
        elif not isinstance(out[k], (list, tuple)):
            out[k] = []
    ents = []
    for i, e in enumerate(out["entities"]):
        if isinstance(e, str):
            e = {"id": e, "label": e}
        if not isinstance(e, dict):
            continue
        e = dict(e)
        if not e.get("id"):
            e["id"] = e.get("label") or "entity_%d" % i
        e.setdefault("label", e["id"])
        ents.append(e)
    out["entities"] = ents
    rels = []
    for i, r in enumerate(out["relations"]):
        if not isinstance(r, dict):
            continue
        r = dict(r)
        r.setdefault("id", "rel_%d" % i)
        # 兼容 from/to 别名 source/target
        if "from" not in r and "source" in r:
            r["from"] = r["source"]
        if "to" not in r and "target" in r:
            r["to"] = r["target"]
        rels.append(r)
    out["relations"] = rels
    return out


def validate_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    """校验 spec，返回 {ok, errors[], warnings[], entities, relations, ...}。"""
    errors: List[Dict] = []
    warnings: List[Dict] = []
    spec = normalize_spec(spec)

    title = spec.get("title")
    if not title:
        warnings.append(_issue("warning", "no_title", "图稿缺少标题", ".")
        )

    entities = spec["entities"]
    relations = spec["relations"]
    containers = {c.get("id") for c in spec["containers"] if isinstance(c, dict) and c.get("id")}

    # 1) 实体
    ent_ids: List[str] = []
    ent_by_id: Dict[str, Dict] = {}
    ent_types: List[str] = []
    for e in entities:
        eid = e.get("id")
        label = e.get("label", "")
        if not eid:
            errors.append(_issue("error", "entity_no_id", "实体缺少 id", label or None))
            continue
        if not label:
            errors.append(_issue("error", "entity_no_label", "实体缺少 label", eid))
        if eid in ent_by_id:
            errors.append(_issue("error", "entity_dup_id", "实体 id 重复", eid))
            continue
        ent_by_id[eid] = e
        ent_ids.append(eid)
        t = e.get("type")
        if not t:
            warnings.append(_issue("warning", "entity_no_type", "实体未标类别，将并入图例默认类", eid))
        else:
            if t not in ent_types:
                ent_types.append(t)
        # container 引用校验
        cid = e.get("container")
        if cid and cid not in containers:
            errors.append(_issue("error", "entity_bad_container", "实体引用了未声明的容器", eid))
        if not _source_of(e):
            warnings.append(_issue("warning", "entity_no_source", "实体缺来源定位（无法追溯）", eid))

    # 2) 关系
    for r in relations:
        rid = r.get("id")
        f = r.get("from")
        t = r.get("to")
        rtype = r.get("type")
        sem = vocab.semantics_of(rtype) if rtype else None
        if f not in ent_by_id:
            errors.append(_issue("error", "relation_bad_from", "关系 from 指向不存在实体", rid))
        if t not in ent_by_id:
            errors.append(_issue("error", "relation_bad_to", "关系 to 指向不存在实体", rid))
        if rtype is None:
            errors.append(_issue("error", "relation_no_type", "关系缺少类型（无法决定图式）", rid))
        elif sem is None:
            errors.append(_issue("error", "relation_unknown_type", "关系类型不在受控词表内", str(rtype)))
        if f == t and f is not None:
            warnings.append(_issue("warning", "relation_self_loop", "关系自环（from==to）", rid))
        if not _source_of(r):
            warnings.append(_issue("warning", "relation_no_source", "关系缺来源定位（无法追溯）", rid))
        # 被动语态回看：引文里「X inhibited by Y」提示方向可能写反
        src = _source_of(r)
        if src and f and t:
            quote = _text_of(src.get("quote", src.get("locator", "")))
            m = _PASSIVE_HINT.search(str(quote))
            if m and (m.group(2).lower() in str(f).lower() or m.group(2).lower() in str(t).lower()):
                warnings.append(_issue(
                    "warning", "relation_passive_dir",
                    "来源引文含被动语态「%s by %s」，请复核 from→to 方向是否写反" % (m.group(1), m.group(2)),
                    rid))

    # 3) 图例与实体类别的一致性（图例颜色映射与数据逐项一致）
    legend = spec.get("legend") or []
    legend_cats = [x.get("category") for x in legend if isinstance(x, dict)]
    ent_type_set = set(ent_types)
    # 若实体都无类别、且图例为空 → 无类别，允许（纯关系图）
    if legend_cats:
        legend_cat_set = set(legend_cats)
        if legend_cat_set != ent_type_set:
            only_legend = legend_cat_set - ent_type_set
            only_ent = ent_type_set - legend_cat_set
            if only_legend:
                errors.append(_issue("error", "legend_extra_category",
                                     "图例包含实体中不存在的类别", sorted(only_legend)))
            if only_ent:
                errors.append(_issue("error", "legend_missing_category",
                                     "实体类别在图例中缺失", sorted(only_ent)))

    ok = len(errors) == 0
    return {
        "ok": ok,
        "errors": errors,
        "warnings": warnings,
        "spec": spec,
        "entity_ids": ent_ids,
        "entity_types": ent_types,
        "ent_by_id": ent_by_id,
    }


def load_spec_file(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)