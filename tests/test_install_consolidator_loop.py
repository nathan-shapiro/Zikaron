"""The next consolidator of a session continues what the last one left, through the real clients.

Integration tier, beside `test_install_takeover.py`, whose helpers it reuses. Under kiro each
consolidator is a subagent with an MCP server process of its own, so the consolidate skill's loop
— a fresh consolidator spawned on the last one's report — is two consolidator-mode clients of one
session in sequence, with different pids: the second one's bridge plans, takes the first one's run
over and replans only what the first left undispositioned. Under Claude Code a session's
consolidators share one process and are served the same run, which `test_consolidation_serving.py`
and `test_consolidation_snapshot_planning.py`'s
`test_next_group_finding_its_own_run_at_the_write_discards_its_plan_and_serves_it` cover; this file
is the kiro shape, which no live run reaches.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastmcp import Client

from tests.test_install_e2e import (
    _await_service,
    _call,
    _hook_command,
    _install,
    _mcp_command,
    _run_hook,
    _stdio,
    _stop_service,
)
from tests.test_install_takeover import _runs, _seed_journal

pytestmark = [
    pytest.mark.integration,
    pytest.mark.usefixtures("stub_harness_binaries"),
]

#: Far from `_seed_journal`'s two entries about one parser, so the plan puts it in a group of its
#: own and the first consolidator can complete a group with another still open.
_UNRELATED = {
    "gist": "the nightly backup job writes to /srv/backup and needs the NFS mount up first",
    "content": "Without the mount the job writes to the local disk and fills it by morning.",
}


@pytest.fixture
def project(tmp_path: Path) -> Iterator[Path]:
    directory = tmp_path / "a-project-whose-consolidator-stopped"
    directory.mkdir()
    try:
        yield directory
    finally:
        _stop_service(directory)


async def test_the_next_consolidator_takes_the_run_over_and_serves_only_what_was_left(
    project: Path,
) -> None:
    agent_config = _install(project)
    _run_hook(
        _hook_command(agent_config),
        project,
        {"hook_event_name": "SessionStart", "cwd": str(project), "session_id": "loop-session"},
    )
    _await_service(project)
    mcp_command = _mcp_command(agent_config)
    written = await _seed_journal(project, mcp_command)
    async with Client(_stdio(mcp_command, "primary", project)) as client:
        unrelated = await _call(client, "zikaron_memory_remember", _UNRELATED)
    written.append(unrelated["uuid"])

    # The first consolidator completes the group it is served — each entry by reference, the form
    # this milestone adds — and stops between groups with another still open, as one that judged
    # its context full does.
    async with Client(_stdio(mcp_command, "consolidator", project)) as first:
        group = await _call(first, "zikaron_memory_next_group")
        assert group["remaining_groups"] >= 1, f"one group held the whole journal: {group}"
        completed = [entry["uuid"] for entry in group["journal_entries"]]
        for entry in group["journal_entries"]:
            promoted = await _call(
                first,
                "zikaron_memory_promote",
                {
                    "group_id": group["group_id"],
                    "absorb": [
                        {"uuid": entry["uuid"], "expected_version": entry["expected_version"]}
                    ],
                },
            )
            assert promoted["uuid"] == entry["uuid"]
        assert promoted["group_complete"] is True
    before = _runs(project)
    assert [run["status"] for run in before] == ["active"]

    # The next consolidator of the same session: a new process, so a new pid and a fresh bridge.
    async with Client(_stdio(mcp_command, "consolidator", project)) as second:
        served = await _call(second, "zikaron_memory_next_group")
        assert not served.get("busy"), f"the next consolidator was refused: {served}"
        assert not served.get("done"), "the replanned run served nothing, so the journal was lost"
        assert {one["uuid"] for one in served["journal_entries"]} == set(written) - set(completed)

    after = _runs(project)
    assert [run["status"] for run in after] == ["taken_over", "active"], after
    assert after[0]["run_id"] == before[0]["run_id"]
    assert after[0]["session_id"] == after[1]["session_id"]
    assert after[0]["pid"] != after[1]["pid"]
