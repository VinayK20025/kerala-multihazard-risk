"""Recover only mapped positives from the WGS84 viewports in local KSDMA reference maps."""

import re

import pymupdf as pdf
import rasterio as rio
import shapely as sh
from pyproj import Transformer

from .base import OUT, RAW, REF, C, M, np, pd, read, require, save, sha


def viewport(page):
    doc = page.parent
    vp = doc.xref_get_key(page.xref, "VP")[1]

    def coords(text, key):
        match = re.search("/" + key + r"\s*\[([^\]]+)", text)
        require(match is not None, f"Missing {key}")
        return np.fromstring(match[1], sep=" ")

    x, y, x1, y1 = coords(vp, "BBox")
    reference = doc.xref_object(int(re.search(r"Measure (\d+)", vp)[1]))
    crs = doc.xref_object(int(re.search(r"GCS (\d+)", reference)[1]))
    require(
        "GCS_WGS_1984" in crs and "PROJCS" not in crs and page.rotation == 0,
        "Unverified map CRS",
    )
    require(
        np.allclose(coords(reference, "LPTS"), [0, 1, 0, 0, 1, 0, 1, 1]),
        "Unsupported corner convention",
    )
    sw, nw, ne, se = coords(reference, "GPTS").reshape(4, 2)
    require(
        np.allclose(sw, [se[0], nw[1]])
        and np.allclose(ne, [nw[0], se[1]])
        and sw[0] < 8.3
        and nw[0] > 12.8
        and sw[1] < 74.85
        and se[1] > 77.4,
        "Unexpected map bounds",
    )
    top = page.rect.height - y
    dx = (x1 - x) / (ne[1] - sw[1])
    dy = (y - y1) / (ne[0] - sw[0])
    return x, top, dx, dy, sw[1], ne[0]


def rings(items):
    run = []
    for item in items:
        kind = item[0]
        if kind == "l":
            a, b = tuple(item[1]), tuple(item[2])
            if run and run[-1] == a:
                run.append(b)
                continue
        if len(run) > 2:
            yield run
        run = []
        if kind == "l":
            run = [a, b]
        elif kind in ("qu", "re"):
            q = item[1]
            corners = (
                (q.ul, q.ur, q.lr, q.ll) if kind == "qu" else (q.tl, q.tr, q.br, q.bl)
            )
            yield [tuple(point) for point in corners]
        else:
            raise ValueError(f"Unsupported polygon primitive {kind}")
    if len(run) > 2:
        yield run


def even_odd(index, items):
    """XOR rings within one PDF path. Union is applied across painted paths."""
    result = set()
    for ring in rings(items):
        shape = sh.Polygon(ring)
        if shape.is_empty:
            continue
        result.symmetric_difference_update(
            index.query(shape, predicate="contains").tolist()
        )
    return result


def polygons(paths, index, kind):
    yellow = (1.0, 1.0, 0.0)
    hits = set()
    used = legend = 0
    for i, z in enumerate(paths):
        if kind == "fill":
            if z.get("fill") != yellow:
                continue
            bounds = z["rect"]
        else:
            if (
                z["type"] != "clip"
                or z["level"] != 2
                or paths[i + 1].get("color") != yellow
            ):
                continue
            bounds = z["scissor"]
        if bounds.x1 < 100 and bounds.y0 > 1000:
            legend += 1
            continue
        require(z["even_odd"], "Unexpected flood painting rule")
        hits.update(even_odd(index, z["items"]))
        used += 1
    require(legend == 1 and used and hits, "Unverified yellow flood legend or geometry")
    return np.array(sorted(hits), dtype=int), used


def markers(page, control, g):
    # Glyph centre offsets were measured from isolated legend symbols in the supplied PDFs.
    data = page.get_text("rawdict", flags=0)
    signs = []
    colours = set()
    for block in data["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if span["font"] != "ESRIDefaultMarker":
                    continue
                for c in span["chars"]:
                    if c["c"] != "!":
                        continue
                    u, v = (
                        np.asarray(c["origin"])
                        + np.array(C["marker_offset_em"]) * span["size"]
                    )
                    if u < 100 and v > 900:
                        colours.add(span["color"])
                        continue
                    signs.append((u, v, span["color"]))
    require(
        len(signs) > 0 and all(r[2] in colours for r in signs),
        "Unverified marker legend",
    )
    x, top, dx, dy, west, north = control
    lon, lat = zip(
        *[(west + (u - x) / dx, north - (v - top) / dy) for u, v, _ in signs],
        strict=True,
    )
    east, northing = Transformer.from_crs(4326, 32643, always_xy=True).transform(
        lon, lat
    )
    with rio.open(REF / "analysis_grid_250m.tif") as ref:
        rows, cols = rio.transform.rowcol(ref.transform, east, northing)
    grid = pd.MultiIndex.from_arrays([g.row, g.column])
    ids = grid.get_indexer(pd.MultiIndex.from_arrays([rows, cols]))
    require((ids >= 0).mean() > 0.8, "Marker location check failed")
    return np.unique(ids[ids >= 0]), len(signs), int((ids < 0).sum())


def extract(g):
    rows = []
    linked = []
    inventory = pd.read_csv(M / "MASTER_DATASET_INVENTORY.csv").set_index(
        "relative_path"
    )
    for key, file, hazard, year, agency, kind in C["map_sources"]:
        print("Checking", key, flush=True)
        path = RAW / file
        digest = sha(path)
        require(digest == inventory.loc[file, "sha256"], "Changed raw map")
        with pdf.open(path) as doc:
            p = doc[0]
            text = p.get_text()
            require(
                str(year) in text and agency in text and "KSDMA" in text,
                "Map attribution mismatch",
            )
            control = viewport(p)
            x, top, dx, dy, west, north = control
            index = sh.STRtree(
                sh.points(
                    x + (g.longitude.values - west) * dx,
                    top + (north - g.latitude.values) * dy,
                )
            )
            paths = p.get_drawings(extended=True)
            border = next(
                z
                for z in paths
                if z["type"] == "clip" and z["level"] == 1 and len(z["items"]) > 5000
            )
            inside = even_odd(index, border["items"])
            require(
                len(inside) / len(g) >= C["main_sheet_min_coverage"],
                "Boundary check failed",
            )
            outside = None
            if kind == "marker":
                ids, n, outside = markers(p, control, g)
            else:
                ids, n = polygons(paths, index, kind)
                # Clip by the printed state mask as well as by the frozen grid.
                ids = np.intersect1d(ids, list(inside))
            linked.append(
                pd.DataFrame({"source": key, "cell_id": g.cell_id.iloc[ids].to_numpy()})
            )
            rows.append(
                {
                    "source": key,
                    "path": path.as_posix(),
                    "sha256": digest,
                    "year": year,
                    "hazard": hazard,
                    "provider": "KSDMA / " + agency,
                    "representation": kind,
                    "source_objects": n,
                    "markers_off_grid": outside,
                    "mapped_cells": len(ids),
                    "boundary_fraction": len(inside) / len(g),
                    "viewport": ",".join(map(str, control)),
                    "limitation": "Annual map only. Coverage, dates within year and positional accuracy unresolved.",
                    "role": "reference presence only",
                    "independent": False,
                }
            )
            del index, paths
    save(OUT / "map_sources.csv", pd.DataFrame(rows))
    save(OUT / "map_cells.parquet", pd.concat(linked, ignore_index=True))


if __name__ == "__main__":
    from .base import G

    extract(read(G))
