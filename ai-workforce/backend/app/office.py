"""가상 사무실 배치. 타일 좌표(1타일=16px). 저장할 때마다 새 버전(이전 버전은 보존)."""
from __future__ import annotations

import copy

from sqlalchemy import select

from . import models as M
from .core import audit, emit
from .db import session

FLOOR_W, FLOOR_H = 40, 26
ZONE_W, ZONE_H = 12, 7
SLOT_DX, SLOT_DY = 4, 4

DEFAULT_ZONES = [
    {"id": "lounge", "kind": "lounge", "name": "휴게 공간", "x": 1, "y": 1, "w": 12, "h": 6},
    {"id": "management", "kind": "dept", "dept": "management", "name": "PM 데스크", "x": 14, "y": 1, "w": 12, "h": 6},
    {"id": "meeting", "kind": "meeting", "name": "회의실", "x": 27, "y": 1, "w": 12, "h": 6},
    {"id": "planning", "kind": "dept", "dept": "planning", "name": "기획팀", "x": 1, "y": 9, "w": 12, "h": 7},
    {"id": "development", "kind": "dept", "dept": "development", "name": "개발팀", "x": 14, "y": 9, "w": 12, "h": 7},
    {"id": "design", "kind": "dept", "dept": "design", "name": "디자인팀", "x": 27, "y": 9, "w": 12, "h": 7},
    {"id": "qa", "kind": "dept", "dept": "qa", "name": "QA팀", "x": 1, "y": 18, "w": 12, "h": 7},
    {"id": "security", "kind": "dept", "dept": "security", "name": "보안팀", "x": 14, "y": 18, "w": 12, "h": 7},
    {"id": "operations", "kind": "dept", "dept": "operations", "name": "운영팀", "x": 27, "y": 18, "w": 12, "h": 7},
]
FURNITURE = [
    {"type": "sofa", "x": 2, "y": 2}, {"type": "plant", "x": 11, "y": 2}, {"type": "shelf", "x": 6, "y": 1},
    {"type": "table", "x": 31, "y": 3}, {"type": "plant", "x": 37, "y": 2}, {"type": "board", "x": 28, "y": 1},
    {"type": "vending", "x": 9, "y": 4}, {"type": "plant", "x": 13, "y": 16}, {"type": "plant", "x": 26, "y": 16},
    {"type": "water", "x": 38, "y": 24},
]


def default_layout() -> dict:
    return {"tile": 16, "floors": [{"floor": 1, "width": FLOOR_W, "height": FLOOR_H,
                                     "zones": copy.deepcopy(DEFAULT_ZONES),
                                     "furniture": copy.deepcopy(FURNITURE)}],
            "desks": []}


def current() -> dict:
    with session() as s:
        row = s.scalar(select(M.OfficeLayout).where(M.OfficeLayout.current.is_(True)).order_by(M.OfficeLayout.version.desc()))
        if row:
            return {"version": row.version, **row.data}
    return save(default_layout(), note="초기 배치", actor="system")


def save(data: dict, note: str = "", actor: str = "admin") -> dict:
    _validate(data)
    with session() as s:
        last = s.scalar(select(M.OfficeLayout.version).order_by(M.OfficeLayout.version.desc())) or 0
        for r in s.scalars(select(M.OfficeLayout).where(M.OfficeLayout.current.is_(True))):
            r.current = False
        clean = {k: v for k, v in data.items() if k != "version"}
        s.add(M.OfficeLayout(version=last + 1, data=clean, note=note, changed_by=actor))
    audit(actor, "office_layout", f"v{last + 1}", note=note)
    emit("office_updated", message=f"사무실 배치 v{last + 1}: {note}")
    return {"version": last + 1, **clean}


def history() -> list[dict]:
    with session() as s:
        return [{"version": r.version, "note": r.note, "changed_by": r.changed_by, "created_at": r.created_at.isoformat(),
                 "current": r.current}
                for r in s.scalars(select(M.OfficeLayout).order_by(M.OfficeLayout.version.desc()).limit(50))]


def restore(version: int, actor: str = "admin") -> dict:
    with session() as s:
        row = s.scalar(select(M.OfficeLayout).where(M.OfficeLayout.version == version))
        if not row:
            raise KeyError(version)
        data = copy.deepcopy(row.data)
    return save(data, note=f"v{version} 복원", actor=actor)


