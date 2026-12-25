# Nightly pair (WOR-183)

Optional replacement for a single README writer, **not** a second writer. No installation, map migration, Drive creation, permission changes, or notebook enrollment. Leave existing services alone until separately approved. Do not run against independent live maps. Git owns both documents; multiple compatible, private notebooks can reference each original. A map notebook ID identifies one primary notebook, not proof of either ingestion or exclusive use.

```sh
"$PYTHON" -m notebooklm_mcp.doc_refresh.nightly_pair plan \
  "$COHORT" "$APPROVED_COHORT_SHA256" "$MAP" "$RECEIPTS" \
  "$NOTEBOOK_ID" "$README_ID" "$PRODUCT_MAP_ID" "$PROVIDER" "$CONDITIONAL_PROOF"
```

Follow [nightly prerequisites](NIGHTLY_README.md) for private paths, operator review, fetch, pins and qualification, except require exactly `README.md` and `docs/product_map.md` in the resolved selection at one main commit. Review the manifest for required entries and no extras. Provide distinct IDs in the order above, one validated original-only map with both verified bindings under the same repository and notebook, and a matching two-destination provider (no setup pin). Verify the actual notebook references, audiences, parent pins, and both remote bases before proposing a cutover. Never concatenate maps or discard a pending intent. Different notebook records require separate reconciliation before deployment.

Plan fetches Git and validates configuration without Google access. Only after approval and quiescing previous writers, replace `plan` with `publish`. Both bindings, histories and destinations are checked before provider access; remote checks and conditional writes are sequential, **not atomic**. Failure stops further items; inspect the batch receipt, map and both originals. A completed first update remains valid. Stop scheduling on failure. Preserve the exact commit, manifest and map; a pending operation blocks another run. Follow [individual recovery](INDIVIDUAL_SOURCES.md); batch reconciliation may refuse an unattempted sibling or even a successfully verified `unchanged` sibling. Unchanged bytes retain their earlier provenance, which may not match the pending commit or manifest. Then [recover the one named original](PARTIAL_RECOVERY.md#recover-one-named-original), never clear intent or blindly replay. Resume only after verification. Before reverting to a prior runner, quiesce the pair and reconcile its latest state; never restore a stale map. Check each notebook separately after an actual change.
