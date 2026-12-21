"""Optional stateless Streamable HTTP MCP tools for an in-memory audit snapshot."""
import hmac
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from audit import markdown, preservation


def catalog(report, comparison=None):
    i = report["inventory"]
    tools = {
        "inspect_training_cache": ("Count saved checks, source groups and stale evidence.", lambda: i),
        "analyze_classification_errors": ("Find unresolved evidence and comparable historical disagreements.",
            lambda: dict(issues=report["issues"], disagreements=report["common_disagreements"])),
        "find_redundant_labels": ("Estimate adjacent same-label review opportunities. Never deletes checks.",
            lambda: dict(adjacent=i["adjacent_same_checks"], checked=i["checked"],
                         source_counts=report["label_group_counts"])),
        "benchmark_frame_sampling": ("Compare scripted span, not visual accuracy, under timing shifts.",
            lambda: report["timing"]),
        "evaluate_classifier_accuracy": ("Score comparable prior answers only. Selected checks are biased.",
            lambda: report["exact_history"]),
        "compare_vision_models": ("Read a paired comparison supplied at startup. Never sends media.",
            lambda: comparison or {"status":"No paired trials selected. Use the separate vision command."}),
        "run_preservation_tests": ("Run the two fixed repository preservation and package checks.", preservation),
        "generate_research_report": ("Read the complete aggregate report for this snapshot.", lambda: markdown(report))
    }
    return tools


def rpc(message, tools):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        raise ValueError
    method, params = message.get("method"), message.get("params", {})
    if not isinstance(method, str) or not isinstance(params, dict):
        raise ValueError
    if "id" not in message:
        return None
    reply = dict(jsonrpc="2.0", id=message["id"])
    if method == "initialize":
        version = params.get("protocolVersion")
        if version not in ("2025-03-26", "2025-06-18", "2025-11-25"):
            version = "2025-11-25"
        result = dict(protocolVersion=version, capabilities={"tools":{}},
                      serverInfo=dict(name="Handy Research", version="0.1.0"))
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools":[dict(name=k, description=v[0],
                                inputSchema=dict(type="object", properties={}, additionalProperties=False))
                           for k,v in tools.items()]}
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in tools or params.get("arguments", {}) != {}:
            return dict(reply, error=dict(code=-32602, message="Use a listed tool with empty arguments."))
        try:
            value = tools[name][1]()
            body = value if isinstance(value, str) else json.dumps(value, allow_nan=False)
            result = dict(content=[dict(type="text", text=body)], isError=False)
        except Exception:
            result = dict(content=[dict(type="text", text="Tool failed. Check the local console.")], isError=True)
    else:
        return dict(reply, error=dict(code=-32601, message="Unsupported method"))
    return dict(reply, result=result)


def server(report, comparison, port, token):
    tools = catalog(report, comparison)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_error(405)

        def do_POST(self):
            expected = f"127.0.0.1:{self.server.server_port}"
            if (self.path != "/mcp" or self.headers.get("Host") != expected
                    or self.headers.get("Origin") not in (None, "http://"+expected)):
                return self.send_error(403)
            if not hmac.compare_digest(self.headers.get("Authorization","").encode(),
                                       ("Bearer "+token).encode()):
                return self.send_error(401)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536 or self.headers.get_content_type() != "application/json":
                    raise ValueError
                self.connection.settimeout(10)
                reply = rpc(json.loads(self.rfile.read(size)), tools)
            except (ValueError, TypeError, RecursionError, TimeoutError):
                return self.send_error(400)
            if reply is None:
                self.send_response(202)
                self.end_headers()
                return
            raw = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(report, comparison, port):
    token = secrets.token_urlsafe(32)
    with server(report, comparison, port, token) as http:
        print(f"\nHandy Research   http://127.0.0.1:{http.server_port}/mcp")
        print(f"Private header   Authorization: Bearer {token}")
        print("Use only in the private connector settings. Do not paste the token into chat.")
        print("This snapshot is frozen. Press Ctrl+C to stop. Restart to refresh and replace the token.", flush=True)
        http.serve_forever()

