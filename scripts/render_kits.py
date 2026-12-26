"""Render the three kit stacks to docs/renders/.

Boards come from the KiCad layouts (kicad-cli GLB export). Motors, standoffs,
stacking headers, battery, wheels, casters and the arm are simple stand-in shapes.

Needs: pip install vtk trimesh numpy pillow
Run:   python scripts/render_kits.py
Set KICAD_CLI / KICAD10_3DMODEL_DIR if KiCad is not in the default Windows place.
"""
import os
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import trimesh
import vtk
from PIL import Image, ImageDraw, ImageFont
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "renders"
CLI = os.environ.get("KICAD_CLI", r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe")
os.environ.setdefault("KICAD10_3DMODEL_DIR", r"C:\Program Files\KiCad\10.0\share\kicad\3dmodels")

PCB = 1.6
GAP = 15.0                    # standoff length
PITCH = PCB + GAP
CORNERS = [(4, 4), (96, 4), (4, 70), (96, 70)]

BLACK, DARK = (28, 28, 30), (55, 55, 60)
WHITE, SILVER = (232, 232, 228), (185, 190, 196)
GOLD, BRASS = (222, 180, 70), (190, 155, 80)
RED, BLUE, YELLOW = (200, 40, 40), (35, 95, 200), (235, 190, 30)
GREEN, ORANGE = (30, 110, 60), (240, 130, 30)


# ---------- geometry helpers (mm; X right, Y = -KiCad y, Z up) ----------
def part(mesh, color):
    return (mesh, color)


def box(x, y, z0, w, d, h, color, angle=0):
    """Box centred on board position (x, y), sitting on height z0."""
    m = trimesh.creation.box((w, d, h))
    if angle:
        m.apply_transform(trimesh.transformations.rotation_matrix(np.radians(angle), (0, 0, 1)))
    m.apply_translation((x, -y, z0 + h / 2))
    return part(m, color)


def cyl(p0, p1, r, color, sections=40):
    """Cylinder between two (x, board_y, z) points."""
    a, b = (np.array((p[0], -p[1], p[2]), float) for p in (p0, p1))
    return part(trimesh.creation.cylinder(radius=r, segment=[a, b], sections=sections), color)


def hexprism(x, y, z0, h, af, color):
    return cyl((x, y, z0), (x, y, z0 + h), af / np.sqrt(3), color, sections=6)


def wire(points, color, r=0.7):
    """Smooth tube through (x, board_y, z) control points (Catmull-Rom)."""
    p = np.array([(x, -y, z) for x, y, z in points], float)
    p = np.vstack([p[0], p, p[-1]])
    path = []
    for i in range(1, len(p) - 2):
        for t in np.linspace(0, 1, 12, endpoint=False):
            path.append(0.5 * ((2 * p[i]) + (-p[i - 1] + p[i + 1]) * t
                               + (2 * p[i - 1] - 5 * p[i] + 4 * p[i + 1] - p[i + 2]) * t ** 2
                               + (-p[i - 1] + 3 * p[i] - 3 * p[i + 1] + p[i + 2]) * t ** 3))
    path.append(p[-2])
    out = []
    for a, b in zip(path, path[1:]):
        if np.linalg.norm(b - a) > 1e-3:
            out.append(part(trimesh.creation.cylinder(radius=r, segment=[a, b], sections=10), color))
    return out


def move(parts, dz):
    out = []
    for m, c in parts:
        m = m.copy()
        m.apply_translation((0, 0, dz))
        out.append((m, c))
    return out


# ---------- boards ----------
def sexpr(text):
    stack = [[]]
    for tok in re.findall(r'"(?:\\.|[^"\\])*"|[()]|[^\s()"]+', text):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            node = stack.pop()
            stack[-1].append(node)
        else:
            stack[-1].append(tok.strip('"'))
    return stack[0][0]


def footprints(name):
    tree = sexpr((ROOT / name / f"{name}.kicad_pcb").read_text(encoding="utf-8"))
    for fp in (n for n in tree if isinstance(n, list) and n and n[0] == "footprint"):
        at = next(n for n in fp if isinstance(n, list) and n[0] == "at")
        ref = next((n[2] for n in fp if isinstance(n, list) and n[:2] == ["property", "Reference"]), "")
        angle = float(at[3]) if len(at) > 3 else 0.0
        yield ref, fp[1].split(":")[-1], float(at[1]) - 50, float(at[2]) - 50, angle


# Parts that have no 3D model: footprint name prefix -> (w, d, h, colour)
STAND_INS = {
    "USB_C_Receptacle": (8.9, 7.4, 3.2, SILVER),
    "IND-SMD_L7.3": (7.3, 6.8, 4.8, DARK),
    "IND-SMD_L4.4": (4.4, 4.2, 2.0, DARK),
    "IND-SMD_L11.5": (11.5, 10.5, 5.0, DARK),
    "SW_Push": (5.1, 5.1, 1.5, SILVER),
    "Diodes_PowerDI3333": (3.3, 3.3, 0.8, BLACK),
    "VSON-10": (3.0, 2.0, 0.8, BLACK),
    "VQFN-20": (4.6, 3.6, 0.9, BLACK),
    "WQFN-16": (3.0, 3.0, 0.8, BLACK),
    "HTSSOP-16": (4.4, 5.0, 1.1, BLACK),
}


def stand_ins(name):
    out = []
    for _, fp, x, y, a in footprints(name):
        if fp.startswith("SK12D07"):
            out += [box(x, y, PCB, 8.6, 4.4, 4.7, SILVER, a), box(x - 1, y, PCB + 4.7, 2, 2, 3, BLACK, a)]
        elif fp.startswith("BAT-TH"):
            out += battery_holder(x, y, PCB)
        else:
            for key, (w, d, h, color) in STAND_INS.items():
                if fp.startswith(key):
                    out.append(box(x, y, PCB, w, d, h, color, a))
    return out


def load_board(name, tmp):
    glb = Path(tmp) / f"{name}.glb"
    subprocess.run([CLI, "pcb", "export", "glb", "--force", "--subst-models", "--include-silkscreen",
                    "--include-soldermask", "--include-pads", "-o", str(glb),
                    str(ROOT / name / f"{name}.kicad_pcb")],
                   check=True, capture_output=True)
    scene = trimesh.load(glb)
    by_color = {}
    for node in scene.graph.nodes_geometry:
        if re.match(r"J1_", node):          # replaced by the stacking header
            continue
        T, gname = scene.graph[node]
        mesh = scene.geometry[gname].copy()
        mesh.apply_transform(T)
        v = mesh.vertices * 1000
        mesh.vertices = np.c_[v[:, 0] - 50, -(v[:, 2] - 50), v[:, 1]]
        material = getattr(mesh.visual, "material", None)
        rgba = getattr(material, "baseColorFactor", None)
        if rgba is None:
            rgba = getattr(material, "main_color", (150, 150, 150, 255))
        rgb = np.array(rgba[:3], float)
        if rgb.max() <= 1:
            rgb *= 255
        by_color.setdefault(tuple(int(c) for c in rgb), []).append(trimesh.Trimesh(mesh.vertices, mesh.faces, process=False))
    return [(trimesh.util.concatenate(ms), c) for c, ms in by_color.items()] + stand_ins(name)


# ---------- hardware ----------
def stacking_header():
    """2x12 female header on top, long pins below the board."""
    out = [box(50.07, 4.57, PCB, 30.7, 5.1, 8.5, BLACK)]
    for i in range(12):
        for row in range(2):
            x, y = 36.1 + 2.54 * i, 3.3 + 2.54 * row
            out.append(box(x, y, -11.0, 0.64, 0.64, 11.0 + PCB + 0.3, GOLD))
            out.append(box(x, y, PCB + 8.5, 1.1, 1.1, 0.05, (8, 8, 8)))
    return out


def screw(x, y, z, r=2.8, down=False):
    s = -1 if down else 1
    return [cyl((x, y, z), (x, y, z + s * 1.8), r, SILVER), cyl((x, y, z + s * 1.8), (x, y, z + s * 1.85), r * 0.45, DARK, 6)]


def standoffs(z0, length, color=BRASS):
    return [hexprism(x, y, z0, length, 5.5, color) for x, y in CORNERS]


def battery_holder(x, y, z):
    out = [box(x, y, z, 75.7, 21, 2.5, BLACK)]
    for s in (-1, 1):
        out.append(box(x, y + s * 9.8, z, 75.7, 1.4, 12, BLACK))
        out.append(box(x + s * 36.4, y, z, 3, 21, 16, BLACK))
        out.append(box(x + s * 33.8, y, z + 9, 2.2, 6, 6, SILVER))
    out.append(cyl((x - 32.5, y, z + 11.8), (x + 32.5, y, z + 11.8), 9.2, BLUE))
    out.append(cyl((x + 32.5, y, z + 11.8), (x + 33.2, y, z + 11.8), 3.5, SILVER))
    return out


def motor_assembly(side):
    """N20 gear motor, encoder, bracket and wheel under the drive base. side: -1 left, +1 right."""
    def X(x):                     # measured from the left edge, mirrored for the right
        return x if side < 0 else 100 - x
    y, z = 37.05, -5.0

    def block(x0, x1, w, h, color, zc=z):
        return box(X((x0 + x1) / 2), y, zc - h / 2, x1 - x0, w, h, color)

    out = [block(7, 16, 12, 10, BRASS), block(16, 30, 12, 10, SILVER), block(30, 31, 10, 8, WHITE),
           block(31, 32.6, 12, 11, GREEN, z - 0.4),
           cyl((X(32.6), y, z), (X(34.6), y, z), 3.5, DARK),
           cyl((X(-4), y, z), (X(7), y, z), 1.5, SILVER)]
    for gx in (9, 11.5, 14):      # gearbox plates
        out.append(block(gx, gx + 0.5, 12.3, 10.3, SILVER))
    # bracket: strap round the motor, two ears screwed through the board (M2)
    bx = 14.6 if side < 0 else 85.5
    out.append(box(bx, y, -11.6, 9, 15, 1.5, WHITE))
    for s, hole_y in ((-1, 28.1), (1, 46.0)):
        out.append(box(bx, y + s * 6.9, -11.6, 9, 1.4, 11.6, WHITE))
        out.append(box(bx, hole_y - s * 0.3, -2, 9, 4.6, 2, WHITE))
        out += screw(bx, hole_y, PCB, 1.9) + screw(bx, hole_y, -2, 1.9, down=True)
    # wheel, 34 mm
    for x0, x1, r, color in ((-6.5, 0.5, 17, BLACK), (-6.8, 0.8, 13, YELLOW), (-7.4, 1.4, 3.5, YELLOW)):
        out.append(cyl((X(x0), y, z), (X(x1), y, z), r, color, 72))
    for k in range(5):
        a = 2 * np.pi * k / 5
        p = (y + 8 * np.cos(a), z + 8 * np.sin(a))
        out.append(cyl((X(-7), *p), (X(1), *p), 2.6, DARK))
    return out


def caster(y):
    """Ball caster screwed with two M3, touching the same ground as the 34 mm wheels."""
    out = [box(50, y, -3, 21, 9, 3, BLACK), cyl((50, y, -3), (50, y, -17), 7.5, BLACK)]
    ball = trimesh.creation.icosphere(subdivisions=4, radius=6)
    ball.apply_translation((50, -y, -16))
    out.append((ball, SILVER))
    for x in (43, 57):
        out += screw(x, y, PCB) + screw(x, y, -3, down=True)
    return out


def loose_battery(z_floor, z_terminal):
    """Cell holder next to the stack, wired to the screw terminal of the power board."""
    hx, hy = 50, 98
    out = battery_holder(hx, hy, z_floor)
    for k, (color, tx) in enumerate(((RED, 12.6), (BLACK, 17.6), (YELLOW, 22.6), (WHITE, 27.6))):
        sx = hx - 37 if k < 2 else hx - 34
        out += wire([(sx, hy - 6 + 2 * k, z_floor + 5), (tx - 2, hy - 9, z_floor + 8),
                     (tx - 3, 84, z_terminal - 2), (tx, 76, z_terminal + 2), (tx, 70.5, z_terminal)], color, 0.65)
    return out


def servo(center, up, along):
    """SG90: `up` is the shaft direction, `along` the long side of the case. Returns (parts, shaft tip)."""
    c, u, a = (np.array(v, float) for v in (center, up, along))
    w = np.cross(u, a)
    R = np.eye(4)
    R[:3, 0], R[:3, 1], R[:3, 2], R[:3, 3] = a, w, u, c

    def local(mesh, offset, color):
        mesh.apply_translation(offset)
        mesh.apply_transform(R)
        return part(mesh, color)

    parts = [local(trimesh.creation.box((22.8, 12.2, 22)), (0, 0, 0), BLUE),
             local(trimesh.creation.box((32.2, 12.2, 2.4)), (0, 0, 6), BLUE),
             local(trimesh.creation.cylinder(radius=5.9, height=4, sections=40), (5.5, 0, 13), BLUE),
             local(trimesh.creation.cylinder(radius=2.4, height=4, sections=24), (5.5, 0, 16.5), WHITE)]
    return parts, c + a * 5.5 + u * 18.5


def arm(z_top):
    """Five-servo arm on a printed plate (stand-in shapes, not the real printed parts).

    Coordinates here are already in render space (Y = -board y)."""
    zp = z_top + 12
    out = []
    for x, y in ((26.4, 25.1), (73.7, 49.0)):
        out.append(hexprism(x, y, z_top, 12, 4.0, BRASS))
        out += screw(x, y, zp + 3, 1.9)
    out.append(box(50, 37, zp, 56, 32, 3, ORANGE))

    def bar(p, q, width, thick, color=ORANGE):
        p, q = np.array(p, float), np.array(q, float)
        d = q - p
        m = trimesh.creation.box((np.linalg.norm(d), thick, width))
        m.apply_transform(trimesh.geometry.align_vectors((1, 0, 0), d / np.linalg.norm(d)))
        m.apply_translation((p + q) / 2)
        return part(m, color)

    def joint(p, r=6, thick=16):
        p = np.array(p, float)
        return part(trimesh.creation.cylinder(radius=r, segment=[p - (0, thick / 2, 0), p + (0, thick / 2, 0)], sections=40), WHITE)

    # 1: base rotation
    s, tip = servo((44.5, -37, zp + 14), (0, 0, 1), (1, 0, 0))
    out += s
    zt = tip[2]
    out.append(part(trimesh.creation.cylinder(radius=13, segment=[(50, -37, zt), (50, -37, zt + 3)], sections=60), ORANGE))
    # 2: shoulder, 3: elbow, 4: wrist
    shoulder = np.array((50.0, -37.0, zt + 17))
    elbow = shoulder + (-24, 0, 62)
    wrist = elbow + (62, 0, 16)
    for p, along in ((shoulder, (0, 0, -1)), (elbow, (-0.35, 0, -0.94)), (wrist, (-0.97, 0, -0.25))):
        case = p - np.array(along) * 5.5
        s, _ = servo(case + (0, -4, 0), (0, 1, 0), along)
        out += s
        out.append(joint(p + (0, 12.5, 0), 5, 2))
    out.append(box(50, 37, zt + 3, 26, 18, 2, ORANGE))
    for side in (13, -13.5):
        off = np.array((0, side, 0))
        out.append(bar(shoulder + off, elbow + off, 11, 2.5))
        out.append(bar(elbow + off, wrist + off, 10, 2.5))
    out.append(bar(shoulder + (0, -13.5, -13), shoulder + (0, -13.5, 0), 12, 2.5))
    # 5: gripper
    s, _ = servo(wrist + (16, -1, -4), (0, 1, 0), (1, 0, 0))
    out += s
    g = wrist + (32, 8, -4)
    out.append(bar(wrist + (26, 8, -4), g + (4, 0, 0), 14, 6))
    for s_ in (-1, 1):
        out.append(bar(g + (3, 0, 4 * s_), g + (20, 0, 10 * s_), 3.5, 5, WHITE))
        out.append(bar(g + (19, 0, 10 * s_), g + (33, 0, 4 * s_), 3.5, 5, WHITE))
    return out


# ---------- assembly ----------
KITS = {
    "A": ("Kit A: power, compute, light", ["power", "compute", "light"]),
    "B": ("Kit B: drive base, power, compute, sense", ["drive", "power", "compute", "sense"]),
    "C": ("Kit C: power, compute, arm", ["power", "compute", "servo"]),
}
LABELS = {"drive": "Drive base", "power": "Power", "compute": "Compute", "sense": "Sense",
          "light": "Light", "servo": "Arm"}


def assemble(kit, boards, explode=0.0):
    names = KITS[kit][1]
    parts, labels = [], []
    step = PITCH + explode
    for i, name in enumerate(names):
        z = i * step
        level = boards[name] + stacking_header()
        if i + 1 < len(names):
            level += standoffs(PCB, GAP)
        else:
            for x, y in CORNERS:
                level += screw(x, y, PCB)
        if i:
            for x, y in CORNERS:        # male end of the standoff below
                level.append(cyl((x, y, -1), (x, y, PCB), 1.45, BRASS))
        if name == "drive":
            level += motor_assembly(-1) + motor_assembly(1) + caster(17.1) + caster(68.0)
        if name == "servo":
            level += arm(PCB)
        parts += move(level, z)
        labels.append((LABELS[name], z + 1))
    if "drive" in names and not explode:   # cell cable: drive base terminal to power terminal
        za, zb = PCB + 6, names.index("power") * step + PCB + 6
        for color, tx in ((RED, 12.6), (BLACK, 17.6), (YELLOW, 22.6), (WHITE, 27.6)):
            parts += wire([(tx, 70.5, za), (tx, 75, za + 1), (tx - 1.5, 75.5, (za + zb) / 2),
                           (tx, 75, zb - 1), (tx, 70.5, zb)], color, 0.65)
    if "drive" not in names:            # feet, and the cell next to the stack
        foot = 15.0
        parts += standoffs(-foot, foot, BLACK)
        parts += loose_battery(-foot, names.index("power") * step + PCB + 6)
    return parts, labels


# ---------- rendering ----------
def actor(mesh, color):
    pts = vtk.vtkPoints()
    pts.SetData(numpy_to_vtk(np.asarray(mesh.vertices, np.float32), deep=True))
    faces = np.c_[np.full(len(mesh.faces), 3), mesh.faces].astype(np.int64).ravel()
    cells = vtk.vtkCellArray()
    cells.ImportLegacyFormat(numpy_to_vtkIdTypeArray(faces, deep=True))
    poly = vtk.vtkPolyData()
    poly.SetPoints(pts)
    poly.SetPolys(cells)
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputData(poly)
    normals.SetFeatureAngle(35)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(normals.GetOutputPort())
    a = vtk.vtkActor()
    a.SetMapper(mapper)
    p = a.GetProperty()
    p.SetColor(*(c / 255 for c in color))
    p.SetAmbient(0.12)
    p.SetDiffuse(0.85)
    metal = color in (SILVER, GOLD, BRASS)
    p.SetSpecular(0.45 if metal else 0.08)
    p.SetSpecularPower(25)
    return a


def render(parts, labels, title, path, azimuth=-35, elevation=28, size=(2000, 1600)):
    ren = vtk.vtkRenderer()
    ren.SetBackground(0.95, 0.955, 0.965)
    by_color = {}
    for m, c in parts:
        by_color.setdefault(c, []).append(m)
    for c, ms in by_color.items():
        ren.AddActor(actor(trimesh.util.concatenate(ms), c))
    ren.RemoveAllLights()
    for pos, k in (((-0.5, 0.6, 1.0), 0.75), ((1.0, 0.2, 0.4), 0.35), ((-0.3, -1.0, 0.3), 0.2)):
        light = vtk.vtkLight()
        light.SetLightTypeToCameraLight()
        light.SetPosition(*pos)
        light.SetIntensity(k)
        ren.AddLight(light)
    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(8)
    win.AddRenderer(ren)
    win.SetSize(*size)

    cam = ren.GetActiveCamera()
    bounds = np.array(ren.ComputeVisiblePropBounds()).reshape(3, 2)
    centre = bounds.mean(axis=1)
    az, el = np.radians(azimuth), np.radians(elevation)
    # azimuth 0 looks from the front (the edge opposite the stack connector)
    direction = np.array((np.sin(az) * np.cos(el), -np.cos(az) * np.cos(el), np.sin(el)))
    cam.SetFocalPoint(*centre)
    cam.SetPosition(*(centre + direction * 900))
    cam.SetViewUp(0, 0, 1)
    cam.SetViewAngle(18)
    ren.ResetCamera()
    cam.Zoom(1.04)
    ren.ResetCameraClippingRange()
    win.Render()

    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(win)
    grab.ReadFrontBufferOff()
    grab.Update()
    data = grab.GetOutput()
    w, h, _ = data.GetDimensions()
    pixels = vtk.util.numpy_support.vtk_to_numpy(data.GetPointData().GetScalars())
    img = Image.fromarray(pixels.reshape(h, w, -1)[::-1].copy())

    draw = ImageDraw.Draw(img)
    try:
        big, small = ImageFont.truetype("arialbd.ttf", 52), ImageFont.truetype("arial.ttf", 38)
    except OSError:
        big = small = ImageFont.load_default()
    draw.text((50, 36), title, fill=(25, 25, 35), font=big)
    right = np.array((np.cos(az), np.sin(az), 0))
    for text, level_z in labels:
        corners = np.array([(x, y, level_z) for x in (0, 100) for y in (0, -74)], float)
        point = corners[np.argmax(corners @ right)]
        ren.SetWorldPoint(*point, 1)
        ren.WorldToDisplay()
        px, py, _ = ren.GetDisplayPoint()
        py = h - py
        tx = min(px + 110, w - 260)
        draw.line((px, py, tx - 10, py), fill=(90, 90, 100), width=3)
        draw.text((tx, py - 22), text, fill=(25, 25, 35), font=small)
    img.save(path)


# ---------- clearance check ----------
def clearance(kit, boards):
    """Report where parts of one board reach into the underside of the board above."""
    names = KITS[kit][1]
    cell = 0.5

    def height_map(parts, fn, start):
        grid = np.full((200, 200), start, float)
        for m, _ in parts:
            pts = np.vstack([m.vertices, trimesh.sample.sample_surface(m, int(m.area * 8) + 1, seed=1)[0]])
            i = np.floor(pts[:, 0] / cell).astype(int)
            j = np.floor(-pts[:, 1] / cell).astype(int)
            ok = (i >= 0) & (i < 200) & (j >= 0) & (j < 148)     # under the upper board only
            fn.at(grid, (i[ok], j[ok]), pts[ok, 2])
        return grid

    for low, high in zip(names, names[1:]):
        top = height_map(boards[low], np.maximum, -1e9)
        bottom = height_map(boards[high], np.minimum, 1e9) + PITCH
        over = top - bottom
        where = np.argwhere(over > 0.1)
        if len(where):
            x, y = where.mean(axis=0) * cell
            print(f"  CLASH kit {kit}: {low} parts hit {high} underside by {over.max():.1f} mm, around x={x:.0f} y={y:.0f}")
        else:
            print(f"  kit {kit}: {low} -> {high} clear, smallest gap {(-over[over > -1e8]).min():.1f} mm")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        names = {n for _, stack in KITS.values() for n in stack}
        boards = {n: load_board(n, tmp) for n in sorted(names)}
    for kit, (title, stack) in KITS.items():
        clearance(kit, boards)
        parts, labels = assemble(kit, boards)
        render(parts, labels, title, OUT / f"kit_{kit}.png")
        parts, labels = assemble(kit, boards, explode=32)
        render(parts, labels, title + " (exploded)", OUT / f"kit_{kit}_exploded.png", azimuth=145, elevation=12, size=(1800, 2000))
        if "drive" in stack:
            parts, _ = assemble(kit, boards)
            render(parts, [], title + " (from below)", OUT / f"kit_{kit}_underside.png", azimuth=-30, elevation=-35)
        print("rendered kit", kit)


if __name__ == "__main__":
    main()
