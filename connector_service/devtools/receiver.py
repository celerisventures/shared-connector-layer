"""Stands in for a product's webhook endpoint.

    python -m connector_service.devtools.receiver memry 5202
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

from connector_service.application.events import SIGNATURE_HEADER, verify_signature
from connector_service.config.settings import load_settings


def main() -> None:
    product, port = sys.argv[1], int(sys.argv[2])
    webhook = load_settings().webhook_for(product)
    if webhook is None:
        sys.exit(f"No webhook is set up for {product}")

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            good = verify_signature(webhook.secret, body, self.headers.get(SIGNATURE_HEADER, ""))
            if good:
                event = json.loads(body)
                print(f"{product} got {event['type']} {event['id']} for {event['connectionId']}", flush=True)
            else:
                print(f"{product} refused a request with a bad signature", flush=True)
            self.send_response(204 if good else 401)
            self.end_headers()

        def log_message(self, *args):
            pass

    print(f"{product} receiver on http://127.0.0.1:{port}", flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
