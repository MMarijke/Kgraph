"""CLI:  kgraph serve <folder>  |  kgraph demo  |  kgraph export <folder> -o graph.json"""
from __future__ import annotations

import argparse
import errno
import json
import sys
from pathlib import Path

from . import __version__
from .graph import KnowledgeGraph
from .server import serve

EXAMPLE_NOTES = Path(__file__).parent / "example_notes"


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="kgraph", description="Interactive knowledge graph for a folder of markdown notes.")
    ap.add_argument("--version", action="version", version=f"kgraph {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    def server_opts(p):
        p.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1, local only)")
        p.add_argument("--port", type=int, default=8765)
        p.add_argument("--open", action="store_true", help="open the browser")
        p.add_argument("-v", "--verbose", action="store_true", help="log every request")

    s = sub.add_parser("serve", help="start the web app for a folder of markdown files")
    s.add_argument("notes", nargs="?", default=".", help="folder of .md files (default: current directory)")
    server_opts(s)

    d = sub.add_parser("demo", help="start the web app on the bundled example notes")
    server_opts(d)

    e = sub.add_parser("export", help="write the graph as JSON")
    e.add_argument("notes", nargs="?", default=".")
    e.add_argument("-o", "--out", default="-", help="output file (default: stdout)")

    st = sub.add_parser("stats", help="print a summary of the graph")
    st.add_argument("notes", nargs="?", default=".")
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv if argv is not None else (sys.argv[1:] or ["demo"]))
    if args.cmd is None:
        ap.print_help()
        return 0
    try:
        if args.cmd == "serve":
            serve(args.notes, args.host, args.port, args.open, args.verbose)
        elif args.cmd == "demo":
            serve(str(EXAMPLE_NOTES), args.host, args.port, args.open, args.verbose)
        elif args.cmd == "export":
            text = json.dumps(KnowledgeGraph(args.notes).graph(), indent=2, ensure_ascii=False)
            if args.out == "-":
                print(text)
            else:
                Path(args.out).write_text(text, encoding="utf-8")
                print(f"wrote {args.out}")
        elif args.cmd == "stats":
            g = KnowledgeGraph(args.notes).graph()
            for k, v in g["stats"].items():
                print(f"{k:>10}: {v}")
            print("\ncommunities:")
            for c in g["communities"]:
                print(f"  {c['id']:>2}  {c['name']}  ({c['size']})")
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            print(f"error: port {getattr(args, 'port', '')} is already in use. Try --port <other>.", file=sys.stderr)
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
