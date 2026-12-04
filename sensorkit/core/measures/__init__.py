"""Ready-to-use measurement types. Importing this package registers all of them.

Pick one in an app's ``sensorkit.app.json`` (``"measurement": {"type": ...}``).
See ``docs/MEASURES.md`` for each type's settings and metrics.
"""

from . import markers, ocr, regions  # noqa: F401
