# Nightly README (WOR-183)

For the separate, opt-in two-original command see [Nightly pair](NIGHTLY_PAIR.md).

This optional standalone module is for an already admitted, manually verified
root README.md. It neither installs a service nor creates files in Drive.
Keep the native Docs cohort and its scheduler separate. Use one writer for the
original, its own private single-repo map and provider, and no mirror.

```sh
"$PYTHON" -m notebooklm_mcp.doc_refresh.nightly_readme plan \
  "$COHORT" "$APPROVED_COHORT_SHA256" "$MAP" "$RECEIPTS" \
  "$NOTEBOOK_ID" "$FILE_ID" "$PROVIDER" "$CONDITIONAL_PROOF"
```

Use absolute paths outside repositories for private state. Pin a reviewed
[cohort](cohort.example.json) with one registered root, literal and effective
origin equal, refs/heads/main and the digest of a manifest selecting only the
required root README. This is an operator review requirement. The runner pins
those bytes and checks the resolved set at each commit, not whether every
manifest declaration is mandatory. An optional README that exists can pass;
an absent optional extra path need not appear in the resolved set. A missing
README or a second resolved document stops the run before Google access.
Pin the cohort digest in the job, never derive it at run time. Protect the job,
provider and installed code from unrelated writers.
Both modes fetch Git and check the remote tip again; plan reads configuration
but never opens the Google transport. A locally unchanged plan is not Drive proof.

After explicit recurring approval for all future main README bytes, review,
merge and dry run, use `publish` instead of `plan` with the reviewed conditional
PUT evidence reference. Enforce privacy before merging. Use a pinned runtime,
no prompts, no RunAtLoad or automatic retries, private logs, and local calendar
time. Login is required for a user LaunchAgent; sleep may delay work. Only
changed bytes upload; unchanged runs still check the remote. Changed history
must descend from the last verified publication. The observed tip is a snapshot,
not a lock on GitHub. Subsequent merges wait for the next run.

Check launchd exit, logs, and the individual batch receipt together. Early
preflight failures may have only stderr and no receipt. Missing receipts are
not success. To pause, boot out only this job. Preserve state and logs. For
pending writes use [individual recovery](INDIVIDUAL_SOURCES.md) with the
original inputs; never replay or restore an old map. Investigate origin,
permissions, external edits or history divergence before resuming. Recheck
Notebook separately. Require actual calendar evidence for scheduled operation.
