- **fix(operations): the retired schedule scripts refuse to touch the live publisher job**:
  `make install-schedule` and `make uninstall-schedule` act on the same launchd job that
  now runs the documentation publisher. Installing replaced it with the retired
  `notebooklm-sync` writer; uninstalling deleted it. Both now stop with an error and
  change nothing when the publisher owns the job. The README, CLI, operations and
  `00_run` guides no longer tell readers to run them. Also corrects the README's advice to
  delete the publisher's settings folder, the five-repository cohort, and two statements
  that live conditional writes were untested. The live job is unchanged (WOR-183).
