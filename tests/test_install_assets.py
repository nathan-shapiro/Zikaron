"""The shipped artefacts, checked against the design and against the code they must agree with.

Every test here exists because the artefact it guards is *prose or JSON that nothing else executes*:
a wrong model id, a tool name that does not exist, or a missing prohibition would all install
cleanly, validate cleanly, and only be discovered by a consolidation run behaving oddly.
"""

import json
import re
import shlex
from pathlib import Path
from typing import Final

import pytest
from fastmcp import Client

from tests.design_tables import literal, table_with_columns
from zikaron.core.retrieval.block import PREAMBLE
from zikaron.harness.spec import CLAUDE_CODE, KIRO, HarnessSpec
from zikaron.hook.components import Components
from zikaron.hook.limits import HOOK_TIMEOUT_SECONDS
from zikaron.hook.write_policy import WRITE_POLICY_PROMPT
from zikaron.install import entries
from zikaron.install.assets import (
    CLAUDE_CODE_FILE_READING,
    CONSOLIDATOR_PROMPT,
    KIRO_FILE_READING,
    KIRO_SPAWN_INSTRUCTION,
    SKILL_NAME,
    consolidator_prompt,
    identity_vocabulary,
    skill_markdown,
)
from zikaron.install.entries import (
    CONSOLIDATOR_AGENT_NAME,
    GATE_OPENING,
    MCP_SERVER_NAME,
    TOOL_SELECTOR,
    Commands,
    claude_hooks_value,
    consolidator_agent_config,
    hook_command_string,
    hooks_array,
    mcp_servers_value,
)
from zikaron.mcp.server import build_server
from zikaron.service import paths

_DISTRIBUTION_HEADING = "### The consolidator's model is a shipped config field, not a `meta` key"
_MODEL_TABLE_COLUMNS = ("Setting", "Location", "Type", "v0 default", "Rule")

_COMMANDS = Commands(hook=Path("/venv/bin/zikaron-hook"), mcp=Path("/venv/bin/zikaron-mcp"))

#: Kiro's rendering of the skill: the identity tool vocabulary, so every name is spelled exactly as
#: the shipped prose writes it. Every assertion below that was written against the old module-level
#: constant is an assertion about *this* text, and it must stay byte-identical to what kiro ships —
#: `TestKiroArtefactsAreUnchanged` in `tests/test_install_targets.py` is what holds that.
_KIRO_SKILL = skill_markdown(identity_vocabulary(), KIRO_SPAWN_INSTRUCTION)


def _flat(text: str) -> str:
    """`text` with every run of whitespace collapsed to one space.

    Every prose assertion below goes through this. The shipped texts are hard-wrapped, so a clause
    that spans a line break is invisible to a plain substring test — and rewrapping a paragraph,
    which happens whenever one is edited, would otherwise silently disarm the guard that defends
    it.
    """
    return re.sub(r"\s+", " ", text)


def _design_model_default() -> str:
    table = table_with_columns("architecture.md", _DISTRIBUTION_HEADING, _MODEL_TABLE_COLUMNS)
    rows = [row for row in table if "consolidator model" in row["Setting"]]
    assert len(rows) == 1
    return literal(rows[0]["v0 default"])


class TestTheModelDefaultComesFromTheDesign:
    def test_the_shipped_default_is_the_one_the_design_states(self) -> None:
        """Read out of `architecture.md` at test time rather than compared against a second copy
        typed here, so revising the design's own table is what fails this — not only editing code.
        """
        assert _design_model_default() == KIRO.consolidator_model

    def test_the_written_config_states_the_model_explicitly(self) -> None:
        """The no-silent-inheritance rule: an omitted `model` means the consolidator runs whatever
        the user's own session runs, and the one variable being held fixed stops being ours.
        """
        config = consolidator_agent_config(_COMMANDS, model=KIRO.consolidator_model)
        assert config["model"] == KIRO.consolidator_model


