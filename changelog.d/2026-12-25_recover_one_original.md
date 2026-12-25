### Added

- `repo-doc-publish reconcile --individual --only-path REPO_PATH` recovers one named
  original after an interrupted write. Whole-selection reconciliation refuses when
  unchanged siblings keep provenance from an older commit, which is the normal state
  of a nightly set. The command reads one Drive file, never uploads, and leaves the
  other originals alone (WOR-854).
