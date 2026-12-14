# Explicit nightly Markdown originals

Use the existing individual publisher for a reviewed list of already bound originals
in one repository. The original README and pair commands retain their fixed scopes.
This entry point requires one or more explicit path and Drive ID pairs. No enrollment,
installation, sync, scheduler changes or credentials are included.

Follow [the prerequisites](NIGHTLY_README.md) and [multi-file recovery rules](NIGHTLY_PAIR.md).
Use a private, reviewed main cohort and provider with no setup pin. Require each intended
path in the manifest and check for optional extras. The runner checks the resolved set,
not the presence of unused optional declarations. Use a literal approved cohort digest.

```sh
"$PYTHON" -m notebooklm_mcp.doc_refresh.nightly_documents plan \
  "$COHORT" "$APPROVED_COHORT_SHA256" "$MAP" "$RECEIPTS" \
  "$NOTEBOOK_ID" "$PROVIDER" "$CONDITIONAL_PROOF" \
  --original README.md "$README_ID" \
  --original docs/product_map.md "$PRODUCT_MAP_ID" \
  --original docs/profiles_and_primers.md "$PROFILES_ID" \
  --original docs/quickstart.md "$QUICKSTART_ID" \
  --original docs/cli-guide.md "$CLI_GUIDE_ID"
```

Plan fetches Git and writes a local receipt without contacting Drive. Only a separately
approved cutover may replace plan with publish. Quiesce the previous writer and
recheck identities, audiences, remote bases and all pending operations first. The
runner checks all bindings before provider access but writes sequentially. On failure
stop scheduling, retain the map, receipt, manifest and commit, inspect every original
and reconcile any pending write before resuming. Never replay a partial batch blindly.

## Compare a captured NotebookLM source

Append this option to [individual status](INDIVIDUAL_STATUS.md) once per captured source.

```sh
--compare-body "$REPO_NAME" "$RELATIVE_PATH" "$NOTEBOOK_ID" "$FILE_ID" \
  "$SOURCE_ID" "$OBSERVED_AT" "$ABSOLUTE_UTF8_BODY_FILE"
```

Use a trusted, complete source export, an aware capture timestamp and independently
checked identifiers. No browser, network, map update or evidence storage is involved.
This check cannot authenticate a supplied file, date or identity. It reports a local
comparison separately from historical evidence. A missing map source ID yields
`source_unbound`. A different bound ID or future timestamp invalidates the input.
`exact_match` means the supplied bytes match the target and recorded publication with
no pending intent. It does not prove current ingestion, background sync or artifact
freshness. Formatting changes, including newline conversion, can cause `body_differs`.
Inspect before acting. A Git match without confirmed publication yields
`publication_unconfirmed`. No comparison clears existing problems. Inspect the JSON
aggregate and per-item problems even when the command exits successfully.