class TestTheConsolidatorConfigMatchesTheToolSurfaceInCode:
    def test_its_one_rule_covers_the_whole_server_so_every_tool_is_pre_approved(self) -> None:
        """A subagent has nobody to answer a permission prompt, so an available-but-not-allowed tool
        is one that fails at the moment it is needed. The rule is the one `kiro-cli agent upgrade`
        derives, under which the consolidator's `next_group` call succeeded headless
        (`research/kiro-v3-probe.md` §2, §17)."""
        config = consolidator_agent_config(_COMMANDS, model=KIRO.consolidator_model)
        assert config["tools"] == [f"@{MCP_SERVER_NAME}", "read"]
        permissions = config["permissions"]
        assert isinstance(permissions, dict)
        assert permissions["rules"][0] == {
            "capability": "mcp",
            "match": [f"{MCP_SERVER_NAME}/*"],
            "effect": "allow",
        }

    def test_it_grants_no_write_or_shell_tool(self) -> None:
        config = consolidator_agent_config(_COMMANDS, model=KIRO.consolidator_model)
        tools = config["tools"]
        permissions = config["permissions"]
        assert isinstance(tools, list)
        assert isinstance(permissions, dict)
        assert set(tools).isdisjoint({"write", "shell", "grep", "glob", "code", "*"})
        assert {rule["capability"] for rule in permissions["rules"]} == {"mcp", "fs_read"}

    def test_its_read_is_allowed_in_the_spill_directory_and_denied_everywhere_else(self) -> None:
        """A subagent's own allow rule confines nothing — the session's broader allow governs — and
        a deny with `exclude` does, for `read_file` and for the search and listing tools
        (`research/kiro-v3-probe.md` §52, §53, §55)."""
        config = consolidator_agent_config(_COMMANDS, model=KIRO.consolidator_model)
        permissions = config["permissions"]
        assert isinstance(permissions, dict)
        spill = "./.zikaron/spill/**"
        assert permissions["rules"][1:] == [
            {"capability": "fs_read", "match": [spill], "effect": "allow"},
            {"capability": "fs_read", "exclude": [spill], "effect": "deny"},
        ]

    def test_it_declares_no_hooks(self) -> None:
        """Its session must not fire the push hook — it has no `search` to spend a result on — and
        must not print the write policy, which is already in its own system prompt."""
        assert "hooks" not in consolidator_agent_config(_COMMANDS, model=KIRO.consolidator_model)

    def test_it_runs_the_mcp_server_in_consolidator_mode(self) -> None:
        config = consolidator_agent_config(_COMMANDS, model=KIRO.consolidator_model)
        servers = config["mcpServers"]
        assert isinstance(servers, dict)
        assert servers[MCP_SERVER_NAME] == {
            "command": str(_COMMANDS.mcp),
            "args": ["--mode", "consolidator"],
        }

    async def test_every_tool_the_prompt_instructs_is_one_the_server_registers(
        self, tmp_path: Path
    ) -> None:
        """The prompt names its tools in prose, and prose cannot be type-checked. Asserted against
        the tools a real consolidator server actually registers — not against a list typed here —
        so a rename in code fails this instead of surfacing as a tool call with no handler, mid-run,
        with a lease held.

        Set equality in both directions on purpose: a tool named in the prompt that does not exist
        is a broken instruction, and a tool that exists but is never mentioned is a capability the
        model has no reason to know it has.
        """
        mcp = build_server("consolidator", scope_dir=tmp_path)
        async with Client(mcp) as client:
            registered = {tool.name for tool in await client.list_tools()}
        assert set(re.findall(r"zikaron_[a-z_]+", CONSOLIDATOR_PROMPT)) == registered

    def test_the_prompt_never_names_a_tool_the_consolidator_cannot_reach(self) -> None:
        """`search` and `fetch` are not registered on a consolidator process at all, so naming
        either would instruct a call whose absence is structural."""
        assert "zikaron_memory_search" not in _flat(CONSOLIDATOR_PROMPT)
        assert "zikaron_memory_fetch" not in _flat(CONSOLIDATOR_PROMPT)


