"""A tiny fake Ollama server used by the tests (and handy for offline demos of the HTTP path)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def make_server(responder, models=("qwen2.5-coder:7b",)):
    """responder(system, user) -> reply text."""
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/api/tags":
                raw = json.dumps({"models": [{"name": m} for m in models]}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(raw))); self.end_headers()
                self.wfile.write(raw)
            else:
                self.send_response(404); self.end_headers()

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n))
            system = body["messages"][0]["content"]
            user = body["messages"][1]["content"]
            text = responder(system, user)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()

            def chunk(obj):
                data = (json.dumps(obj) + "\n").encode()
                self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")

            for i in range(0, len(text), 17):
                chunk({"message": {"role": "assistant", "content": text[i:i + 17]}, "done": False})
            chunk({"message": {"role": "assistant", "content": ""}, "done": True,
                   "prompt_eval_count": len(system + user) // 4, "eval_count": len(text) // 4})
            self.wfile.write(b"0\r\n\r\n")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"
