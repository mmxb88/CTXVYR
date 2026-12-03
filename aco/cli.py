"""Local, bounded MCP entry point; never creates a source journal."""
import argparse
import sqlite3
import sys
from importlib.metadata import version
from pathlib import Path

from .journal import Journal, instant
from .logic import LogicCaps
from .mcp_stdio import StdioServer, WireCaps
from .retrieval import RetrievalCaps
from .sdk import CognitiveSession


def main(argv=None):
    parser = argparse.ArgumentParser(prog='aco')
    parser.add_argument('--version', action='version',
                        version='%(prog)s ' + version('ai-context-optimizer'))
    subs = parser.add_subparsers(dest='command', required=True)
    mcp = subs.add_parser('mcp', help='serve one existing project over local stdio')
    mcp.add_argument('--root', type=Path, required=True)
    mcp.add_argument('--project', required=True)
    mcp.add_argument('--source-epoch', required=True)
    mcp.add_argument('--as-of', required=True)
    args = parser.parse_args(argv)
    try:
        instant(args.as_of)
        with Journal.open_readonly(args.root, args.project) as journal:
            session = CognitiveSession(journal, args.source_epoch, args.as_of)
            server = StdioServer(session, wire=WireCaps(16384, 262144, 256),
                retrieval=RetrievalCaps(32, 256, 65536, 2097152, 131072),
                logic=LogicCaps(2048, 65536, 4194304, 20000, 131072),
                stability_options=dict(context_bytes=131072, report_bytes=131072,
                    loop_limits=dict(page_size=32, max_rows=2048, max_row_bytes=65536,
                        max_total_bytes=4194304, max_replay_visits=20000,
                        max_projection_entries=4096, max_attempts=10, max_stagnant=3,
                        max_cycle_period=3, max_receipts=64),
                    max_attempts_per_issue=3, max_proposals=8),
                inspection_bytes=131072)
            server.serve(sys.stdin.buffer, sys.stdout.buffer)
        return 0
    except (ValueError, OSError, sqlite3.Error, RecursionError):
        print('aco: local session refused', file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