async def _authoring_surfaces(tmp_path: Path) -> list[str]:
    """Every text that governs the prose of a record being written.

    The consolidator's prompt, because it rewrites gists during a merge and never sees the injected
    write policy; and `zikaron_memory_remember`'s description, which is where these rules live for
    the primary agent. They sit in the tool rather than in the spawn text because each one governs
    an argument the model is filling at the moment the description is in front of it, and because a
    description costs no injection budget.
    """
    mcp = build_server("primary", scope_dir=tmp_path)
    async with Client(mcp) as client:
        tools = await client.list_tools()
    remember = next(t for t in tools if t.name == "zikaron_memory_remember")
    return [remember.description or "", CONSOLIDATOR_PROMPT]


class TestTheSharedRulesAreOnEveryAuthoringSurface:
    """Both texts must carry them, because the consolidator never sees the primary's tools.

    **Each rule is pinned by its operative clause, plus whatever makes that clause checkable** —
    the reason it exists, a second bound, or the worked example, depending on the rule. What none
    of them is pinned by alone is an example's token: `PGHOST` and `--force` both survive the
    deletion or inversion of the very instruction they illustrate, so a test spending its only
    assertion on one stays green while the rule goes away.

    **The pins are literals both texts must contain, which is a bounded compromise and not the
    intent.** The audiences differ, so the two should be free to word a rule differently, and a
    shared literal pulls them together. What keeps the pull small is that almost every one is a
    short clause any correct rendering already contains — `plaintext on disk`, `64 tokens`,
    `permanent rule`. `--force` is the exception and the honest cost of this scheme: it fixes the
    *example* both texts illustrate the rule with, which a correct rendering need not have chosen.
    **A pin that needs a whole sentence copied is the signal it has gone too far**: split that row
    per surface rather than rewording one text to satisfy the other.
    """

    async def test_it_prohibits_recording_secrets(self, tmp_path: Path) -> None:
        for text in await _authoring_surfaces(tmp_path):
            assert "Never record a secret" in _flat(text)
            assert "plaintext on disk" in _flat(text), "the reason travels with the rule"

    async def test_it_asks_for_observations_rather_than_orders(self, tmp_path: Path) -> None:
        for text in await _authoring_surfaces(tmp_path):
            assert "less context than" in _flat(text), "the rule's reason must travel with it"
            assert "--force" in _flat(text), "and the worked example that makes it concrete"

    async def test_it_states_what_a_headline_is_for(self, tmp_path: Path) -> None:
        for text in await _authoring_surfaces(tmp_path):
            assert "whether to read further" in _flat(text)
            assert "Lead with the observable symptom" in _flat(text)

    async def test_it_bounds_a_headline_with_a_number_an_agent_can_act_on(
        self, tmp_path: Path
    ) -> None:
        """ "Keep it short" left an agent to discover the bound by losing a call, and one did."""
        for text in await _authoring_surfaces(tmp_path):
            assert "20 to 25 words" in _flat(text)
            assert "64 tokens" in _flat(text)

    async def test_it_requires_an_expiring_claim_to_carry_its_condition(
        self, tmp_path: Path
    ) -> None:
        """The fourth shared rule, and the one the consolidator was missing: it rewrites gists
        during a merge, so it can strip a condition the write policy required — recreating the
        measured failure where an expired prohibition was recalled as a permanent one.
        """
        for text in await _authoring_surfaces(tmp_path):
            flat = _flat(text)
            assert "permanent rule" in flat
            assert "until a fix lands" in flat, "both illustrate the condition concretely"

    async def test_it_keeps_the_verdict_out_of_the_headline(self, tmp_path: Path) -> None:
        """The operative clause is worded per audience, so it is pinned per surface; the boundary
        is shared, because without it the rule licenses deleting the condition the rule above
        requires."""
        remember, consolidator = (_flat(text) for text in await _authoring_surfaces(tmp_path))
        assert "stop before the conclusion" in remember
        assert "A gist carries no verdict" in consolidator
        for flat in (remember, consolidator):
            assert "condition is not a verdict" in flat


