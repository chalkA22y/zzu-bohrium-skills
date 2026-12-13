"""Marker module for the data-figures skill.

The *presence* of this file is how ``src/reproduce.py`` discovers the
``scripts/`` directory in every package layout the platform may use:

  * development tree          ->  <root>/scripts
  * installed skill           ->  /skills/weekly-skill/scripts
  * ARM bundle                ->  outputs/scripts  (and results/scripts)

Nothing here imports third-party packages, so it can always be imported
safely as a probe.
"""

SKILL_NAME = "data-figures"
SKILL_VERSION = "1.0.0"
MARKER = "locator.py"