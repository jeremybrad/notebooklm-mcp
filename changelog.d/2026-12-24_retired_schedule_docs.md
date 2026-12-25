- **fix(operations): the retired schedule scripts leave the live publisher job alone**:
  `make install-schedule` and `make uninstall-schedule` act on the same launchd job that
  now runs the documentation publisher. Installing would replace it with the retired
  `notebooklm-sync` writer, and uninstalling would delete it. Installing now refuses if
  any job with that name exists or its state cannot be checked. Uninstalling removes only
  a job that exactly matches what the installer writes, and keeps its file if launchd does
  not confirm that the job is gone. Reinstalling the retired schedule
  therefore needs an uninstall first. The guides no longer tell readers to run either
  target. Also corrects the README's advice to delete the publisher's settings folder, the
  size of the published cohort, and two statements that live conditional writes were
  untested (WOR-183).
