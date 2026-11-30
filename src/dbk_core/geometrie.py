# -*- coding: utf-8 -*-
"""Geometrie-Hash: erkennt, ob ein Bauteil in Lage oder Größe verändert wurde.

Werte werden in Millimetern (Projektkoordinaten) übergeben und auf ein Raster
gerundet, damit Rechenrauschen keine Freigaben ungültig macht.
"""
from __future__ import unicode_literals

import hashlib
import json

RASTER_MM = 5.0


def _runde(wert, raster):
    return int(round(float(wert) / raster))


def geometrie_hash(geometrie, raster=RASTER_MM):
    """Kurzer Hash über Lage und Größe.

    ``geometrie`` ist ein dict mit
      - ``min``: [x, y, z] in mm (Bounding Box, Projektkoordinaten)
      - ``max``: [x, y, z] in mm
      - optional ``form``: z. B. "rechteck" oder "rund"
      - optional ``masse``: dict mit Maßen in mm, z. B. {"breite": 400, "hoehe": 300}
    """
    kanonisch = {
        "min": [_runde(w, raster) for w in geometrie["min"]],
        "max": [_runde(w, raster) for w in geometrie["max"]],
        "form": geometrie.get("form") or "",
        "masse": dict((k, _runde(v, raster)) for k, v in (geometrie.get("masse") or {}).items()),
    }
    text = json.dumps(kanonisch, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


DREHUNG_COS = 0.99996   # cos(0,5°): Achsen, die weniger abweichen, gelten als gleich ausgerichtet


def innerhalb_toleranz(alt, neu, toleranz_mm):
    """True, wenn ``neu`` gegenüber ``alt`` (Objektdaten) in Lage und Größe höchstens um
    ``toleranz_mm`` je Richtung bzw. je Maß abweicht, gleiche Form hat und nicht gedreht ist.

    Dann gilt der Durchbruch als unverändert – die Prüfungen bleiben gültig."""
    ga, gn = (alt or {}).get("geometrie") or {}, (neu or {}).get("geometrie") or {}
    if not ga or not gn or (ga.get("form") or "") != (gn.get("form") or ""):
        return False
    t = float(toleranz_mm) + 1e-6
    for k in ("min", "max"):
        if len(ga.get(k) or []) != 3 or len(gn.get(k) or []) != 3:
            return False
        if any(abs(float(a) - float(b)) > t for a, b in zip(ga[k], gn[k])):
            return False
    ma, mn = ga.get("masse") or {}, gn.get("masse") or {}
    if set(ma) != set(mn) or any(abs(float(ma[k]) - float(mn[k])) > t for k in ma):
        return False
    aa = ((alt or {}).get("ausrichtung") or {}).get("achsen")
    an = ((neu or {}).get("ausrichtung") or {}).get("achsen")
    if aa and an:
        for x, y in zip(aa, an):
            if sum(p * q for p, q in zip(x, y)) < DREHUNG_COS:
                return False
    return True
