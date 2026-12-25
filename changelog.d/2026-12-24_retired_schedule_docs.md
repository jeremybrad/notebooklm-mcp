- **fix(operations): retire the old schedule scripts so they cannot touch the publisher job**:
  `make install-schedule` and `make uninstall-schedule` acted on the launchd job that now
  runs the documentation publisher. Installing would have replaced it with the retired
  `notebooklm-sync` writer, and uninstalling would have deleted it. Both now print a notice,
  exit with an error and change nothing. `00_run/README.md` says how to check for and remove
  an old job by hand. Also corrects the README's advice to delete the publisher's settings
  folder, the size of the published cohort, and two statements that live conditional writes
  were untested (WOR-183).
