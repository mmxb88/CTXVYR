"""R91 local stdio host configuration generator; emits JSON, never edits host settings."""
import argparse
import json
import os
from pathlib import Path
from ctxvyr_local_mcp.unified_launcher import config


def host_config(python, config_file):
    python, config_file = Path(python), Path(config_file)
    if not python.is_absolute() or not config_file.is_absolute():
        raise ValueError('absolute paths required')
    # Keep the venv path, not its resolved symlink to the system interpreter.
    if not python.is_file() or not os.access(python, os.X_OK):
        raise ValueError('interpreter unavailable')
    mode, _ = config(config_file)
    if mode != 'direct':
        raise ValueError('R91 local agent profile only supports direct lookup')
    return {'mcpServers': {'ctxvyr': {'command': str(python), 'args': ['-m', 'ctxvyr_local_mcp', '--config', str(config_file)]}}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--python', required=True, type=Path)
    p.add_argument('--config', required=True, type=Path)
    a = p.parse_args()
    try:
        print(json.dumps(host_config(a.python, a.config), indent=2, ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError):
        p.exit(2, 'Invalid local agent configuration\n')


if __name__ == '__main__':
    main()
