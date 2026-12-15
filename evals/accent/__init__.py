"""How often the pronunciation check (accent/) is right, wrong, or says nothing.

    python -m evals.accent fetch   gets the recordings, about 1.5 GB, into ~/.cache/diablo/accent-eval
    python -m evals.accent train   learns accent/falls.json and accent/beats.json from four fifths of the words
    python -m evals.accent         scores the check on the fifth it was never shown, and on sentences
    python -m evals.accent bank    holds the accents of the practice lines against the dictionaries

It runs in the service's own environment (deploy/accent-install.sh) with evals/accent/requirements.txt on top, not in CI:
tests/test_accent.py is the small one that does. What it found is in docs/pronunciation.md.

The recordings: single words by two native speakers from WaniKani and Tofugu (CC BY-SA 4.0), sentences by many from
FLEURS (CC BY 4.0). The accents: the Kanjium list (CC BY-SA 4.0). Wrong accents, wrong lengths and stress are made from
the native recordings with WORLD (alter.py): the voice stays a person's, only the one thing is changed. Open JTalk's own
voices are no test: on a short word they do not follow the accent they are given. No recording is kept in this repo.
"""
