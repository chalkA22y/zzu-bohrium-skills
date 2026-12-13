"""Tolerant intra-package imports.

Modules in this package use both relative (``from . import ingest``) and
top-level (``import ingest``) forms. This shim provides ``pkg_import(name)``
that falls back gracefully, so the tree works whether scripts/ is imported as
a package or flattened onto sys.path (ARM bundle layouts do the latter).
"""
import importlib
import sys


def pkg_import(*names):
    """Import modules locally, trying package-relative then top-level."""
    mods = []
    for name in names:
        mod = None
        try:
            mod = importlib.import_module("." + name, "scripts")
        except (ImportError, ValueError):
            pass
        if mod is None:
            try:
                mod = importlib.import_module(name)
            except ImportError:
                # last resort: the module's own directory on path
                import os
                here = os.path.dirname(os.path.abspath(__file__))
                if here not in sys.path:
                    sys.path.insert(0, here)
                mod = importlib.import_module(name)
        mods.append(mod)
    return mods if len(mods) > 1 else mods[0]