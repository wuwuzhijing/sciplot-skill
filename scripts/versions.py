"""Build versioning for `versions` / `diff` / `rollback`.

Every successful `make`/`draft` snapshots its spec plus an element-level
index of the scene it drew, so a later build can show which element ids
were added, removed or changed, and `rollback` can rebuild an earlier
figure from its saved spec.  Snapshots live in the work directory
(`<work>/versions/vNNN.json`), never in the artifact directory.
"""
from __future__ import annotations

import datetime
import json
import os


def vdir(work):
    return os.path.join(work, "versions")


def list_versions(work):
    d = vdir(work)
    if not os.path.isdir(d):
        return []
    return sorted(f[:-len(".json")] for f in os.listdir(d)
                  if f.startswith("v") and f.endswith(".json"))


def scene_index(sc):
    """{element id: element facts} taken straight from the scene, before
    SVG serialization: geometry, text, style and source anchors — cheap
    to diff and stable across runs for the same spec."""
    idx = {}
    for _layer, el in (sc.walk() if sc is not None else []):
        eid = el.get("id")
        if eid:
            idx[eid] = dict(el)
    return idx


def save(work, spec, sc=None, label="make", status=None):
    """Snapshot one build; returns the version id (v001, v002, ...)."""
    d = vdir(work)
    os.makedirs(d, exist_ok=True)
    nums = [int(v[1:]) for v in list_versions(work) if v[1:].isdigit()]
    vid = "v%03d" % ((max(nums) + 1) if nums else 1)
    rec = {"id": vid,
           "t": datetime.datetime.now().astimezone().isoformat(
               timespec="seconds"),
           "label": label, "status": status,
           "spec": spec, "scene_index": scene_index(sc)}
    with open(os.path.join(d, vid + ".json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1, sort_keys=True,
                  default=str)
    return vid


def load(work, vid):
    p = os.path.join(vdir(work), vid + ".json")
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def diff_index(a, b):
    """Element-level diff of two scene indexes: added / removed / changed
    ids plus the fraction of elements preserved."""
    a, b = a or {}, b or {}
    ka, kb = set(a), set(b)

    def _j(d):
        return json.dumps(d, sort_keys=True, ensure_ascii=False, default=str)

    added = sorted(kb - ka)
    removed = sorted(ka - kb)
    changed = sorted(k for k in (ka & kb) if _j(a[k]) != _j(b[k]))
    unchanged = len(ka & kb) - len(changed)
    return {"added": added, "removed": removed, "changed": changed,
            "unchanged": unchanged,
            "preserved_fraction": unchanged / max(len(ka), len(kb), 1)}
