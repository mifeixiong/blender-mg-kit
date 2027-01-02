"""Op modules. Importing this package registers every op in the CLI catalog."""
from . import primitives, spatial, networks, lines, particles, camera, plugin3d  # noqa: F401


def load_ops():
    """All ops are registered by the imports above; kept for CLI readability."""
    return None
