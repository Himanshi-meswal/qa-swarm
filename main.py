"""Entry point for the QA Swarm web UI.

Launches the FastAPI app (API + single-page dashboard) with uvicorn.

    python main.py                 # http://localhost:8080
    python main.py --port 9000     # custom port
    python main.py --reload        # auto-reload on code changes (dev)

The documentation knowledge base is loaded once at startup; the UI lets you
upload reports, run QA, browse requirements, and review past runs.
"""
from __future__ import annotations

import argparse

import uvicorn


def main() -> None:
    ap = argparse.ArgumentParser(description="QA Swarm web UI server.")
    ap.add_argument("--host", default="0.0.0.0", help="bind address")
    ap.add_argument("--port", type=int, default=8080, help="port (default 8080)")
    ap.add_argument("--reload", action="store_true", help="auto-reload (dev)")
    args = ap.parse_args()

    url = f"http://{args.host}:{args.port}"
    print(f"\n{'='*60}")
    print(f"  🔗 QA Swarm Dashboard: {url}")
    print(f"{'='*60}\n")
    uvicorn.run("qa_swarm.api:app", host=args.host, port=args.port,
                reload=args.reload)


if __name__ == "__main__":
    main()
