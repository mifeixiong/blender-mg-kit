"""mgkit — agent-first motion graphics for Blender, centred on Nemo Kit.

* :mod:`mgkit.nemo` — Nemo Kit bridge + declarative comp plan runner (primary).
* :mod:`mgkit.ops`  — 18 deterministic 3D "Set" generators fed into Nemo comps.
* :mod:`mgkit.adapters` — DSH channels (``blender_run`` headless / ``blender_py`` GUI).
"""
from .core import VERSION

__all__ = ["VERSION"]
