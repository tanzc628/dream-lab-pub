"""Tiny pinhole camera, in the same +Z convention as the task scripts."""


def project(points, f, width, height):
    pixels = set()
    for x, y, z in points:
        if z <= 0:
            continue
        u = f * x / z + width / 2
        v = f * y / z + height / 2
        if 0 <= u < width and 0 <= v < height:
            pixels.add((int(u), int(v)))
    return pixels


def coverage(points, f, width, height):
    return len(project(points, f, width, height)) / (width * height)
