"""Collect resources and notices, verify a relocated pi, then write a portable archive."""
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

WORK = Path(sys.argv[1])
VERSION, TARGET, COMPILER = sys.argv[2:5]
OUT = Path(sys.argv[5])
TSN = Path(os.environ["TSN_HOME"])
ROOT = WORK / "pi-tsn"
STAGE = WORK / "stage"
NAME = "@earendil-works/pi-coding-agent"
MODULES = STAGE / "node_modules"
PKG = MODULES / NAME
ASSETS = ROOT / "share/pi"


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


def copy(source, dest):
    require(not source.is_symlink() and source.is_file(), f"Missing or linked resource: {source.name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)


def assets():
    metadata = json.loads((PKG / "package.json").read_bytes())
    require(metadata["name"] == NAME and metadata["version"] == VERSION, "Wrong npm package")
    require("Permission is hereby granted" in (ROOT / "LICENSE").read_text(), "Missing upstream MIT license")
    for item in ("package.json", "README.md", "CHANGELOG.md"):
        copy(PKG / item, ASSETS / item)
    for folder in ("docs", "examples", "schemas"):
        shutil.copytree(PKG / folder, ASSETS / folder, symlinks=True)
    for glob in ("dist/modes/interactive/theme/*.json", "dist/modes/interactive/assets/*.png",
                 "dist/core/export-html/template.*", "dist/core/export-html/vendor/*.js"):
        matches = list(PKG.glob(glob))
        require(matches, f"No files matching {glob}")
        for src in matches:
            copy(src, ASSETS / src.relative_to(PKG))
    for theme in ("light", "dark"):
        json.loads((ASSETS / f"dist/modes/interactive/theme/{theme}.json").read_bytes())
    copy(MODULES / "@silvia-odwyer/photon-node/photon_rs_bg.wasm", ROOT / "libexec/photon_rs_bg.wasm")
    quick = MODULES / "quickjs-wasi"
    for src in [quick / "package.json", quick / "quickjs.wasm", *quick.glob("extensions/*/*.so")]:
        copy(src, ASSETS / "node_modules/quickjs-wasi" / src.relative_to(quick))


def notices():
    licenses = ROOT / "licenses"
    copy(Path(__file__).resolve().parents[1] / "LICENSE", licenses / "pi-tsn/LICENSE")
    for name in ("LICENSE-MIT", "LICENSE-APACHE", "THIRD_PARTY_NOTICES.md"):
        copy(TSN / name, licenses / "tsn" / name)
    graph = json.loads((STAGE / "package-lock.json").read_bytes())["packages"]
    records = []
    for location, entry in sorted(graph.items()):
        if not location:
            continue
        src = STAGE / location
        if not src.is_dir():
            continue
        require(src.resolve().is_relative_to(MODULES), "Unexpected dependency outside staging")
        meta = json.loads((src / "package.json").read_bytes())
        name = meta["name"]
        license_id = meta.get("license", "see package notices")
        records.append(dict(name=name, version=meta["version"], license=license_id, integrity=entry["integrity"]))
        dest = licenses / "npm" / location
        notices = [p for p in src.iterdir() if p.is_file() and
                   re.match(r"^(?:licen[cs]e|notice|copyright|copying|third[-_]party)", p.name, re.I)]
        if notices:
            for path in notices:
                copy(path, dest / path.name)
        elif name.startswith("@earendil-works/pi-") and license_id == "MIT":
            # The Pi monorepo publishes its license at the root of this archive.
            continue
        elif license_id == "Apache-2.0":
            copy(TSN / "LICENSE-APACHE", dest / "LICENSE")
        elif name == "data-uri-to-buffer" and (src / "README.md").is_file():
            copy(src / "README.md", dest / "README.md")
        elif name == "proxy-agent-negotiate" and license_id == "MIT":
            text = (ROOT / "LICENSE").read_text()
            author = meta["author"]
            if isinstance(author, dict):
                author = author["name"]
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "LICENSE").write_text("MIT License\n\nCopyright (c) " + author + "\n\nPermission is hereby granted" +
                                           text.split("Permission is hereby granted", 1)[1])
        else:
            raise SystemExit(f"Review missing license for {name} {meta['version']}")
    record = dict(package=NAME, version=VERSION, target=TARGET, compiler=COMPILER,
                  entry="dist/cli.js", dependencies=records)
    (ROOT / "BUILD.json").write_text(json.dumps(record, indent=2) + "\n")
    print(f"Recorded {len(records)} npm dependencies and tsn notices", flush=True)


