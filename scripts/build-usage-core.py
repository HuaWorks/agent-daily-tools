"""Build the self-contained usage helper and collect the notices for its linked packages."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

core = Path(__file__).resolve().parents[1] / "shared/usage"


def build(system, arch, output, notices):
    env = dict(os.environ, GOOS=system, GOARCH=arch, CGO_ENABLED="0")
    tool = shutil.which("go")
    if tool is None:
        cache = core.parents[1] / "build"
        local_go = cache / "go-sdk/go/bin" / ("go.exe" if os.name == "nt" else "go")
        if not local_go.is_file():
            raise SystemExit("Install Go (see shared/usage/go.mod) and add go to PATH.")
        tool = str(local_go)
        env.setdefault("GOPATH", str(cache / "go-path"))
        env.setdefault("GOCACHE", str(cache / "go-cache"))

    def go(*args, **kwargs):
        return subprocess.run([tool, *args], cwd=core, env=env, check=True, **kwargs)
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    go("build", "-mod=readonly", "-trimpath", "-buildvcs=false", "-ldflags=-s -w", "-o", str(output), ".")
    goroot = Path(go("env", "GOROOT", capture_output=True, text=True).stdout.strip())
    licenses = {"Go runtime": (goroot / "LICENSE").read_text()}
    fmt = "{{if .Module}}{{.Module.Path}}|{{.Module.Dir}}|{{.Dir}}{{end}}"
    packages = go("list", "-mod=readonly", "-deps", "-f", fmt, ".", capture_output=True, text=True).stdout
    for item in filter(None, packages.splitlines()):
        module, root, package = item.split("|")
        if Path(root) == core:
            continue
        directory = Path(package)
        while directory.is_relative_to(root):
            for file in directory.iterdir():
                if file.is_file() and file.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")):
                    label = module + "/" + file.relative_to(root).as_posix()
                    if label not in licenses:
                        licenses[label] = file.read_text(encoding="utf-8", errors="replace")
            directory = directory.parent
    path = Path(notices)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n\n".join(label + "\n" + licenses[label] for label in sorted(licenses)), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("system", "arch", "output", "notices"):
        parser.add_argument(key)
    args = parser.parse_args()
    build(args.system, args.arch, args.output, args.notices)
