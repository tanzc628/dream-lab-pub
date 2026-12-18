"""CPU 3DGS renderer. Rows contain xyz, sigma, wxyz, RGB, alpha and optional SH."""
import math
from pathlib import Path

import numpy as np
from numba import njit
from PIL import Image

DC = 1 / math.sqrt(4 * math.pi)
FIELDS = ("x y z f_dc_0 f_dc_1 f_dc_2 opacity scale_0 scale_1 scale_2 "
          "rot_0 rot_1 rot_2 rot_3").split()


def save(path, pixels):
    Image.fromarray(np.rint(np.clip(pixels, 0, 1) * 255).astype("uint8")).save(path)


def _vertices(path):
    with Path(path).open("rb") as file:
        if (file.readline(128).strip() != b"ply" or
                file.readline(128).strip() != b"format binary_little_endian 1.0"):
            raise ValueError("Expected a binary little-endian PLY")
        count = None
        names = []
        for _ in range(512):
            fields = file.readline(1024).decode("ascii").strip().split()
            if fields == ["end_header"]:
                break
            if fields and fields[0] in ("comment", "obj_info"):
                continue
            if len(fields) == 3 and fields[:2] == ["element", "vertex"] and count is None:
                count = int(fields[2])
            elif (len(fields) == 3 and fields[0] == "property" and
                  fields[1] in ("float", "float32") and count is not None):
                names.append(fields[2])
            else:
                raise ValueError("Expected a vertex-only PLY with float32 properties")
        else:
            raise ValueError("Missing end_header")
        if not count or count < 1 or not set(FIELDS).issubset(names):
            raise ValueError("Missing Gaussian vertices or fields")
        dtype = np.dtype([(name, "<f4") for name in names])
        if file.tell() + count * dtype.itemsize > Path(path).stat().st_size:
            raise ValueError("Truncated PLY")
        return np.memmap(file, mode="r", offset=file.tell(), shape=(count,), dtype=dtype)


def _rest(n):
    if n not in (0, 9, 24, 45):
        raise ValueError("Expected spherical harmonics of degree 0 to 3")
    return [f"f_rest_{i}" for i in range(n)]


def _checked(g):
    g = np.asarray(g, dtype=np.float32)
    if g.ndim != 2 or not len(g) or g.shape[1] not in (14, 23, 38, 59):
        raise ValueError("Invalid Gaussian matrix shape")
    if (not np.isfinite(g).all() or (g[:, 3:6] <= 0).any() or
            ((g[:, 13] < 0) | (g[:, 13] > 1)).any()):
        raise ValueError("Expected finite data, positive scales and alpha in [0, 1]")
    norms = np.linalg.norm(g[:, 6:10], axis=1)
    if not np.allclose(norms, 1., atol=1e-4):
        raise ValueError("Expected unit quaternions")
    return np.ascontiguousarray(g)


def load(path):
    v = _vertices(path)
    rest = {key for key in v.dtype.names if key.startswith("f_rest_")}
    if rest != set(_rest(len(rest))):
        raise ValueError("SH fields must be numbered consecutively from zero")
    # Reorder the attributes once, then decode in place.
    columns = FIELDS[:3] + FIELDS[7:] + FIELDS[3:7] + _rest(len(rest))
    g = np.column_stack([v[k] for k in columns]).astype(np.float32, copy=False)
    if not np.isfinite(g).all():
        raise ValueError("Non-finite PLY attributes")
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        g[:, 3:6] = np.exp(g[:, 3:6])
        g[:, 6:10] /= np.linalg.norm(g[:, 6:10], axis=1, keepdims=True)
        g[:, 10:13] = .5 + DC * g[:, 10:13]
        g[:, 13] = 1 / (1 + np.exp(-np.clip(g[:, 13], -80, 80)))
    return _checked(g)


def write(path, g):
    g = _checked(g)
    fields = FIELDS + _rest(g.shape[1] - 14)
    header = ["ply", "format binary_little_endian 1.0", f"element vertex {len(g)}"]
    header.extend(f"property float {key}" for key in fields)
    a = g[:, 13].clip(1e-7, 1 - 1e-7)
    data = np.column_stack([g[:, :3], (g[:, 10:13] - .5) / DC, np.log(a / (1-a)),
                            np.log(g[:, 3:6]), g[:, 6:10], g[:, 14:]])
    with Path(path).open("xb") as file:
        file.write("\n".join(header + ["end_header", ""]).encode("ascii"))
        data.astype("<f4", copy=False).tofile(file)


