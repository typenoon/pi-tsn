#!/usr/bin/env python3
"""Check pi's read and write tools via a local streaming OpenAI-compatible fixture."""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import tempfile
import threading


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def check(pi, root, tool):
    home, agent, project = [root / name for name in ("home", "agent", "project")]
    for directory in (home, agent, project):
        directory.mkdir()
    model = "offline-tool-test"
    prompt = f"Exercise {tool} {secrets.token_hex(8)}"
    filename = f"sample {secrets.token_hex(8)}.txt"
    path = project / filename
    payload = f"pi-{tool}-你好-{secrets.token_hex(24)}"
    reply = f"ok-{tool}-{secrets.token_hex(16)}"
    call_id = "call_" + secrets.token_hex(12)
    args = {"path": filename}
    if tool == "read":
        path.write_text(payload, encoding="utf-8")
    else:
        args["content"] = payload
    requests, failures = [], []

    def fixture(data):
        require(data.get("model") == model and data.get("stream") is True, "unexpected model or stream setting")
        names = [entry["function"]["name"] for entry in data["tools"]]
        require(names == [tool], f"unexpected tool allowlist {names!r}")
        msgs = data["messages"]
        require(msgs and len(requests) < 2, "unexpected request count")
        rec = {"roles": [m["role"] for m in msgs], "tools": names}
        if not requests:
            require(msgs[-1]["role"] == "user" and prompt in json.dumps(msgs[-1]), "missing prompt")
            require(payload not in json.dumps(data, ensure_ascii=False), "data in initial request")
            require((not path.exists()) if tool == "write" else path.is_file(), "wrong initial file state")
            first = {"index": 0, "id": call_id, "type": "function",
                     "function": {"name": tool, "arguments": ""}}
            encoded = json.dumps(args, ensure_ascii=False)
            events = [({"role": "assistant", "tool_calls": [first]}, None)]
            for fragment in (encoded[:6], encoded[6:15], encoded[15:]):
                delta = {"index": 0, "function": {"arguments": fragment}}
                events.append(({"tool_calls": [delta]}, None))
            events.append(({}, "tool_calls"))
        else:
            require(msgs[-2]["role"] == "assistant" and msgs[-1]["role"] == "tool", "tool result missing")
            call, = msgs[-2]["tool_calls"]
            require(call["id"] == call_id == msgs[-1]["tool_call_id"], "tool call ID changed")
            require(call["function"]["name"] == tool and json.loads(call["function"]["arguments"]) == args,
                    "tool name or arguments changed")
            content = msgs[-1]["content"]
            text = content if isinstance(content, str) else "".join(item.get("text", "") for item in content)
            rec["tool_chars"] = len(text)
            require(path.is_file() and not path.is_symlink() and path.read_bytes() == payload.encode(),
                    "wrong file contents before final reply")
            if tool == "read":
                require(payload in text, "missing file contents in read response")
            else:
                require(filename in text and "error" not in text.lower(), "write result missing or error")
            rec["file_matched"] = True
            rec["result_matched"] = True
            events = [({"role": "assistant", "content": reply[:8]}, None),
                      ({"content": reply[8:]}, None), ({}, "stop")]
        requests.append(rec)
        return events

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(5)
            try:
                require(self.path == "/v1/chat/completions", "unexpected endpoint")
                length = int(self.headers.get("Content-Length", 0))
                require(0 < length <= 2**20, "bad body length")
                events = fixture(json.loads(self.rfile.read(length)))
            except Exception as exc:
                failures.append(str(exc))
                return self.send_error(400)
            chunks = []
            for delta, reason in events:
                chunk = {"id": f"chatcmpl-fixture-{len(requests)}", "object": "chat.completion.chunk",
                         "created": 1700000000, "model": model,
                         "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
                chunks.append("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n")
            body = ("".join(chunks) + "data: [DONE]\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as server:
        config = {"providers": {"fixture": {
            "baseUrl": f"http://127.0.0.1:{server.server_port}/v1", "api": "openai-completions",
            "apiKey": "local-placeholder", "models": [{"id": model}]}}}
        (agent / "models.json").write_text(json.dumps(config), encoding="utf-8")
        env = {"HOME": str(home), "PI_CODING_AGENT_DIR": str(agent), "TMPDIR": str(root),
               "PI_OFFLINE": "1", "NO_COLOR": "1", "PATH": os.environ["PATH"]}
        cmd = [str(pi), "--offline", "--no-session", "--no-extensions", "--no-mcp",
               "--tools", tool, "--no-skills", "--no-prompt-templates", "--no-context-files",
               "--no-themes", "--no-approve", "--provider", "fixture", "--model", model, "-p", prompt]
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            with subprocess.Popen(cmd, cwd=project, env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True) as proc:
                try:
                    out, err = proc.communicate(input=b'', timeout=40)
                except BaseException:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    raise
        finally:
            server.shutdown()
            thread.join()
    print(json.dumps({"tool": tool, "exit": proc.returncode, "requests": requests,
                      "errors": failures, "reply_matched": out.strip() == reply.encode(),
                      "stderr_bytes": len(err), "file_bytes": len(payload.encode()),
                      "file_sha256": hashlib.sha256(payload.encode()).hexdigest()}, sort_keys=True), flush=True)
    require(not failures and len(requests) == 2, "model exchange failed")
    require(proc.returncode == 0 and not err and out.strip() == reply.encode(), "bad command result")
    require(list(project.iterdir()) == [path] and path.read_bytes() == payload.encode(), "unexpected project state")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pi", type=Path)
    opt = parser.parse_args()
    require(opt.pi.is_absolute() and opt.pi.is_file() and os.access(opt.pi, os.X_OK), "expected an absolute executable")
    for mode in ("read", "write"):
        with tempfile.TemporaryDirectory() as work:
            check(opt.pi, Path(work).resolve(), mode)
    print("Both local tool conversations passed")
