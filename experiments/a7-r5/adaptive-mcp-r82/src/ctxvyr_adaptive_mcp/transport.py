"""R80: handle a disconnected stdio peer at the trusted transport boundary.
Not cancellation: synchronous lookup may finish before the broken pipe is observed.
"""
from .adapter import AdaptiveStdio

class DisconnectSafeStdio(AdaptiveStdio):
    def serve(self, reader, writer):
        try:
            return super().serve(reader, writer)
        except BrokenPipeError:
            # The inherited finally closes the session. Never attempt a reply.
            return None