def _overlap(a: dict, b: dict) -> bool:
    return not (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"])


def _validate(data: dict) -> None:
    for f in data["floors"]:
        zs = f["zones"]
        for i, a in enumerate(zs):
            if a["x"] < 0 or a["y"] < 0 or a["x"] + a["w"] > f["width"] or a["y"] + a["h"] > f["height"]:
                raise ValueError(f"구역 {a['name']} 이(가) 층 밖으로 나감")
            for b in zs[i + 1:]:
                if _overlap(a, b):
                    raise ValueError(f"구역 겹침: {a['name']} / {b['name']}")
    seen = set()
    for d in data["desks"]:
        k = (d["floor"], d["x"], d["y"])
        if k in seen:
            raise ValueError(f"책상 자리 겹침: {k}")
        seen.add(k)


def _slots(zone: dict) -> list[tuple[int, int]]:
    out = []
    for yy in range(zone["y"] + 2, zone["y"] + zone["h"] - 1, SLOT_DY):
        for xx in range(zone["x"] + 1, zone["x"] + zone["w"] - 2, SLOT_DX):
            out.append((xx, yy))
    return out


def _find_free_rect(floor: dict, w: int, h: int) -> tuple[int, int] | None:
    for y in range(1, floor["height"] - h):
        for x in range(1, floor["width"] - w):
            r = {"x": x, "y": y, "w": w, "h": h}
            if not any(_overlap(r, {**z, "x": z["x"] - 1, "y": z["y"] - 1, "w": z["w"] + 2, "h": z["h"] + 2}) for z in floor["zones"]):
                return x, y
    return None


def ensure_dept_zone(data: dict, dept_id: str, name: str) -> tuple[int, dict]:
    """부서 구역이 없거나 가득 찼으면 빈 자리에 새 구역을, 그 층이 꽉 찼으면 새 층을 만든다."""
    desks = data["desks"]
    for f in data["floors"]:
        for z in f["zones"]:
            if z.get("dept") == dept_id:
                used = {(d["x"], d["y"]) for d in desks if d["floor"] == f["floor"]}
                if any(s not in used for s in _slots(z)):
                    return f["floor"], z
    for f in data["floors"]:
        pos = _find_free_rect(f, ZONE_W, ZONE_H)
        if pos:
            n = sum(1 for z in f["zones"] if z.get("dept") == dept_id)
            z = {"id": f"{dept_id}-{f['floor']}-{n + 1}", "kind": "dept", "dept": dept_id,
                 "name": name + (f" {n + 1}" if n else ""), "x": pos[0], "y": pos[1], "w": ZONE_W, "h": ZONE_H}
            f["zones"].append(z)
            return f["floor"], z
    nf = {"floor": len(data["floors"]) + 1, "width": FLOOR_W, "height": FLOOR_H, "zones": [], "furniture": []}
    data["floors"].append(nf)
    z = {"id": f"{dept_id}-{nf['floor']}-1", "kind": "dept", "dept": dept_id, "name": name, "x": 1, "y": 1,
         "w": ZONE_W, "h": ZONE_H}
    nf["zones"].append(z)
    return nf["floor"], z


def auto_place(actor: str = "system", only_missing: bool = True) -> dict:
    data = copy.deepcopy(current())
    data.pop("version", None)
    with session() as s:
        agents = list(s.scalars(select(M.Agent).where(M.Agent.employment != "retired")))
        depts = {d.id: d.name for d in s.scalars(select(M.Department))}
    active_ids = {a.id for a in agents}
    before = len(data["desks"])
    data["desks"] = [d for d in data["desks"] if d["agent_id"] in active_ids]  # 퇴사자 책상 비움(기록은 DB에 남음)
    placed = {d["agent_id"]: d for d in data["desks"]}
    changed = before != len(data["desks"])
    for a in agents:
        d = placed.get(a.id)
        dept = a.department_id or "operations"
        if d and only_missing:
            zone = _zone_by_id(data, d.get("zone"))
            if zone and zone.get("dept") == dept:
                continue
            data["desks"].remove(d)  # 부서가 바뀌었으면 새 부서로 이동
        floor, z = ensure_dept_zone(data, dept, depts.get(dept, dept))
        used = {(x["x"], x["y"]) for x in data["desks"] if x["floor"] == floor}
        slot = next(sl for sl in _slots(z) if sl not in used)
        data["desks"].append({"agent_id": a.id, "floor": floor, "zone": z["id"], "x": slot[0], "y": slot[1]})
        changed = True
    if not changed:
        return current()
    return save(data, note="자동 배치", actor=actor)


def _zone_by_id(data: dict, zid: str | None) -> dict | None:
    for f in data["floors"]:
        for z in f["zones"]:
            if z["id"] == zid:
                return z
    return None
