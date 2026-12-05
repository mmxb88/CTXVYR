"""Hold a shared cooperative lock through admission and full retrieval checks."""
from .four_worker_snapshot import FourWorkerSnapshot
from .maintenance import reading, MaintenanceBusy


class SharedSnapshot(FourWorkerSnapshot):
    def __init__(self, root, project, manifest_sha):
        with reading(root) as locked_root:
            super().__init__(locked_root, project, manifest_sha)

    def lookup(self, as_of, keys, check=lambda: None):
        try:
            with reading(self.root):
                return super().lookup(as_of, keys, check)
        except MaintenanceBusy:
            return dict(status='unavailable', response=None, action_authorized=False, reason='maintenance_busy')
        except Exception:
            return dict(status='unavailable', response=None, action_authorized=False, reason='execution')
