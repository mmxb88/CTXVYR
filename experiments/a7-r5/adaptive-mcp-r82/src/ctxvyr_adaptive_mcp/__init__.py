"""Experimental Linux MCP stdio companion for the pinned adaptive SDK."""
from .transport import DisconnectSafeStdio
from .cancellation import CancellableSupervisor, PeerWatch, PeerClosed

__version__ = "0.1.0a1"
__all__ = ["DisconnectSafeStdio", "CancellableSupervisor", "PeerWatch", "PeerClosed"]
