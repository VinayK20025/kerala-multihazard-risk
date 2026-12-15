> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../feature_study/REPRODUCE.md).

# Label dependency and leakage audit

The initial dependency register contains 24 documented rule/predictor links from manuscript methods pp. 20–23. Flood slope is a direct positive-rule dependency; elevation enters hard-negative sampling. The manuscript also reports an exclusion for distance to river whose direct rule linkage needs reconciliation. Landslide, coastal flood, coastal erosion, drought, and wildfire dependencies are recorded separately.

Safe predictor configurations are recorded in `data/metadata/LEAKAGE_GUARD_CONFIGURATIONS.yaml`. Indirect redundancy is not quantified because a validated 33-variable predictor stack is not present in the current worktree. No models or ablation experiments were run.
