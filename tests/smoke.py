#!/usr/bin/env python3
"""Exercise an installed pi with a single streamed reply from a local model."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import tempfile
import threading


def exercise(pi, root):
    prompt = 'Smoke prompt ' + secrets.token_hex(8)
    reply = 'pi-smoke-' + secrets.token_hex(12)
    model = 'smoke-test'
    requests = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(5)
            requests.append(False)
            if self.path != '/v1/chat/completions':
                return self.send_error(404)
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 2**20:
                return self.send_error(400)
            data = json.loads(self.rfile.read(length))
            messages = data.get('messages', [])
            if (data.get('model') != model or data.get('stream') is not True
                    or not messages or messages[-1].get('role') != 'user'
                    or prompt not in json.dumps(messages[-1].get('content'))):
                return self.send_error(400)
            chunks = []
            for delta, reason in [({'role': 'assistant', 'content': reply[:9]}, None),
                                  ({'content': reply[9:]}, None), ({}, 'stop')]:
                event = {'id': 'chatcmpl-smoke', 'object': 'chat.completion.chunk',
                         'created': 1700000000, 'model': model, 'choices': [
                             {'index': 0, 'delta': delta, 'finish_reason': reason}]}
                chunks.append('data: ' + json.dumps(event) + '\n\n')
            body = (''.join(chunks) + 'data: [DONE]\n\n').encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            requests[-1] = True

    home, agent, work = (root / name for name in ('home', 'agent', 'work'))
    for directory in (home, agent, work):
        directory.mkdir()
    with ThreadingHTTPServer(('127.0.0.1', 0), Model) as server:
        config = {'providers': {'smoke': {
            'baseUrl': f'http://127.0.0.1:{server.server_port}/v1',
            'api': 'openai-completions', 'apiKey': 'local-placeholder',
            'models': [{'id': model}]}}}
        (agent / 'models.json').write_text(json.dumps(config), encoding='utf-8')
        # Pass only the test's own environment, independent of the caller's accounts.
        env = {'HOME': str(home), 'PI_CODING_AGENT_DIR': str(agent),
               'TMPDIR': str(root), 'PI_OFFLINE': '1', 'NO_COLOR': '1',
               'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin'}
        command = [str(pi), '--offline', '--no-session', '--no-extensions',
                   '--no-mcp', '--no-tools', '--no-skills', '--no-prompt-templates',
                   '--no-context-files', '--no-themes', '--no-approve',
                   '--provider', 'smoke', '--model', model, '-p', prompt]
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            with subprocess.Popen(command, env=env, cwd=work, start_new_session=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as proc:
                try:
                    out, err = proc.communicate(input=b'', timeout=45)
                except BaseException:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    raise
        finally:
            server.shutdown()
            thread.join()
    if proc.returncode or requests != [True] or out.strip() != reply.encode():
        raise SystemExit(f'pi smoke failed (exit {proc.returncode}, valid requests {requests})\n'
                         + err.decode('utf-8', 'replace')[-1000:])
    print('pi smoke passed (local streaming model)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pi', type=Path, help='absolute path to the installed pi executable')
    args = parser.parse_args()
    if not (args.pi.is_absolute() and args.pi.is_file() and os.access(args.pi, os.X_OK)):
        parser.error('expected an absolute path to the installed pi executable')
    with tempfile.TemporaryDirectory() as tmp:
        exercise(args.pi, Path(tmp).resolve())
