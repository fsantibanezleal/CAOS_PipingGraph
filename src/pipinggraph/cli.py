"""Explicit local file workflows for engineering drawing evidence."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from . import __version__


def _read(path: Path):
    if path.stat().st_size > 15 * 1024**2:
        raise ValueError("Input exceeds 15 MiB.")
    return json.loads(path.read_text(encoding="utf-8"))


def _sources(paths):
    result = {}
    total = 0
    for path in paths:
        if path.stat().st_size > 15 * 1024**2:
            raise ValueError("A source PDF exceeds 15 MiB.")
        data = path.read_bytes()
        total += len(data)
        if total > 15 * 1024**2:
            raise ValueError("Source pack exceeds 15 MiB.")
        digest = sha256(data).hexdigest()
        if digest in result:
            raise ValueError("Duplicate source PDF.")
        result[digest] = data
    return result


def _write(path: Path, data: bytes):
    if not path.is_absolute():
        raise ValueError("Choose an absolute output path under your external data directory.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"pipinggraph {__version__}")
    sub = parser.add_subparsers(dest="action", required=True)
    extract = sub.add_parser("extract", help="Extract actual vector PDF evidence from an explicit issue manifest.")
    extract.add_argument("--manifest", required=True, type=Path)
    extract.add_argument("--source", required=True, action="append", type=Path)
    extract.add_argument("--output", required=True, type=Path)
    infer = sub.add_parser("reconstruct", help="Compute candidate continuations; the result remains a hypothesis.")
    infer.add_argument("graph", type=Path)
    infer.add_argument("--method", choices=("greedy", "global", "selective"), default="selective")
    infer.add_argument("--epsilon", type=float, default=0)
    infer.add_argument("--unmatched", type=float, default=0.025)
    infer.add_argument("--output", required=True, type=Path)
    validate = sub.add_parser("validate", help="Validate graph and optionally replay original source bytes.")
    validate.add_argument("graph", type=Path)
    validate.add_argument("--source", action="append", type=Path, default=[])
    export = sub.add_parser("export", help="Export a review representation or a separately guarded DEXPI candidate.")
    export.add_argument("graph", type=Path)
    export.add_argument("--format", choices=("json", "graphml", "dexpi"), default="json")
    export.add_argument("--source", action="append", type=Path, default=[])
    export.add_argument("--output", required=True, type=Path)
    benchmark = sub.add_parser("benchmark", help="Run an explicitly requested offline synthetic study.")
    benchmark.add_argument("--output", required=True, type=Path)
    benchmark.add_argument("--seed", type=int, default=104729)
    benchmark.add_argument("--variants", type=int, default=6)
    args = parser.parse_args(argv)
    try:
        from .schema import json_bytes, validate_bundle
        if args.action == "extract":
            from .extraction import extract_documents
            graph = extract_documents(_sources(args.source), _read(args.manifest))
            _write(args.output, json_bytes(graph))
            print(f"Extracted {len(graph['sheets'])} sheets and {len(graph['nodes'])} source occurrences.")
        elif args.action == "reconstruct":
            from .matching import reconstruct
            graph = reconstruct(_read(args.graph), method=args.method, epsilon=args.epsilon, unmatched=args.unmatched)
            _write(args.output, json_bytes(graph))
            print("Reconstruction hypothesis exported; inspect ambiguity and source witnesses.")
        elif args.action == "validate":
            graph = validate_bundle(_read(args.graph), source_pdfs=_sources(args.source) if args.source else None)
            print(f"Graph valid; source verification: {graph['source_verification']['status']}.")
        elif args.action == "export":
            from .exports import export_json, export_graphml, export_dexpi
            graph = _read(args.graph)
            if args.format == "json":
                _write(args.output, export_json(graph))
            elif args.format == "graphml":
                _write(args.output, export_graphml(graph))
            else:
                data, receipt, sidecar = export_dexpi(graph, source_pdfs=_sources(args.source) if args.source else None)
                _write(args.output.with_suffix(".receipt.json"), json_bytes(receipt))
                _write(args.output.with_suffix(".review.json"), sidecar)
                if data:
                    _write(args.output, data)
                print("DEXPI admission receipt exported. A source file or imported review is not authenticated engineering approval.")
                return 0 if data else 2
        else:
            from .benchmark import run_benchmark
            summary = run_benchmark(args.output, seed=args.seed, variants=args.variants)
            print(f"Completed grouped synthetic study; {summary['split_counts']['test']} held-out packs.")
        return 0
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(2, f"pipinggraph refused: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
