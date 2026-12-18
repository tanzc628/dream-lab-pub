"""Run one trusted .py file with opt-in instrumentation on local imports."""
import argparse
import hashlib
import inspect
import json
from importlib.machinery import PathFinder, SourceFileLoader
from pathlib import Path
import runpy
import sys
from time import perf_counter_ns

# Also allow python /path/to/profiler from a task's own working directory.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import profiler


def parse_tools(specs, parser):
    modules = {}
    for spec in specs:
        module, _, functions = spec.partition(":")
        names = functions.split(",")
        if not all(s.isidentifier() for s in module.split(".") + names):
            parser.error("expected --tool package.module:func1,func2")
        if module in sys.modules:
            parser.error(f"{module} was loaded before the script started")
        modules.setdefault(module, set()).update(names)
    return modules


class InstrumentedLoader(SourceFileLoader):
    def exec_module(self, module):
        # Compile the exact bytes we fingerprint, including when a stale .pyc exists.
        data = self.get_data(self.path)
        self.finder.hashes[self.name] = hashlib.sha256(data).hexdigest()
        exec(self.source_to_code(data, self.path), module.__dict__)
        for name in self.finder.targets[self.name]:
            fn = getattr(module, name, None)
            if (not callable(fn) or inspect.isclass(fn) or inspect.iscoroutinefunction(fn)
                    or inspect.isgeneratorfunction(fn) or inspect.isasyncgenfunction(fn)
                    or getattr(fn, "__module__", None) != self.name):
                raise TypeError(f"{self.name}.{name} must be a local synchronous function")
            setattr(module, name, self.finder.recorder.wrap(f"{self.name}.{name}", fn))


class ToolFinder:
    def __init__(self, targets, recorder, root):
        self.targets = targets
        self.hashes = dict.fromkeys(targets)
        self.recorder = recorder
        self.root = root

    def find_spec(self, fullname, path, target=None):
        if fullname not in self.targets:
            return None
        spec = PathFinder.find_spec(fullname, path)
        if (not spec or not isinstance(spec.loader, SourceFileLoader)
                or not Path(spec.origin).resolve().is_relative_to(self.root)):
            raise ImportError(f"{fullname} must be a .py module under the script directory")
        loader = InstrumentedLoader(fullname, spec.origin)
        loader.finder = self
        spec.loader = loader
        return spec


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["creation", "replay"], required=True)
    parser.add_argument("--out", type=Path, required=True, help="new JSON file")
    parser.add_argument("--tool", action="append", required=True, metavar="MODULE:FN[,FN]")
    parser.add_argument("script", type=Path)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    opts = parser.parse_args()
    targets = parse_tools(opts.tool, parser)
    script = opts.script.resolve()
    if not script.is_file() or script.suffix != ".py":
        parser.error("script must be a Python source file")
    recorder = profiler._Recorder()
    finder = ToolFinder(targets, recorder, script.parent)
    names = sorted(f"{mod}.{fn}" for mod in targets for fn in targets[mod])
    report = dict(schema=1, mode=opts.mode, python=sys.version.split()[0],
                  script=script.name, script_sha256=hashlib.sha256(script.read_bytes()).hexdigest(),
                  source_sha256=finder.hashes, status="ok")
    with opts.out.open("x", encoding="utf-8", newline="\n") as output:
        sys.path.insert(0, str(script.parent))
        sys.argv[:] = [str(script), *opts.args]
        sys.meta_path.insert(0, finder)
        profiler._active = recorder
        recorder.start_ns = perf_counter_ns()
        try:
            runpy.run_path(str(script), run_name="__main__")
        except BaseException as exc:
            if not isinstance(exc, SystemExit) or exc.code not in (None, 0):
                report.update(status="failed", error=type(exc).__name__)
            raise
        finally:
            report.update(recorder.finish(names))
            profiler._active = None
            sys.meta_path.remove(finder)
            if report["unfinished"]:
                report["status"] = "incomplete"
            json.dump(report, output, ensure_ascii=False, separators=(",", ":"))
            output.write("\n")
            stats = report["summary"]
            print(f"[profiler] {report['status']}  {stats['tool_ns']/1e9:.6f}s / "
                  f"{stats['wall_ns']/1e9:.6f}s  share={stats['tool_share']:.2%}",
                  file=sys.stderr)
            for module, digest in finder.hashes.items():
                if not digest:
                    print(f"[profiler] {module} not imported", file=sys.stderr)


if __name__ == "__main__":
    main()
