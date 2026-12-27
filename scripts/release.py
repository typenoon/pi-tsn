"""Plan a release, verify the pinned compiler, and assemble the three downloads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import urlopen


TOOLS = json.loads(Path(__file__).with_name('tsn.json').read_text())
PACKAGE = '@earendil-works/pi-coding-agent'


def version(text):
    if not isinstance(text, str) or not re.fullmatch(r'(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}', text):
        raise ValueError(f'Expected a stable version, received {text!r}')
    return tuple(map(int, text.split('.')))


def upstream():
    with urlopen(f'https://registry.npmjs.org/{PACKAGE}/latest', timeout=30) as resp:
        info = json.load(resp)
    if info['name'] != PACKAGE or info.get('deprecated'):
        raise ValueError('Upstream npm package changed or was deprecated')
    version(info['version'])
    return info['version']


def needs_release(pi, releases):
    target = version(pi)
    for r in releases:
        if r['prerelease'] or r['draft']:
            continue
        tag = r['tag_name']
        if tag.startswith('v') and version(tag[1:]) >= target:
            return False
    return True


def plan():
    pi = upstream()
    data = subprocess.check_output(['gh', 'api', '--paginate', '--slurp',
                                   'repos/{owner}/{repo}/releases?per_page=100'])
    releases = [item for page in json.loads(data) for item in page]
    new = needs_release(pi, releases)
    print(f'Latest stable pi {pi}, build required = {new}')
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        print(f'pi={pi}', file=f)
        print(f'build={str(new).lower()}', file=f)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def compiler(platform, dest):
    target, expected = TOOLS['assets'][platform]
    v = TOOLS['version']
    version(v)
    url = f'https://github.com/typenoon/tsn/releases/download/v{v}/tsn-{target}.tar.gz'
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'tsn.tar.gz'
        subprocess.run(['curl', '-q', '--proto', '=https', '--proto-redir', '=https', '--retry', '3', '-fsSL',
                        url, '-o', str(path)], check=True)
        if digest(path) != expected:
            raise ValueError('Compiler checksum mismatch')
        dest.mkdir(parents=True, exist_ok=False)
        subprocess.run(['tar', '-xzf', str(path), '--strip-components=1', '-C', str(dest)], check=True)
    subprocess.run([str(dest / 'bin/tsn'), '--version'], check=True)


def checksums(pi, dest):
    version(pi)
    names = sorted(f'pi-tsn-{pi}-{p}.tar.gz' for p in TOOLS['assets'])
    if sorted(x.name for x in dest.iterdir()) != names:
        raise ValueError('Expected exactly one package per supported platform')
    lines = []
    for name in names:
        path = dest / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f'Invalid asset {name}')
        lines.append(f'{digest(path)}  {name}\n')
    (dest / 'SHA256SUMS').write_text(''.join(lines))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest='command', required=True)
    cmd.add_parser('plan')
    cmd.add_parser('latest')
    install = cmd.add_parser('compiler')
    install.add_argument('platform', choices=TOOLS['assets'])
    install.add_argument('directory', type=Path)
    collect = cmd.add_parser('checksums')
    collect.add_argument('version')
    collect.add_argument('directory', type=Path)
    args = parser.parse_args()
    if args.command == 'plan':
        plan()
    elif args.command == 'latest':
        print(upstream())
    elif args.command == 'compiler':
        compiler(args.platform, args.directory)
    else:
        checksums(args.version, args.directory)
