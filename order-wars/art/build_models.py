"""Turn a few CC0 Kenney "Mini Arena" models into the compact form the 3D view draws (replay/ is not used: this is art, not market data).

  python -I build_models.py <folder holding the pack's "Models/GLB format">        writes ../web/assets/models3d.js

Reads each .glb (binary glTF) with the standard library, applies the node transforms (the soldier is taken in its rest pose), and gives every triangle one flat
colour sampled from the pack's colour map. Art: Kenney "Mini Arena", CC0 (see mini-arena/License.txt).
"""
import json
import os
import struct
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = ("character-soldier", "wall", "wall-gate", "banner", "tree", "column")
SIZES = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def read_glb(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"glTF":
        raise ValueError("not a glb file")
    doc, blob, at = None, b"", 12
    while at < len(data):
        n, kind = struct.unpack_from("<I4s", data, at)
        chunk = data[at + 8:at + 8 + n]
        if kind == b"JSON":
            doc = json.loads(chunk)
        else:
            blob = chunk
        at += 8 + n
    return doc, blob


def accessor(doc, blob, i):
    a = doc["accessors"][i]
    view = doc["bufferViews"][a["bufferView"]]
    code, size = SIZES[a["componentType"]]
    width = WIDTH[a["type"]]
    stride = view.get("byteStride") or size * width
    start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
    return [struct.unpack_from("<" + code * width, blob, start + k * stride) for k in range(a["count"])]


def matrix(node):
    """A node's 4x4 transform (column-major glTF → row lists)."""
    if "matrix" in node:
        m = node["matrix"]
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    tx, ty, tz = node.get("translation", (0, 0, 0))
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    sx, sy, sz = node.get("scale", (1, 1, 1))
    return [[(1 - 2 * (y * y + z * z)) * sx, (2 * (x * y - z * w)) * sy, (2 * (x * z + y * w)) * sz, tx],
            [(2 * (x * y + z * w)) * sx, (1 - 2 * (x * x + z * z)) * sy, (2 * (y * z - x * w)) * sz, ty],
            [(2 * (x * z - y * w)) * sx, (2 * (y * z + x * w)) * sy, (1 - 2 * (x * x + y * y)) * sz, tz],
            [0, 0, 0, 1]]


def times(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def model(path, colormap):
    doc, blob = read_glb(path)
    verts, faces, colours = [], [], []
    W, H = colormap.size

    def walk(i, parent):
        node = doc["nodes"][i]
        world = times(parent, matrix(node))
        if "mesh" in node:
            use = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]] if "skin" in node else world        # a skinned mesh is already in model space
            for p in doc["meshes"][node["mesh"]]["primitives"]:
                pos = accessor(doc, blob, p["attributes"]["POSITION"])
                uv = accessor(doc, blob, p["attributes"]["TEXCOORD_0"]) if "TEXCOORD_0" in p["attributes"] else [(0.5, 0.5)] * len(pos)
                idx = [x[0] for x in accessor(doc, blob, p["indices"])] if "indices" in p else list(range(len(pos)))
                base = len(verts)
                for x, y, z in pos:
                    verts.append([use[r][0] * x + use[r][1] * y + use[r][2] * z + use[r][3] for r in range(3)])
                for k in range(0, len(idx) - 2, 3):
                    tri = idx[k:k + 3]
                    u = sum(uv[j][0] for j in tri) / 3 % 1
                    v = sum(uv[j][1] for j in tri) / 3 % 1
                    colour = "#%02x%02x%02x" % colormap.getpixel((min(W - 1, int(u * W)), min(H - 1, int(v * H))))[:3]
                    if colour not in colours:
                        colours.append(colour)
                    faces.append([base + tri[0], base + tri[1], base + tri[2], colours.index(colour)])
        for child in node.get("children", []):
            walk(child, world)

    unit = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    for root in doc["scenes"][doc.get("scene", 0)]["nodes"]:
        walk(root, unit)
    low = [min(v[i] for v in verts) for i in range(3)]
    high = [max(v[i] for v in verts) for i in range(3)]
    height = high[1] - low[1] or 1
    mid = [(low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2]
    return {"v": [round(1000 * (v[i] - mid[i]) / height) for v in verts for i in range(3)], "f": [n for f in faces for n in f], "c": colours}


def main(folder):
    colormap = Image.open(os.path.join(folder, "Textures", "colormap.png")).convert("RGB")
    out = {name: model(os.path.join(folder, name + ".glb"), colormap) for name in NAMES}
    path = os.path.join(HERE, "..", "web", "assets", "models3d.js")
    with open(path, "w") as f:
        f.write('/* Kenney "Mini Arena" models, CC0. Built by art/build_models.py. Heights are 1000; v = x,y,z ..., f = i,j,k,colour ... */\nwindow.OW_MODELS='
                + json.dumps(out, separators=(",", ":")) + ";\n")
    print(", ".join(f"{k} {len(v['f']) // 4} triangles" for k, v in out.items()), f"· {os.path.getsize(path) // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1])