def camera(c):
    """Validate and normalize pinhole intrinsics and a world-to-camera transform."""
    w, h = c["w"], c["h"]
    if not all(type(n) is int and n > 0 for n in (w, h)):
        raise ValueError("Expected positive integer image dimensions")
    fx, fy = (float(c.get(key, c.get("f"))) for key in ("fx", "fy"))
    cx, cy = float(c.get("cx", w/2)), float(c.get("cy", h/2))
    near = float(c.get("near", .001))
    if not np.isfinite([fx, fy, cx, cy, near]).all() or min(fx, fy, near) <= 0:
        raise ValueError("Invalid camera intrinsics or near plane")
    bg = np.asarray(c.get("background", [0, 0, 0]), dtype=np.float32)
    if bg.shape != (3,) or not np.all((bg >= 0) & (bg <= 1)):
        raise ValueError("Expected background RGB in [0, 1]")
    m = np.asarray(c["world_to_camera"], dtype=np.float64)
    if m.shape == (4, 4) and np.allclose(m[3], [0, 0, 0, 1]):
        m = m[:3]
    if (m.shape != (3, 4) or not np.isfinite(m).all() or
            not np.allclose(m[:, :3] @ m[:, :3].T, np.eye(3), atol=1e-4) or
            np.linalg.det(m[:, :3]) <= 0):
        raise ValueError("Expected a rigid 3x4 or 4x4 world_to_camera matrix")
    return w, h, fx, fy, cx, cy, near, bg, m


@njit
def _color(g, eye):
    # Real SH in increasing (degree, order), channel-major after the DC term.
    n = (len(g) - 14) // 3
    rgb = g[10:13].copy()
    if n:
        d = g[:3] - eye
        x, y, z = d / math.sqrt(d[0]*d[0] + d[1]*d[1] + d[2]*d[2])
        basis = (-.48860251*y, .48860251*z, -.48860251*x,
                 1.09254843*x*y, -1.09254843*y*z, .31539157*(3*z*z-1),
                 -1.09254843*x*z, .54627422*(x*x-y*y),
                 -.59004359*y*(3*x*x-y*y), 2.89061144*x*y*z,
                 -.45704580*y*(5*z*z-1), .37317633*z*(5*z*z-3),
                 -.45704580*x*(5*z*z-1), 1.44530572*z*(x*x-y*y),
                 -.59004359*x*(x*x-3*y*y))
        for channel in range(3):
            for j in range(n):
                rgb[channel] += basis[j] * g[14 + channel*n + j]
    return np.maximum(rgb, 0.0)


@njit
def _raster(g, w, h, fx, fy, cx, cy, near, bg, m, order, depth):
    trans = np.ones((h, w), np.float32)
    image = np.zeros((h, w, 3), np.float32)
    eye = np.empty(3, np.float64)
    for j in range(3):
        eye[j] = -(m[0, j]*m[0, 3] + m[1, j]*m[1, 3] + m[2, j]*m[2, 3])
    for k in order:
        p = g[k]
        z = depth[k]
        if z < near or p[13] < 1/255:
            continue
        u = (m[0, 0]*p[0] + m[0, 1]*p[1] + m[0, 2]*p[2] + m[0, 3]) / z
        v = (m[1, 0]*p[0] + m[1, 1]*p[1] + m[1, 2]*p[2] + m[1, 3]) / z
        x, y = u*fx + cx - .5, v*fy + cy - .5
        # Project each rotated sigma axis by the perspective Jacobian.
        r, i, j, l = p[6:10]
        xx, yy, xy = .3, .3, 0.
        axes = ((1-2*(j*j+l*l), 2*(i*j+r*l), 2*(i*l-r*j)),
                (2*(i*j-r*l), 1-2*(i*i+l*l), 2*(j*l+r*i)),
                (2*(i*l+r*j), 2*(j*l-r*i), 1-2*(i*i+j*j)))
        for a in range(3):
            dx, dy, dz = axes[a]
            zz = m[2, 0]*dx + m[2, 1]*dy + m[2, 2]*dz
            scale = p[3+a] / z
            ax = fx*scale*(m[0, 0]*dx + m[0, 1]*dy + m[0, 2]*dz - u*zz)
            ay = fy*scale*(m[1, 0]*dx + m[1, 1]*dy + m[1, 2]*dz - v*zz)
            xx += ax*ax
            yy += ay*ay
            xy += ax*ay
        rx, ry = 3*math.sqrt(xx), 3*math.sqrt(yy)
        if x+rx < 0 or y+ry < 0 or x-rx >= w or y-ry >= h:
            continue
        det = xx*yy - xy*xy
        if det <= 0 or not math.isfinite(det):
            raise ValueError("Ill-conditioned projected covariance")
        rgb = _color(p, eye)
        for iy in range(math.ceil(max(0., y-ry)), math.floor(min(h-1., y+ry))+1):
            b = iy-y
            for ix in range(math.ceil(max(0., x-rx)), math.floor(min(w-1., x+rx))+1):
                t = trans[iy, ix]
                if t < 1e-4:
                    continue
                a = ix-x
                radius2 = (yy*a*a - 2*xy*a*b + xx*b*b) / det
                if radius2 > 9:
                    continue
                alpha = min(.99, p[13]*math.exp(-.5*radius2))
                if alpha >= 1/255:
                    for j in range(3):
                        image[iy, ix, j] += t*alpha*rgb[j]
                    trans[iy, ix] = t*(1-alpha)
    for j in range(3):
        image[:, :, j] += trans * bg[j]
    return image


def render(g, c):
    g = _checked(g)
    params = camera(c)
    row = params[-1][2]
    depth = g[:, :3] @ row[:3] + row[3]
    order = np.argsort(depth, kind="stable")
    return _raster(g, *params, order, depth).clip(0, 1)
