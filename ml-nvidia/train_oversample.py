"""
ml/train_oversample.py
======================
Train FULL + HARD fraud models on the realistic dataset with random minority
OVERSAMPLING (no class weighting). At ratio=1.0 the TRAIN set ~doubles
(~31.7M rows) — slower / more memory than the other methods.
Artifacts: ml/models/{algo}_{contract}_os.joblib ; report train_report_os.json.

RUN:  python ml/train_oversample.py --manifest feature_manifest_real.json
"""
from __future__ import annotations
import argparse

import train
import resample_oversample as R


def main(argv=None):
    p = argparse.ArgumentParser(description="Train with random minority oversampling.")
    p.add_argument("--manifest", default="feature_manifest_real.json")
    p.add_argument("--algos", nargs="+", default=["lgbm", "lr"],
                   choices=["lgbm", "lr", "xgb", "catboost"])
    p.add_argument("--contracts", nargs="+", default=["full", "hard"],
                   choices=["full", "hard"])
    p.add_argument("--ratio", type=float, default=1.0,
                   help="target minority:majority after resampling (1.0 = balanced)")
    p.add_argument("--quick", type=int, default=0, metavar="N")
    p.add_argument("--device", default="cpu", choices=["cpu", "gpu"],
                   help="gpu => xgb/catboost on the GB10; lgbm/lr stay on CPU")
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args(argv)
    train.train_with_resampler(R.resample, tag=R.TAG, method=R.NAME,
                               manifest=a.manifest, contracts=a.contracts,
                               algos=a.algos, ratio=a.ratio, quick=a.quick, seed=a.seed,
                               device=a.device)


if __name__ == "__main__":
    main()
