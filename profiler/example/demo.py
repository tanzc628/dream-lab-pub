from math import cos, sin
from profiler import stage
from projection import coverage


with stage("build"):
    points = [(cos(i / 270), sin(i / 270), 2 + i / 10_000) for i in range(30_000)]

with stage("measure"):
    for focus in (180, 240, 320):
        fraction = coverage(points, focus, 320, 240)
        print(f"f={focus}  occupied pixels={fraction:.2%}")
