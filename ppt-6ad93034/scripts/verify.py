"""Verification: prove the deck is faithful to the source, and prove the
verifier itself is not spinning by running it against tampered (negative)
copies of the same claim set.
"""
import re


def numbers_in(s):
    return set(re.findall(r"\d+(?:\.\d+)?%?", s))


def verify_plan(plan, doc):
    """Return {pass, failures:[{type, detail}], checks:{...}}."""
    failures = []
    checks = {"slides": len(plan["slides"]), "bullets": 0,
              "verbatim_ok": 0, "offsets_ok": 0, "numbers_ok": 0}

    # all numbers in the deck must be present in the source text
    source_numbers = {}
    for m in re.finditer(r"\d+(?:\.\d+)?%?", doc.text):
        source_numbers.setdefault(m.group(), 0)
        source_numbers[m.group()] += 1

    for i, sp in enumerate(plan["slides"]):
        for b in sp.get("bullets", []):
            checks["bullets"] += 1
            t = b.get("text", "")
            # 1. verbatim: text must appear in source (allow the ellipsis bridge)
            if b.get("verbatim") and t and " ... " not in t:
                if t not in doc.text:
                    failures.append({"type": "not_verbatim", "slide": i,
                                     "text_head": t[:60]})
                else:
                    checks["verbatim_ok"] += 1
            # 2. offsets valid when present
            s, e = b.get("source_start"), b.get("source_end")
            if s is not None and e is not None:
                if 0 <= s <= e <= len(doc.text):
                    checks["offsets_ok"] += 1
                else:
                    failures.append({"type": "bad_offset", "slide": i,
                                     "start": s, "end": e})
            # 3. numbers in the bullet all exist in source
            for num in numbers_in(t):
                if source_numbers.get(num, 0) == 0:
                    failures.append({"type": "number_not_in_source",
                                     "slide": i, "number": num})
                    break
            else:
                checks["numbers_ok"] += 1

    passed = len(failures) == 0
    return {"pass": passed, "failures": failures, "checks": checks}


def verify_negative(plan, doc):
    """Return True if tampering a number is CAUGHT (verifier is live)."""
    if not plan["slides"]:
        return True
    # find a bullet with a number, replace it with a false one
    fake = "999.999"
    for sp in plan["slides"]:
        for b in sp.get("bullets", []):
            m = re.search(r"\d+(?:\.\d+)?%?", b.get("text", ""))
            if m:
                orig = b["text"]
                b["text"] = orig[:m.start()] + fake + orig[m.end():]
                res = verify_plan(plan, doc)
                b["text"] = orig  # restore
                return (not res["pass"]) and any(
                    f["type"] == "number_not_in_source" for f in res["failures"])
    return True