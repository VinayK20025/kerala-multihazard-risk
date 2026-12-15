# Contributing and preparing a GitHub upload

## Before editing

1. Read the [reproduction guide](reports/feature_study/REPRODUCE.md) and [data access notes](docs/DATA_ACCESS.md).
2. Keep downloaded sources, local inventories, cached products, and generated outputs in their documented data folders. They are ignored by Git because they may be large, restricted, or reproducible from inputs.
3. Record source URLs, product versions, access dates, terms, and checksums in the appropriate source and inventory records. Do not commit credentials, private reviewer files, restricted source data, or an unreviewed output raster.
4. Update the methods or release documentation when a scientific definition, input, or interpretation changes.

## Local repository checks

Review exactly what Git will include before staging or pushing:

    git status --short
    git diff --check
    git check-ignore -v data/raw/example.tif data/derived/example.parquet results/example.csv

For files you intend to publish, inspect size and licensing individually. GitHub blocks regular Git files larger than 100 MiB. Do not use a blanket force-add to include a file under an ignored data directory.

## Branch and upload workflow

Create a working branch for a change, review the staged diff, then push that branch:

    git switch -c docs-or-code-change
    git add -A
    git diff --cached --stat
    git diff --cached --check
    git commit -m "Document reproducible study workflow"
    git push -u origin docs-or-code-change

Replace the example branch and commit names with the change you are making. Add other intended source files explicitly. Use a pull request to merge into the default branch. Avoid git push --all; this repository may contain local backup branches that are not intended for GitHub.

Do not rewrite or force-push a branch that has already been shared. If a large file has already entered a commit that must be published, removing it in a later commit is not enough; clean the unpublished history or move the file to Git LFS before uploading.

## What the automated workflow checks

GitHub Actions compiles the Python package and parses tracked configuration and notebook files. It is a source-integrity check only. Full data processing and research reproduction require local inputs and are not run by the hosted workflow.
