"""Minimal, non-production probes for E/F/G lines.

Run with the Python 3.12 POC environment. Results are written to
results/efg_probe_results.json. Nothing here touches production stores.
"""
from __future__ import annotations

import json
import math
import sqlite3
import tempfile
import time
from pathlib import Path

import networkx as nx
import numpy as np
from scipy.optimize import least_squares
from shapely.geometry import LineString, Point, Polygon

OUT = Path(__file__).resolve().parents[1] / "results" / "efg_probe_results.json"


def shapely_probe() -> dict:
    square = Polygon([(0, 0), (10, 0), (10, 6), (0, 6)])
    round_offset = square.buffer(1.0, join_style="round")
    mitre_offset = square.buffer(1.0, join_style="mitre")
    bowtie = Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])
    return {
        "square_area": square.area,
        "square_perimeter": square.length,
        "contains_center": square.contains(Point(5, 3)),
        "intersects_edge": square.intersects(LineString([(-1, 3), (11, 3)])),
        "point_to_boundary_distance": Point(5, 3).distance(square.boundary),
        "hausdorff_square_to_round_offset": square.hausdorff_distance(round_offset),
        "round_offset_area": round_offset.area,
        "round_offset_expected": 60 + 32 + math.pi,
        "mitre_offset_area": mitre_offset.area,
        "mitre_offset_expected": 96.0,
        "bowtie_is_valid": bowtie.is_valid,
        "bowtie_area": bowtie.area,
        "note": "Shapely area/offset are exact for linear polygons; arcs require polygonal approximation and cannot prove exact arc requirements.",
    }


def scipy_repair_probe() -> dict:
    # Two variables: x, y. Hard target length 10 and y position 3.
    # x lower bound 0 protects against mirror solution; y bounded.
    def residual(v):
        x, y = v
        return np.array([math.hypot(x, y) - 10.0, y - 3.0])

    result = least_squares(residual, x0=np.array([5.0, 0.0]), bounds=([0.0, 0.0], [20.0, 20.0]))
    x, y = result.x
    return {
        "x": float(x),
        "y": float(y),
        "length": float(math.hypot(x, y)),
        "residual_norm": float(np.linalg.norm(result.fun)),
        "status": int(result.status),
        "nfev": int(result.nfev),
        "message": result.message,
        "bounds": [[0.0, 0.0], [20.0, 20.0]],
    }


def networkx_probe() -> dict:
    g = nx.Graph()
    g.add_edges_from([("p0", "p1"), ("p1", "p2"), ("p2", "p0"), ("p3", "p4")])
    components = [sorted(c) for c in nx.connected_components(g)]
    cycles = [sorted(c) for c in nx.cycle_basis(g)]
    return {
        "components": components,
        "component_count": len(components),
        "cycle_basis": cycles,
        "cycle_count": len(cycles),
        "note": "A cycle in a constraint graph is not automatically a conflict; it may be a legitimate closed loop.",
    }


def sqlite_probe() -> dict:
    n_records = 200
    n_updates = 300
    records = [
        {
            "id": f"run-{i}",
            "status": "completed",
            "steps": [{"index": j, "payload": "x" * 120} for j in range(20)],
        }
        for i in range(n_records)
    ]
    with tempfile.TemporaryDirectory() as td:
        json_path = Path(td) / "runs.json"
        db_path = Path(td) / "runs.db"

        t0 = time.perf_counter()
        for k in range(n_updates):
            records[k % n_records]["status"] = f"status-{k}"
            json_path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        json_seconds = time.perf_counter() - t0
        json_size = json_path.stat().st_size

        conn = sqlite3.connect(db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE runs (id TEXT PRIMARY KEY, status TEXT, payload TEXT, updated_at REAL)")
        conn.executemany(
            "INSERT INTO runs(id, status, payload, updated_at) VALUES (?,?,?,?)",
            [(r["id"], r["status"], json.dumps(r, ensure_ascii=False), 0.0) for r in records],
        )
        conn.commit()
        t1 = time.perf_counter()
        for k in range(n_updates):
            conn.execute(
                "UPDATE runs SET status=?, updated_at=? WHERE id=?",
                (f"status-{k}", time.time(), f"run-{k % n_records}"),
            )
        conn.commit()
        sqlite_seconds = time.perf_counter() - t1
        db_size = sum(p.stat().st_size for p in db_path.parent.glob(db_path.name + "*"))
        rows = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        conn.close()

    return {
        "records": n_records,
        "updates": n_updates,
        "full_json_seconds": json_seconds,
        "full_json_bytes_written_estimate": json_size * n_updates,
        "full_json_final_size": json_size,
        "sqlite_update_seconds": sqlite_seconds,
        "sqlite_final_size": db_size,
        "sqlite_rows": rows,
        "speedup": json_seconds / sqlite_seconds if sqlite_seconds else None,
        "note": "Baseline only; WAL, indexes and concurrency still need production design.",
    }


def main() -> None:
    result = {
        "E_shapely": shapely_probe(),
        "F_scipy_optimize": scipy_repair_probe(),
        "G1_networkx": networkx_probe(),
        "G3_sqlite": sqlite_probe(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
