#!/usr/bin/env python3
"""Check discovery and command dispatch for newly installed TS and JS extensions."""

import argparse
import os
from pathlib import Path
import secrets
import signal
import subprocess
import tempfile


# Each invocation has a fresh profile. New files are created after installation,
# so a bundled extension or an earlier process cannot satisfy these checks.
def exercise(pi, root, language, explicit):
    home, agent, work = (root / name for name in ('home', 'agent', 'work'))
    for directory in (home, agent, work):
        directory.mkdir()
    folder = (root / 'extra' if explicit else agent / 'extensions') / 'sample'
    folder.mkdir(parents=True)
    entry = folder / ('index.ts' if language == 'ts' else 'index.js')
    marker = secrets.token_hex(8)
    argument = secrets.token_hex(8)
    param = 'pi'
    if language == 'ts':
        source = ('import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";\n'
                  f'const tag: string = "{marker}";\n')
        param = 'pi: ExtensionAPI'
    elif language == 'js-relative':
        (folder / 'helper.js').write_text(f'export const tag = "{marker}";\n', encoding='utf-8')
        source = 'import { tag } from "./helper.js";\n'
    else:
        source = f'const tag = "{marker}";\n'
    entry.write_text(source + 'import { appendFileSync } from "node:fs";\n'
                     + 'export default function (' + param + ''') {
    function record(event) {
        appendFileSync("events", tag + ":" + event + "\\n");
    }
    record("factory");
    pi.on("session_start", async event => record(event.reason));
    pi.registerCommand("smokecheck", {
        description: "Test a command handler",
        handler: async args => record("command:" + args),
    });
}
''', encoding='utf-8')
    env = {'HOME': str(home), 'PI_CODING_AGENT_DIR': str(agent),
           'TMPDIR': str(root), 'PI_OFFLINE': '1', 'NO_COLOR': '1',
           'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin'}
    command = [str(pi), '--offline', '--no-session', '--no-mcp', '--no-tools',
               '--no-skills', '--no-prompt-templates', '--no-context-files',
               '--no-themes', '--no-approve']
    if explicit:
        command.extend(['--no-extensions', '-e', str(entry)])
    command.extend(['-p', '/smokecheck ' + argument])
    with subprocess.Popen(command, env=env, cwd=work, start_new_session=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as proc:
        try:
            out, err = proc.communicate(input=b'', timeout=30)
        except BaseException:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise
    events = work / 'events'
    observed = events.read_text(encoding='utf-8').splitlines() if events.exists() else []
    expected = [marker + ':factory', marker + ':startup', marker + ':command:' + argument]
    if proc.returncode or observed != expected:
        print(f'Exit {proc.returncode}, observed {len(observed)} of {len(expected)} events')
        print(err.decode('utf-8', 'replace')[-1000:])
        return False
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pi', type=Path, nargs='+', help='absolute path to each pi to test')
    args = parser.parse_args()
    passed = True
    for i, pi in enumerate(args.pi, 1):
        if not (pi.is_absolute() and pi.is_file() and os.access(pi, os.X_OK)):
            parser.error('expected an absolute path to the installed pi executable')
        for language in ('ts', 'js', 'js-relative'):
            for explicit in (False, True):
                with tempfile.TemporaryDirectory() as tmp:
                    ok = exercise(pi, Path(tmp).resolve(), language, explicit)
                print(i, language, 'explicit' if explicit else 'discovered', 'PASS' if ok else 'FAIL')
                passed &= ok
    raise SystemExit(0 if passed else 1)
