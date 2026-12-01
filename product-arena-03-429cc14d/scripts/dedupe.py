"""Explainable bibliography deduplication.

Rules are ordered by strength. Every merge / non-merge decision is recorded with
the criterion and the evidence (DOI, title similarity, author overlap, year) so a
human can audit it. Different works by the same author are protected by a title
similarity floor.
"""
from textutil import (
    title_similarity, normalize_title, normalize_doi, tokenize, jaccard,
)
from parse_bib import merge_fields


def _author_families(e):
    fams = set()
    for a in e.get("authors", []) or []:
        f = (a.get("family") or a.get("raw") or "").strip().lower()
        if f:
            fams.add(f)
    return fams


def _year(e):
    return str(e.get("year", "")).strip()


def _completeness(e):
    score = 0
    for k, w in (("title", 3), ("year", 2), ("doi", 3), ("journal", 2),
                 ("volume", 1), ("issue", 1), ("pages", 1), ("abstract", 1),
                 ("publisher", 1), ("url", 1)):
        if e.get(k):
            score += w
    score += min(len(e.get("authors") or []), 5)
    if e.get("type") in ("article", "book", "inproceedings", "thesis"):
        score += 1
    if e.get("type") == "misc":
        score -= 1
    return score


def _pair_decision(a, b, idx_a, idx_b):
    """Return (merge: bool, criterion: str, evidence: dict)."""
    ta, tb = normalize_title(a.get("title")), normalize_title(b.get("title"))
    tsim = title_similarity(a.get("title", ""), b.get("title", ""))
    da, db = normalize_doi(a.get("doi")), normalize_doi(b.get("doi"))
    fa, fb = _author_families(a), _author_families(b)
    author_overlap = bool(fa & fb)
    ya, yb = _year(a), _year(b)
    same_year = bool(ya and ya == yb)
    ev = {"title_similarity": round(tsim, 4), "author_overlap": author_overlap,
          "same_year": same_year, "doi_a": da, "doi_b": db,
          "ids": [a.get("id"), b.get("id")]}

    if da and db and da == db:
        return True, "same_doi", ev
    if da and db and da != db:
        # preprint vs published, or journal vs conference: only merge if the work
        # is near-identical in title and shares an author
        if tsim >= 0.95 and author_overlap:
            return True, "different_doi_but_same_work_version", ev
        # different DOIs and a distinct title: never collapse two different
        # works by the same author in the same year (e.g. a review and a paper)
        if author_overlap and same_year and tsim < 0.80:
            ev["reason"] = ("different DOI + same author/year but distinct title: "
                            "kept separate (protected_distinct_work)")
            return False, "protected_distinct_work", ev
        return False, "different_doi", ev
    if ta and ta == tb and author_overlap:
        return True, "identical_title_and_author", ev
    if tsim >= 0.92 and author_overlap:
        return True, "high_title_similarity_with_shared_author", ev
    if tsim >= 0.97:
        return True, "near_identical_title", ev
    if author_overlap and same_year and tsim >= 0.80:
        return True, "same_author_year_and_similar_title", ev
    # Chinese title vs translated title stored on the other record
    if a.get("title_zh") and normalize_title(a["title_zh"]) == tb:
        return True, "chinese_english_title_pair", ev
    if b.get("title_zh") and normalize_title(b["title_zh"]) == ta:
        return True, "chinese_english_title_pair", ev
    if author_overlap and same_year and 0.50 <= tsim < 0.80:
        ev["reason"] = "same_author_and_year_but_different_title_keep_separate"
        return False, "protected_distinct_work", ev
    return False, "distinct", ev


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def deduplicate(entries):
    """Return (canonical_entries, report, alias_map).

    alias_map maps original entry id AND original index to canonical id.
    """
    n = len(entries)
    uf = _UF(n)
    decisions = []
    for i in range(n):
        for j in range(i + 1, n):
            merge, crit, ev = _pair_decision(entries[i], entries[j], i, j)
            if merge:
                uf.union(i, j)
            decisions.append({"a": entries[i].get("id"), "b": entries[j].get("id"),
                              "a_index": i, "b_index": j,
                              "merge": merge, "criterion": crit, "evidence": ev})
    groups = {}
    for i in range(n):
        groups.setdefault(uf.find(i), []).append(i)

    canonical, report_groups, alias, index_alias = [], [], {}, {}
    used_ids = set()
    fillable = ("title", "year", "journal", "booktitle", "publisher", "address",
                "volume", "issue", "pages", "doi", "url", "abstract",
                "authors", "keywords")
    key_fields = ("doi", "volume", "issue", "pages", "type")
    key_fields_lost = 0
    filled_field_counter = {}
    for root, members in sorted(groups.items(), key=lambda kv: kv[1][0]):
        member_entries = [entries[i] for i in members]
        best = max(member_entries, key=_completeness)
        merged = dict(best)
        filled_fields = {}
        for m in member_entries:
            if m is best:
                continue
            before = dict(merged)
            merged = merge_fields(merged, m)
            for k in fillable:
                if not before.get(k) and merged.get(k):
                    filled_fields.setdefault(k, []).append(m.get("id"))
        for k in filled_fields:
            filled_field_counter[k] = filled_field_counter.get(k, 0) + 1
        for k in key_fields:
            if any(m.get(k) for m in member_entries) and not merged.get(k):
                key_fields_lost += 1
        cid = merged.get("id") or f"ref_{root + 1}"
        if cid in used_ids:
            cid = f"{cid}_merged"
        used_ids.add(cid)
        merged["id"] = cid
        merged["source_format"] = "+".join(sorted({m.get("source_format", "") for m in member_entries}))
        canonical.append(merged)
        member_ids = [m.get("id") for m in member_entries]
        for m in member_entries:
            alias[str(m.get("id"))] = cid
            alias[str(m.get("id")).lower()] = cid
        for i in members:
            index_alias[i] = cid
        member_set = set(members)
        criteria = sorted({d["criterion"] for d in decisions
                           if d["merge"] and d["a_index"] in member_set
                           and d["b_index"] in member_set})
        if len(members) > 1:
            report_groups.append({
                "canonical_id": cid,
                "members": member_ids,
                "member_indices": members,
                "criteria": criteria,
                # keep every member's own identifier so a version pair (e.g.
                # preprint vs published) never silently loses one
                "version_pair": "different_doi_but_same_work_version" in criteria,
                "member_identity": [{"id": m.get("id"), "doi": m.get("doi"),
                                     "year": m.get("year"),
                                     "venue": m.get("journal") or m.get("booktitle") or ""}
                                    for m in member_entries],
                "kept_fields": {k: merged.get(k) for k in
                                ("title", "year", "doi", "journal", "volume", "issue", "pages")},
                "filled_fields": filled_fields,
                "provenance": [{"id": m.get("id"), "source_format": m.get("source_format")}
                               for m in member_entries],
            })
    key_present = sum(1 for e in canonical for k in ("doi", "volume", "issue", "pages")
                      if e.get(k))
    key_total = 4 * len(canonical)
    report = {
        "input_entry_count": n,
        "canonical_entry_count": len(canonical),
        "merged_group_count": len(report_groups),
        "merged_groups": report_groups,
        "decisions": decisions,
        "fields_filled_count": sum(len(ids) for g in report_groups
                                   for ids in g["filled_fields"].values()),
        "fields_filled_kinds": sorted(filled_field_counter),
        "key_fields_present": key_present,
        "key_fields_total": key_total,
        "key_fields_lost": key_fields_lost,
        "rules": [
            "same_doi",
            "different_doi_but_same_work_version (title>=0.95 & shared author)",
            "identical_title_and_author",
            "high_title_similarity_with_shared_author (>=0.92)",
            "near_identical_title (>=0.97)",
            "same_author_year_and_similar_title (>=0.80)",
            "chinese_english_title_pair",
            "protected_distinct_work (same author+year, title<0.80 -> keep separate)",
        ],
    }
    return canonical, report, alias, index_alias
