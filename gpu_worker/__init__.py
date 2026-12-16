"""Private VoxCPM GPU worker.

Makes audio for the Koda Voice server over the contract in docs/gpu-worker-contract.md.
It knows nothing about users, keys or voices: each job carries everything it needs.
"""

CONTRACT_VERSION = "1"