def validate():
    # Keep an npm reference for comparison. Move the entire build tree so no
    # embedded source path can accidentally satisfy the native program's reads.
    check = WORK / "relocated installation"
    project = WORK / "empty project"
    home = WORK / "empty home"
    for d in (check, project, home):
        d.mkdir()
    stage = WORK / "reference"
    STAGE.rename(stage)
    install = check / "pi-tsn"
    ROOT.rename(install)
    cli = project / "pi"
    cli.symlink_to(os.path.relpath(install / "bin/pi", project))
    environment = dict(HOME=str(home), TERM="dumb", PI_OFFLINE="1", LC_ALL="C", TZ="UTC",
                       TMPDIR=str(WORK / "tmp"), NO_COLOR="1")
    reference = stage / "node_modules" / NAME / "dist/bundle/cli.js"
    node = shutil.which("node")
    # Limit PATH for native checks. Only the launcher's ordinary system tools
    # should be available, even on developers' machines with Node installed.
    tools = WORK / "tools"
    tools.mkdir()
    (tools / "readlink").symlink_to(shutil.which("readlink"))

    def run(native, *args):
        env = dict(environment, PATH=str(tools) if native else os.environ["PATH"])
        cmd = [cli] if native else [node, reference]
        proc = subprocess.run([*cmd, *args], env=env, cwd=project, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        if proc.returncode or proc.stderr:
            sys.stderr.buffer.write(proc.stderr[:2048])
            raise SystemExit(f"Failed {args[0]} for {'native' if native else 'Node'}")
        return proc.stdout

    for arg in ("--version", "--help"):
        node_output = run(False, arg)
        actual = run(True, arg)
        require(node_output == actual, f"{arg} differs from upstream")
        if arg == "--version":
            require(actual == (VERSION + "\n").encode(), "Wrong CLI version")
        else:
            require(b"--export" in actual and b"--model" in actual, "Incomplete help")
        print(f"{arg} OK ({len(actual)} bytes)", flush=True)

    timestamp = "2026-01-01T00:00:00.000Z"
    header = dict(type="session", version=3, id="example", timestamp=timestamp, cwd=str(project))
    entry = dict(type="message", id="12345678", parentId=None, timestamp=timestamp,
                 message=dict(role="user", content="pi-tsn \u4f60\u597d", timestamp=1767225600000))
    session = project / "input.jsonl"
    session.write_text(json.dumps(header) + "\n" + json.dumps(entry) + "\n")
    html = project / "output.html"
    expected = run(False, "--export", session.name, html.name)
    reference_html = html.read_bytes()
    html.unlink()
    require(run(True, "--export", session.name, html.name) == expected, "Unexpected export message")
    page = html.read_bytes()
    require(page == reference_html, "Generated HTML differs from upstream")
    data = re.search(rb'<script id="session-data"[^>]*>([^<]+)</script>', page)
    require(data and json.loads(base64.b64decode(data[1]))["entries"][0]["message"] == entry["message"],
            "Exported session payload differs")
    print(f"--export OK ({len(page)} bytes)", flush=True)
    # Exercise offline model discovery with a local-only provider, no real credentials.
    model = dict(id="pi-tsn-example", name="Example", contextWindow=8192, maxTokens=1024)
    provider = dict(baseUrl="http://127.0.0.1:1/v1", api="openai-completions",
                    apiKey="offline-test", models=[model])
    config = home / ".pi/agent"
    config.mkdir(exist_ok=True, parents=True)
    (config / "models.json").write_text(json.dumps({"providers": {"offline-test": provider}}))
    models = run(True, "--list-models", model["id"])
    require(b"pi-tsn-example" in models and b"offline-test" in models, "Local model not found")
    print("--list-models OK", flush=True)
    return install


def archive(install):
    OUT.mkdir(exist_ok=True, parents=True)
    name = f"pi-tsn-{VERSION}-{TARGET}.tar.gz"
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        result = Path(tmp) / name
        with tarfile.open(result, "w:gz", compresslevel=6) as tar:
            for path in [install, *sorted(install.rglob("*"))]:
                require(not path.is_symlink(), "Unexpected symlink in release")
                arc = str(path.relative_to(install.parent))
                info = tar.gettarinfo(str(path), arc)
                require(info.isdir() or info.isreg(), f"Unexpected tar entry {arc}")
                info.mode = 0o755 if info.isdir() or arc in ("pi-tsn/bin/pi", "pi-tsn/libexec/pi") else 0o644
                info.uid = info.gid = info.mtime = 0
                info.uname = info.gname = ""
                if info.isdir():
                    tar.addfile(info)
                else:
                    with path.open("rb") as f:
                        tar.addfile(info, f)
        result.replace(OUT / name)
    print(f"Built {name} ({(OUT / name).stat().st_size} bytes)")


if __name__ == "__main__":
    assets()
    notices()
    archive(validate())
