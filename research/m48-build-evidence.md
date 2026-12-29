# M48 build evidence — mutations

Each mutation below was applied to the worktree by hand, its tests run, and the edit reverted; the
tests pass again after each revert. `design/build-plan.md` §M48 names the mutations.

| Mutation | Red |
|---|---|
| The kept gist taken from the passed content's field instead of the entry's (`verbs.compose`) | `test_one_half_makes_a_record_of_it_and_the_entrys_other_half[content alone]`, `test_one_half_through_the_service_composes_from_the_stored_entry` |
| The read-version gate removed — a read of another version prepares from it (`verbs.compose`) | `test_a_read_that_does_not_match_prepares_nothing[another version]` |
| The kept gist's bound refusal raised at once instead of held for rung 6½ (`verbs.compose`) | `test_a_kept_gist_over_a_lowered_bound_is_refused_at_rung_six_and_a_half` |
| The tool given `gist` and `content` parameters that it drops (`zikaron_memory_promote`) | `test_promote_refuses_the_old_parameter_names_and_sends_nothing`, all three cases |
| The read's failure map leaving contention unnamed (`verbs.compose`) | `test_a_refused_read_is_store_busy_and_any_other_failure_is_the_drivers[True]` |