class TestTheRulesEachTextCarriesAlone:
    def test_the_consolidator_keeps_severity_when_it_moves_a_verdict(self) -> None:
        """It rewrites records other agents wrote, so the verdict rule alone would let it soften
        the finding it moves into the content — the failure that makes a rewrite worse than none."""
        flat = _flat(CONSOLIDATOR_PROMPT)
        assert "softens nothing" in flat
        assert "does not become" in flat, "and the pair that makes it checkable"

    def test_the_consolidator_is_told_a_kept_half_is_its_own_to_check(self) -> None:
        """The verb paragraph is where the halves are chosen, so the fact and the check live there;
        the authoring section names the gist the consolidator keeps and puts its rule on it."""
        flat = _flat(CONSOLIDATOR_PROMPT)
        assert "no prose is written" in flat
        assert "omitting it is your statement that it passes" in flat
        assert "The one gist you do not write" in flat
        assert "The rule covers that gist all the same" in flat

    def test_only_the_policy_tells_the_primary_agent_when_to_search(self) -> None:
        """The consolidator has no search tool, so a recall rule there would name a capability it
        does not have."""
        assert "Look things up before you spend time" in _flat(WRITE_POLICY_PROMPT)
        assert "Look things up" not in _flat(CONSOLIDATOR_PROMPT)

    @pytest.mark.parametrize(
        "occasion",
        [
            "Something surprised you",
            "You are about to propose",
            "You are about to say an approach will not work",
            "You are about to rename, move or delete",
        ],
    )
    def test_the_policy_names_recall_occasions_the_agent_can_detect(self, occasion: str) -> None:
        """Each trigger has to be an event, not a self-assessment.

        The rule this replaced said to search "whenever you are about to spend real effort", which
        requires noticing that effort is coming — a judgement the agent using this store reported
        making badly mid-task, because effort feels like progress. These four are things it can
        observe itself doing.
        """
        assert occasion in _flat(WRITE_POLICY_PROMPT)

    def test_the_policy_disarms_the_effort_judgement_rather_than_only_replacing_it(self) -> None:
        """Naming events is not enough alone: the old category reads as permission to defer until
        the effort feels big, so the contrast is stated beside the events."""
        assert "not when the effort ahead feels big enough" in _flat(WRITE_POLICY_PROMPT)

    def test_the_policy_requires_a_proposal_to_state_what_recall_returned(self) -> None:
        """A claim that has to carry its own search cannot be satisfied by not searching, and
        "found nothing relevant" is spelled out so silence is not a way to comply."""
        flat = _flat(WRITE_POLICY_PROMPT)
        assert "say what you searched for and what came back" in flat
        assert "found nothing relevant" in flat

    def test_the_policy_says_the_selection_stops_covering_the_task(self) -> None:
        """The sufficiency illusion needs answering somewhere, and the block is not where it pays.

        The moment it has to be read is mid-task, once the framing has moved — which the block,
        printed at the top of a message, has already passed. Saying it there costs uncached
        characters on every message to reach a reader who is no longer looking, so the policy and
        `zikaron_memory_search`'s description carry it and the block spends its room on the fetch.
        """
        assert "not for the problem as you understand" in _flat(WRITE_POLICY_PROMPT)

    def test_only_a_record_whose_claim_is_untrue_is_ever_called_stale(self) -> None:
        """Two different unreliabilities, and one word was doing both jobs.

        The policy's repair rule uses "stale" for a memory whose claim is no longer true, which the
        agent is asked to amend. The first draft of the recall rule then called the *injected gists*
        stale once the problem was reframed — but reframing does not make a record untrue, it makes
        the selection incomplete, and telling an agent otherwise invites an amend on prose that was
        correct. The word is reserved for the repair sense, and the recall text puts the
        unreliability on the choice of which records were shown.
        """
        assert "stale" not in PREAMBLE
        assert WRITE_POLICY_PROMPT.count("stale") == 1, "only the repair rule may use the word"

    def test_the_policy_says_a_memory_is_evidence_rather_than_a_ruling(self) -> None:
        """Without this, telling an agent to consult memory while planning makes a stale claim more
        consequential rather than less."""
        flat = _flat(WRITE_POLICY_PROMPT)
        assert "not a ruling about what must happen now" in flat
        assert "what to re-check, not which option to drop" in flat

    def test_only_the_consolidator_is_told_to_write_one_verb_at_a_time(self) -> None:
        flat = _flat(CONSOLIDATOR_PROMPT)
        assert "one at a time" in flat
        assert "not guaranteed to run in the order" in flat
        assert "one at a time" not in _flat(WRITE_POLICY_PROMPT)

    def test_the_consolidator_prefers_splitting_over_a_table_of_contents(self) -> None:
        flat = _flat(CONSOLIDATOR_PROMPT)
        assert "probably not one finding" in flat
        assert "table of contents" in flat

    def test_the_split_rule_accepts_a_situation_and_not_only_a_symptom(self) -> None:
        """A build procedure or a settled convention has a sharp situation and no symptom; the
        narrower wording would have biased the store toward failure records only."""
        assert "one observable symptom or situation" in _flat(CONSOLIDATOR_PROMPT)


