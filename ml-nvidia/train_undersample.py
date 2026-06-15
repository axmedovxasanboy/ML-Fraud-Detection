"""
ml/train_undersample.py
=======================
Train FULL + HARD fraud models on the realistic dataset with random majority
UNDERSAMPLING (no class weighting — the resampling balances the classes).
Artifacts: ml/models/{algo}_{contract}_us.joblib ; report train_report_us.json.

RUN:  python ml/train_undersample.py --manifest feature_manifest_real.json
"""
from __future__ import annotations
import argparse

import train
import resample_undersample as R


def main(argv=None):
    p = argparse.ArgumentParser(description="Train with random majority undersampling.")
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
