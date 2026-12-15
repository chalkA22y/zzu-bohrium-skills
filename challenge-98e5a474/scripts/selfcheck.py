# -*- coding: utf-8 -*-
"""自检套件：一条命令跑完「正例端到端 + 四类负例 + 可编辑性/图例一致性断言」。

被 accept 的标准：退出码 0 且打印 SELF-TEST OK N/N（N 为真实断言条数，不是"没有失败"）。
任一断言失败 → 打印失败详情 + 退出码 1。

覆盖（对应题面打分点）：
  - 正例：材料 → spec → SVG/PNG/PDF → 追溯清单 → result.json（覆盖契约字段）；
  - 可编辑性：SVG 里存在 <text>、标签不进 <path>、分层 <g>、抑制=横杠/激活=箭头；
  - 图例一致性：图例类别 == 实体类别集合、颜色逐项一致；
  - 负例：未知关系类型 / 坏引用 / 图例缺类 / 被动语态方向风险 都能被抓到。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import model          # noqa: E402
import vocab          # noqa: E402
import assemble       # noqa: E402
import svg_emit       # noqa: E402

_PASS = 0
_FAIL = 0
_FAILURES = []


def check(name, cond, detail=""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print("  ok   %s" % name)
    else:
        _FAIL += 1
        _FAILURES.append((name, detail))
        print("  FAIL %s  %s" % (name, detail))


def _sample_spec():
    """内联正例 spec（与 examples/case.json 的 diagram_spec 等价，用于不依赖文件的负例拓展）。"""
    return {
        "diagram_type": "relationship_schematic",
        "orientation": "left-right",
        "title": "mini",
        "entities": [
            {"id": "A", "label": "A", "type": "t1"},
            {"id": "B", "label": "B", "type": "t2"},
        ],
        "relations": [
            {"id": "r1", "from": "A", "to": "B", "type": "inhibits",
             "source": {"locator": "s1", "quote": "B is inhibited by A"}},
        ],
    }


def _validate(spec):
    return model.validate_spec(spec)


def test_example_end_to_end(examples_dir, out_dir):
    print("[1] 正例端到端")
    case_path = os.path.join(examples_dir, "case.json")
    check("examples/case.json 存在", os.path.isfile(case_path), case_path)
    case = json.load(open(case_path, encoding="utf-8"))
    gold = case["gold"]
    spec = case["diagram_spec"]

    v = _validate(spec)
    check("正例校验 0 错误", len(v["errors"]) == 0, json.dumps(v["errors"], ensure_ascii=False)[:400])
    check("正例实体数 == 8", len(v["entity_ids"]) == gold["expected_entity_count"],
          "got %d" % len(v["entity_ids"]))

    result = assemble.run(case_path, spec, out_dir, out_dir)
    rj = json.load(open(os.path.join(out_dir, "result.json"), encoding="utf-8"))
    check("result.json 存在且 status=success", rj["status"] == "success", rj.get("status"))

    # 可编辑 SVG
    svg_path = os.path.join(out_dir, "diagram.svg")
    svg = open(svg_path, encoding="utf-8").read() if os.path.isfile(svg_path) else ""
    check("SVG 已产出且非空", len(svg) > 200, "len=%d" % len(svg))
    check("SVG 含 <text>（文字可编辑）", "<text" in svg)
    check("SVG 分层 <g id=layer-...>", 'id="layer-entities"' in svg and 'id="layer-relationships"' in svg)
    check("SVG 含抑制横杠 marker", "mrk-bar" in svg)
    check("SVG 含激活箭头 marker", "mrk-arrow" in svg)
    # 标签不得被转成 path（路径元素只含坐标数据，标签必须落在 <text>/<tspan> 里）
    import re as _re
    text_elems = _re.findall(r'<text[^>]*>.*?</text>', svg, _re.S) + \
        _re.findall(r'<tspan[^>]*>.*?</tspan>', svg, _re.S)
    path_elems = _re.findall(r'<path[^>]*/>', svg, _re.S)
    check("标签文字落在 <text> 里", any("Ligand L" in t for t in text_elems))
    check("标签文字未进 <path> 轮廓",
          all("Ligand L" not in p and "Kinase K1" not in p for p in path_elems))

    # 追溯清单
    man = rj["manifest"]
    check("清单实体数 == 8", man["entity_count"] == 8, "got %d" % man["entity_count"])
    check("清单关系数 == 9", man["relation_count"] == 9, "got %d" % man["relation_count"])
    check("清单容器数 == 2", man["container_count"] == 2, "got %d" % man["container_count"])
    rel_by_id = {r["id"]: r for r in man["relations"]}
    inh = gold["inhibition_relation_ids"]
    act = gold["activation_relation_ids"]
    check("抑制关系全部画成 bar（不是箭头）",
          all(rel_by_id[i]["marker"] == "bar" for i in inh),
          str([rel_by_id[i]["marker"] for i in inh]))
    check("激活关系全部画成 arrow",
          all(rel_by_id[i]["marker"] == "arrow" for i in act),
          str([rel_by_id[i]["marker"] for i in act]))

    # 图例一致性
    legend = man["legend"]
    ent_types = sorted(set(e["type"] for e in man["entities"]))
    leg_cats = sorted([g["category"] for g in legend])
    check("图例类别 == 实体类别集合", leg_cats == ent_types, "%s vs %s" % (leg_cats, ent_types))
    check("图例项数 == 7", len(legend) == len(gold["distinct_types"]), "got %d" % len(legend))

    # 每个实体都有来源（可追溯）
    check("每个实体都有来源定位",
          all((e["source"].get("locator") or e["source"].get("quote")) for e in man["entities"]))

    # 契约字段
    res = rj.get("output_contract_resolution") or []
    filled = [x["field"] for x in res if x.get("filled")]
    check("契约字段全部有产出", len(filled) == len(case["output_contract"]),
          "filled=%d/%d" % (len(filled), len(case["output_contract"])))
    # 关键映射正确性（防止歧义字段填错：vector_pdf_export 必须是 PDF，不是 SVG）
    check("vector_pdf_export 映射到 PDF", rj.get("vector_pdf_export") == "diagram.pdf",
          str(rj.get("vector_pdf_export")))
    check("editable_svg_source 映射到 SVG", rj.get("editable_svg_source") == "diagram.svg",
          str(rj.get("editable_svg_source")))

    # PNG/PDF（matplotlib 缺失时降级为 skip，不判失败——但会提示需在云端复验）
    png_ok = os.path.isfile(os.path.join(out_dir, "diagram.png"))
    pdf_ok = os.path.isfile(os.path.join(out_dir, "diagram.pdf"))
    try:
        import matplotlib  # noqa: F401
        _has_mpl = True
    except Exception:
        _has_mpl = False
    if _has_mpl:
        check("PNG/PDF 已渲染", png_ok and pdf_ok, "png=%s pdf=%s" % (png_ok, pdf_ok))
        for f in ("diagram.png", "diagram.pdf"):
            if os.path.isfile(os.path.join(out_dir, f)):
                sz = os.path.getsize(os.path.join(out_dir, f))
                check("  %s 非空 (>1KB)" % f, sz > 1024, "size=%d" % sz)
    else:
        print("  skip  PNG/PDF 渲染（本机无 matplotlib，需在云端/带 matplotlib 环境复验）")


def test_negative_cases():
    print("[2] 负例：坏 spec 必须被拦截")

    # a) 未知关系类型
    s = _sample_spec()
    s["relations"][0]["type"] = "transmogrifies"
    v = _validate(s)
    check("未知关系类型 → error", any(e["code"] == "relation_unknown_type" for e in v["errors"]),
          json.dumps(v["errors"], ensure_ascii=False))

    # b) 引用不存在实体
    s = _sample_spec()
    s["relations"][0]["to"] = "GHOST"
    v = _validate(s)
    check("引用不存在实体 → error", any(e["code"] == "relation_bad_to" for e in v["errors"]),
          json.dumps(v["errors"], ensure_ascii=False))

    # c) 图例缺类
    s = _sample_spec()
    s["legend"] = [{"category": "t1", "label": "t1"}]
    v = _validate(s)
    check("图例缺类 → error", any(e["code"] == "legend_missing_category" for e in v["errors"]),
          json.dumps(v["errors"], ensure_ascii=False))

    # d) 被动语态方向风险 → warning（"B is inhibited by A" 且 A 是 from）
    s = _sample_spec()
    v = _validate(s)
    check("被动语态反向风险 → warning",
          any(e["code"] == "relation_passive_dir" for e in v["warnings"]),
          json.dumps(v["warnings"], ensure_ascii=False))

    # e) 图例与节点颜色逐项一致（显式图例色覆盖）
    s = _sample_spec()
    s["legend"] = [{"category": "t1", "label": "T1", "color": "#ff0000"},
                   {"category": "t2", "label": "T2", "color": "#0000ff"}]
    v = _validate(s)
    check("显式图例校验通过", v["ok"], json.dumps(v["errors"], ensure_ascii=False))
    import layout as _layout
    g = _layout.compute_layout(v)
    node_colors = {n["id"]: n["color"] for n in g["nodes"]}
    leg_colors = {x["category"]: x["color"] for x in g["legend"]}
    check("节点色 == 图例色（逐项一致）",
          node_colors == {"A": "#ff0000", "B": "#0000ff"} and leg_colors == {"t1": "#ff0000", "t2": "#0000ff"},
          "%s vs %s" % (node_colors, leg_colors))


def test_svg_escaping_and_cjk():
    print("[3] SVG 转义与 CJK")
    spec = {
        "diagram_type": "relationship_schematic",
        "orientation": "top-down",
        "title": "中文标题 & <标签>",
        "entities": [
            {"id": "X", "label": "基因 A & B <增强子>", "type": "gene"},
            {"id": "Y", "label": "Y", "type": "protein"},
        ],
        "relations": [{"id": "r1", "from": "X", "to": "Y", "type": "activates"}],
    }
    v = _validate(spec)
    check("中文 spec 校验通过", v["ok"], json.dumps(v["errors"], ensure_ascii=False))
    import layout as _layout
    g = _layout.compute_layout(v)
    svg = svg_emit.emit_svg(g)
    check("CJK 标签以文本形式存在", "基因 A &amp; B &lt;增强子&gt;" in svg)
    check("原始 < 已转义（无裸 '<增强子>'）", "<增强子>" not in svg)


def test_blocked_and_malformed():
    print("[4] 坏输入 / 空输入 / 超限输入（不过拟合，只测理想输入）")
    import tempfile as _tf

    # a) 无 spec：必须落盘 result.json（status=blocked），契约字段填 unavailable 而非丢/空
    d = _tf.mkdtemp()
    case_path = os.path.join(d, "nospec.json")
    json.dump({"case_id": "NOSPEC",
               "output_contract": {"editable_svg_source": "x", "entity_list": "y"}},
              open(case_path, "w", encoding="utf-8"))
    assemble.run(case_path, None, d, d)
    check("无 spec → result.json 落盘", os.path.exists(os.path.join(d, "result.json")))
    rj = json.load(open(os.path.join(d, "result.json"), encoding="utf-8"))
    check("无 spec → status=blocked", rj["status"] == "blocked", rj.get("status"))
    check("无 spec → 契约字段填 unavailable（不丢不空）",
          rj.get("editable_svg_source", {}).get("status") == "unavailable")

    # b) 空实体 → blocked 且落盘
    d2 = _tf.mkdtemp()
    spec0 = {"diagram_type": "relationship_schematic", "title": "empty", "entities": [], "relations": []}
    r2 = assemble.run(None, spec0, d2, d2)
    check("空实体 → status=blocked", r2["status"] == "blocked", r2.get("status"))

    # c) 畸形 spec（entities 是字符串、relations 是 dict）→ 不崩溃、优雅降级
    d3 = _tf.mkdtemp()
    spec2 = {"title": "malformed", "entities": "not-a-list", "relations": {"bad": 1}}
    r3 = assemble.run(None, spec2, d3, d3)
    check("畸形 spec → 不崩溃且落 result.json",
          os.path.exists(os.path.join(d3, "result.json")) and r3["status"] in ("blocked", "partial", "success"),
          r3.get("status"))

    # d) 超限：40 实体链 → 校验 0 错误 + 不崩溃出 SVG
    d4 = _tf.mkdtemp()
    ents = [{"id": "E%d" % i, "label": "Entity %d" % i, "type": "t%d" % (i % 5)} for i in range(40)]
    rels = [{"id": "r%d" % i, "from": "E%d" % i, "to": "E%d" % (i + 1), "type": "activates"}
            for i in range(39)]
    spec3 = {"diagram_type": "relationship_schematic", "orientation": "left-right",
             "title": "chain", "entities": ents, "relations": rels}
    v3 = _validate(spec3)
    check("40 实体链 → 校验 0 错误", v3["ok"], "errors=%d" % len(v3["errors"]))
    r4 = assemble.run(None, spec3, d4, d4)
    check("40 实体链 → 不崩溃且出 SVG",
          os.path.isfile(os.path.join(d4, "diagram.svg")) and r4["status"] in ("success", "partial"),
          r4.get("status"))

    # e) 契约字段名与规范结构键重名（manifest/assets/sources）不得覆盖结构键
    d5 = _tf.mkdtemp()
    spec5 = {"diagram_type": "relationship_schematic", "orientation": "left-right", "title": "t",
             "entities": [{"id": "A", "label": "A", "type": "x", "source": {"quote": "a"}}],
             "relations": []}
    case5 = os.path.join(d5, "case5.json")
    json.dump({"case_id": "C5",
               "output_contract": {"manifest": "m", "assets": "a", "sources": "s"},
               "diagram_spec": spec5}, open(case5, "w", encoding="utf-8"))
    r5 = assemble.run(case5, None, d5, d5)
    check("契约字段 'manifest' 不覆盖结构键（仍是实体-关系清单）",
          "entity_count" in r5["manifest"], str(sorted(r5["manifest"].keys())[:6]))
    check("契约字段 'assets' 不覆盖结构键（仍是文件映射）",
          "svg_exists" in r5["assets"], str(sorted(r5["assets"].keys())[:6]))


def test_cjk_pdf_fallback():
    print("[5] 中文字体兜底：无 CJK 字体时 PDF 走 reportlab STSong-Light")
    import layout as _layout
    try:
        import render as _render
        if not _render._reportlab_cjk_available():
            print("  skip  本机无 reportlab，CJK PDF 兜底需在云端复验")
            return
    except Exception as e:  # noqa: BLE001
        print("  skip  reportlab 不可用（%s）" % e)
        return
    spec = {"diagram_type": "relationship_schematic", "orientation": "left-right",
            "title": "中文信号通路",
            "entities": [{"id": "A", "label": "受体", "type": "receptor"},
                         {"id": "B", "label": "激酶B", "type": "kinase"}],
            "relations": [{"id": "r1", "from": "A", "to": "B", "type": "activates"}]}
    v = _validate(spec)
    g = _layout.compute_layout(v)
    import tempfile as _tf
    d = _tf.mkdtemp()
    out_pdf = os.path.join(d, "zh.pdf")
    _render._render_pdf_reportlab(g, out_pdf)
    raw = open(out_pdf, "rb").read()
    check("CJK PDF → 生成且为有效 %PDF", raw[:4] == b"%PDF")
    check("CJK PDF → 引用 STSong-Light CID 字体（查看器可显示中文）", b"STSong" in raw)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--examples", default=os.path.join(ROOT, "examples"))
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    out_dir = args.out or tempfile.mkdtemp(prefix="diagram_selfcheck_")
    os.makedirs(out_dir, exist_ok=True)

    print("selfcheck: examples=%s out=%s" % (args.examples, out_dir))
    test_example_end_to_end(args.examples, out_dir)
    test_negative_cases()
    test_svg_escaping_and_cjk()
    test_blocked_and_malformed()
    test_cjk_pdf_fallback()

    print("\nSELF-TEST %s %d/%d" % ("OK" if _FAIL == 0 else "FAIL", _PASS, _PASS + _FAIL))
    if _FAILURES:
        print("failures:")
        for name, detail in _FAILURES:
            print("  - %s: %s" % (name, detail))
    return 0 if _FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())