class TestTheSkillFile:
    def test_the_frontmatter_name_matches_the_directory_it_installs_into(self) -> None:
        """kiro derives one from the other, so a mismatch is a skill that never loads."""
        assert f"\nname: {SKILL_NAME}\n" in _KIRO_SKILL

    def test_the_description_is_one_physical_line(self) -> None:
        """A single-line plain scalar needs no assumption about which YAML features the harness's
        frontmatter parser supports — the reason it is assembled from fragments in code.
        """
        lines = _KIRO_SKILL.split("\n")
        described = [line for line in lines if line.startswith("description:")]
        assert len(described) == 1
        assert lines[lines.index(described[0]) + 1] == "---"

    def test_the_frontmatter_is_closed_before_the_body(self) -> None:
        assert _KIRO_SKILL.startswith("---\n")
        assert _KIRO_SKILL.split("---\n")[2].lstrip().startswith("#")

    def test_it_names_the_agent_the_skill_spawns(self) -> None:
        assert CONSOLIDATOR_AGENT_NAME in _KIRO_SKILL

    def test_it_tells_the_reader_that_reinvoking_recovers_a_stuck_run(self) -> None:
        """The takeover is the one user-facing recovery path in the whole system, and this file is
        the only place a user encounters it."""
        assert "takes the run over" in _KIRO_SKILL

    def test_its_spawn_names_the_consolidator_and_the_prompt_and_passes_no_role(self) -> None:
        """V3 offers each subagent as a spawn tool of its own, whose parameters are the prompt and
        an explanation, and the model spawning the consolidator reported that the skill's `role:`
        line had no matching parameter (`research/kiro-v3-probe.md` §11)."""
        assert f"**{CONSOLIDATOR_AGENT_NAME}** subagent" in KIRO_SPAWN_INSTRUCTION
        assert "giving it this prompt" in KIRO_SPAWN_INSTRUCTION
        assert "role:" not in _KIRO_SKILL


def _action_command(entry: dict[str, object]) -> str:
    """The shell command an array-form kiro hook entry runs."""
    action = entry["action"]
    assert isinstance(action, dict)
    command = action["command"]
    assert isinstance(command, str)
    return command


