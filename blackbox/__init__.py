"""Black Box: records what AI coding agents do and flags cheating.

Subpackages:
    detector     - static checks that spot cheating in a code change (person A)
    recorder     - captures agent actions into a tamper-evident ledger (person B)
    checkpoints  - git snapshots taken before/after agent runs
    api          - Flask API that serves ledger data to the dashboard (person B)
"""

__version__ = "0.1.0"