class TestTheShippedHookEntries:
    def test_each_entry_states_its_timeout_in_seconds_and_no_size_field(self) -> None:
        """V3's array entry takes `timeout` in seconds, and neither spelling of a size field moved
        kiro's 3,000-character cut (`research/kiro-v3-probe.md` §19, §21), so an entry carries
        none. Compared as the whole key set, so a `timeout_ms` or a `maxOutputSize` written beside
        it fails here."""
        for entry in hooks_array(_COMMANDS):
            assert set(entry) == {"name", "trigger", "action", "timeout"}
            assert entry["timeout"] == HOOK_TIMEOUT_SECONDS

    def test_they_register_exactly_the_two_v3_triggers_under_reserved_names(self) -> None:
        assert [(entry["name"], entry["trigger"]) for entry in hooks_array(_COMMANDS)] == [
            ("zikaron-SessionStart", "SessionStart"),
            ("zikaron-UserPromptSubmit", "UserPromptSubmit"),
        ]

    def test_the_command_is_shell_quoted_because_the_harness_runs_it_through_a_shell(self) -> None:
        """Measured: an unquoted path with a space produced `/bin/bash: line 1: ... No such file or
        directory` and exit 127 from the real harness, with the hook contributing nothing while the
        install had exited 0. A spaced path is an ordinary project, not an exotic one.
        """
        spaced = Commands(
            hook=Path("/home/me/My Projects/.venv/bin/zikaron-hook"),
            mcp=Path("/home/me/My Projects/.venv/bin/zikaron-mcp"),
        )
        command = _action_command(hooks_array(spaced)[0])
        assert command == "exec '/home/me/My Projects/.venv/bin/zikaron-hook'"
        assert shlex.split(command) == ["exec", str(spaced.hook)]

    def test_a_kiro_hook_command_opens_with_exec_and_a_claude_code_one_does_not(self) -> None:
        """Under kiro `exec` makes the agent server the hook's parent rather than `sh`, which is
        the process the session relay is keyed by (`research/kiro-v3-probe.md` §13). Claude Code's
        command has no such use for it; the instruction gate's `exec` ends the gate's own shell
        line, and the path after it carries no prefix either."""
        for entry in hooks_array(_COMMANDS):
            assert shlex.split(_action_command(entry)) == ["exec", str(_COMMANDS.hook)]
        claude_commands: list[object] = []
        for groups in claude_hooks_value(_COMMANDS, Components.MEMORY).values():
            for group in groups:
                handlers = group["hooks"]
                assert isinstance(handlers, list)
                claude_commands.extend(handler["command"] for handler in handlers)
        assert claude_commands
        for command in claude_commands:
            assert isinstance(command, str)
            words = shlex.split(command)
            program = words[words.index("exec") + 1] if words[0] == GATE_OPENING else words[0]
            assert program == str(_COMMANDS.hook)

    def test_the_hook_command_prefix_is_read_from_the_spec(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A prefix spelled in the installer instead would leave the spec's field reaching nothing,
        and `design/harness.md`'s "Hook `command`" row disagreeing with what is written."""
        quoted = shlex.quote(str(_COMMANDS.hook))
        changed = KIRO._replace(hook_command_prefix="nohup ")
        assert hook_command_string(_COMMANDS.hook, changed) == f"nohup {quoted}"
        assert hook_command_string(_COMMANDS.hook, CLAUDE_CODE) == quoted
        monkeypatch.setattr(entries, "KIRO", changed)
        assert {_action_command(entry) for entry in hooks_array(_COMMANDS)} == {f"nohup {quoted}"}

    def test_the_mcp_command_is_not_quoted_because_that_field_is_not_shell_source(self) -> None:
        """`mcpServers` takes a program plus a separate `args` array — exec-style. Quoting it would
        make the harness look for a file whose name contains the quotes."""
        spaced = Commands(
            hook=Path("/home/me/My Projects/.venv/bin/zikaron-hook"),
            mcp=Path("/home/me/My Projects/.venv/bin/zikaron-mcp"),
        )
        entry = mcp_servers_value(spaced, mode="primary")[MCP_SERVER_NAME]
        assert isinstance(entry, dict)
        assert entry["command"] == "/home/me/My Projects/.venv/bin/zikaron-mcp"

    def test_both_triggers_run_the_same_absolute_command(self) -> None:
        """One executable for both, which dispatches on its payload's `hook_event_name`."""
        assert {_action_command(entry) for entry in hooks_array(_COMMANDS)} == {
            f"exec {shlex.quote(str(_COMMANDS.hook))}"
        }

    def test_the_primary_mcp_entry_names_primary_mode(self) -> None:
        entry = mcp_servers_value(_COMMANDS, mode="primary")[MCP_SERVER_NAME]
        assert entry == {"command": str(_COMMANDS.mcp), "args": ["--mode", "primary"]}


class TestTheTrackedDogfoodConfig:
    """This repository tracks one real installed kiro config, the fallback if the migration goes
    badly. What an install ships is snapshotted under `tests/fixtures/installed/` instead
    (`tests/install_snapshots.py`)."""

    def test_the_tracked_dogfood_config_selects_the_memory_tools(self) -> None:
        """The measured failure this repository would hit first: an agent whose `tools` omits the
        server reports no Zikaron tools at all. V3 loads the profile only with a `permissions`
        block (`research/kiro-v3-probe.md` §1), and runs `zikaron-hook` once on each of its two
        triggers, whether an entry spells its trigger as this installer does or as
        `kiro-cli agent upgrade` kept it (§2)."""
        tracked = (
            Path(__file__).resolve().parent.parent / ".kiro" / "agents" / "zikaron-dogfood.json"
        )
        if not tracked.is_file():
            pytest.skip("this checkout has no dogfood config")
        document = json.loads(tracked.read_text())
        assert TOOL_SELECTOR in document["tools"]
        assert "subagent" in document["tools"]
        assert MCP_SERVER_NAME in document["mcpServers"]
        assert isinstance(document["permissions"], dict)
        meaning = {"agentSpawn": "SessionStart", "userPromptSubmit": "UserPromptSubmit"}
        triggers = [
            meaning.get(entry["trigger"], entry["trigger"])
            for entry in document["hooks"]
            if Path(shlex.split(entry["action"]["command"])[-1]).name == "zikaron-hook"
        ]
        assert sorted(triggers) == ["SessionStart", "UserPromptSubmit"]


class TestTheWholeConfigIsSerializable:
    def test_the_consolidator_config_round_trips_through_json(self) -> None:
        """It is written with `json.dumps`, so a value that cannot serialize would fail at install
        time — which is where this catches it instead."""
        config = consolidator_agent_config(_COMMANDS, model=KIRO.consolidator_model)
        assert json.loads(json.dumps(config)) == config


class TestTheConsolidatorPromptsSpillGuidance:
    """The file-reading texts are supplied together or not at all, and only where the harness can
    read a file. A prompt naming a tool the agent lacks sends it looking for something that is not
    there; a granted tool the prose never mentions is one the agent will not use. Each harness's
    texts are its own, memory-reviewer's wording, and name the read tool from the spec."""

    _CLAUDE_CODE: Final = consolidator_prompt(
        identity_vocabulary(),
        file_reading=CLAUDE_CODE_FILE_READING.naming(CLAUDE_CODE.tool_ids.read),
    )
    _KIRO: Final = consolidator_prompt(
        identity_vocabulary(), file_reading=KIRO_FILE_READING.naming(KIRO.tool_ids.read)
    )

    def test_a_harness_that_cannot_read_files_gets_no_mention_of_reading_them(self) -> None:
        prompt = consolidator_prompt(identity_vocabulary())

        # The backticked form, not the bare word: "Read the records in `current`" is ordinary
        # prose elsewhere in this prompt, and asserting on that would fail for the wrong reason.
        assert "`Read`" not in prompt
        assert "spilled" not in prompt
        assert "four tools and no" in _flat(prompt), "the four-tool claim must stay true there"

    @pytest.mark.parametrize(("spec", "harness"), [(CLAUDE_CODE, "claude-code"), (KIRO, "kiro")])
    def test_a_harness_that_can_read_files_gets_both_halves(
        self, spec: HarnessSpec, harness: str
    ) -> None:
        prompt = self._CLAUDE_CODE if harness == "claude-code" else self._KIRO
        assert f"You also have `{spec.tool_ids.read}`" in prompt, "the clause admitting it"
        assert "## When a group is too large to deliver" in prompt, "the section it points at"

    @pytest.mark.parametrize("harness", ["claude-code", "kiro"])
    def test_the_guidance_names_the_pointer_as_this_systems_own(self, harness: str) -> None:
        """Measured, not decorative: shown an over-large result, models correctly treat tool
        output telling them to act as untrusted and decline. That reflex is right and this pointer
        is the same shape, so a consolidator behaving correctly would refuse it unless the prompt
        says whose it is."""
        prompt = self._CLAUDE_CODE if harness == "claude-code" else self._KIRO
        assert "This pointer is Zikaron's own, and acting on it is correct." in prompt

    def test_claude_codes_guidance_keeps_read_scoped_to_the_spilled_file(self) -> None:
        """The widening of D32 is bounded by prose alone under Claude Code, because it has no
        per-subagent path rule — so the prose has to actually be there, **and has to say that it is
        prose**.

        *This asserted the phrase "reaches that file and nothing else", which claims a mechanical
        scope the harness cannot provide — the exact thing the docstring above already knew. A test
        pinning the reassuring phrasing over the true one is how a false absolute survives in
        shipped text: the guard was holding it in place.*
        """
        prompt = self._CLAUDE_CODE
        assert "the only thing `Read` is for here" in prompt
        assert "It is not scoped to it" in prompt, (
            "the prompt must say the bound is a convention, not a mechanism"
        )
        assert "not a legal target" in prompt

    def test_kiros_guidance_says_its_rules_hold_it_to_the_spill_directory(self) -> None:
        """Under kiro the consolidator's own deny rule confines its reads and searches
        (`research/kiro-v3-probe.md` §53, §55), and the prompt still asks it to read nothing else,
        since `read` also grants tools that rule was not measured against."""
        flat = _flat(self._KIRO)
        assert "the only thing `read_file` is for here" in flat
        assert "**Your rules hold you to its directory**" in flat
        assert "you are asked not to read anything else" in flat
        assert "It is not scoped to it" not in flat
        assert "four verbs and no search" in flat
        assert "naming the offset to continue from" in flat
        assert f"`{paths.spill_dir(paths.store_dir(Path())).as_posix()}/`" in flat

    @pytest.mark.parametrize("harness", ["claude-code", "kiro"])
    def test_the_texts_match_what_the_reviewer_wrote(self, harness: str) -> None:
        """Claude Code's are the texts shipped before kiro read files; kiro's are
        `reviews/m41-2-review.md` §"Prompt texts — kiro" 5 to 7, the note's leading newline and the
        guidance's trailing blank line being the constants' own."""
        if harness == "claude-code":
            texts = CLAUDE_CODE_FILE_READING.naming(CLAUDE_CODE.tool_ids.read)
            assert texts.read_note.startswith("\nYou also have `Read`. It is not a fifth way")
            return
        review = (Path(__file__).resolve().parent.parent / "reviews" / "m41-2-review.md").read_text(
            encoding="utf-8"
        )

        def first_block(number: int) -> str:
            subsection = review.split(f"\n### {number}. ", 1)[1].split("\n### ", 1)[0]
            return str(re.findall(r"\n```\n(.*?)\n```", subsection, re.DOTALL)[0])

        texts = KIRO_FILE_READING.naming(KIRO.tool_ids.read)
        assert (texts.opening, texts.read_note, texts.spill_guidance) == (
            first_block(5),
            f"\n{first_block(6)}",
            f"{first_block(7)}\n\n",
        )

    def test_no_kiro_or_claude_code_tool_name_is_written_into_the_texts(self) -> None:
        """Named under a tool no harness has, neither harness's read tool may appear."""
        for texts in (CLAUDE_CODE_FILE_READING, KIRO_FILE_READING):
            rendered = "".join(texts.naming("open_it"))
            assert "`Read`" not in rendered
            assert "read_file" not in rendered

    def test_no_placeholder_survives_either_way(self) -> None:
        """A surviving `@@...@@` would ship as literal prose to the model."""
        for prompt in (consolidator_prompt(identity_vocabulary()), self._CLAUDE_CODE, self._KIRO):
            assert "@@" not in prompt

    def test_an_unnamed_read_tool_is_refused(self) -> None:
        with pytest.raises(ValueError, match="@@READ_TOOL@@ survived substitution"):
            consolidator_prompt(identity_vocabulary(), file_reading=KIRO_FILE_READING)
