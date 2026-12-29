# Is `~/Memory`'s plan-before-code checkpoint a ritual? (2026-12-28)

**Question.** `~/Memory`'s lead often opens a builder (`sde-<n>` teammate) with "work it out with
code knowledge, check it against the files, report your plan, and wait for my go". The operator
suspected the checkpoint had become a ritual, a go-ahead nobody acts on. If it had, the lead's
reply to the plan would be a bare "go".

**Method.** A script read the 40 main-session transcripts under
`~/.claude/projects/-home-nathan-Memory/` (2026-08-17 to 2026-12-27), deduplicated across forked
transcripts by tool-use id, and rebuilt each builder's thread: its `Agent` spawn prompt, the lead's
`SendMessage`s to it, and its `<teammate-message>` replies. A spawn is *gated* when its prompt says
to wait for the lead's go, or to edit nothing before it. For each gated spawn, the lead's first
message after the builder's first report was read and classified by hand (by memory-researcher, not
blind, from each reply's first 300 characters, so a change late in a long reply is missed and
*changed* is a floor). The script was `sde_threads.py` in a session scratchpad, not kept.

**Result.** 135 builders, 133 of them spawned in December; 60 gated. Of the 60 first replies,
13 answered a report of a step already built (a mid-build check-in), and 47 answered a plan before
any code:

| Lead's reply to the plan | Count |
|---|---|
| a bare go, nothing added | 4 |
| go, with answers to the questions the plan raised | 30 |
| go, with a change the builder had not proposed — a constraint, a veto, a different setup | 9 |
| hold: the plan goes to a reviewer before any code | 4 |

The mid-build check-ins are the ritual-like ones: 10 of 13 were a bare go, usually beside "step
(i) is with reviewer-NN now". The lead's reply followed the report after 0.3 min at the median,
2 min at most, and ran 644 characters at the median.

**What it decides.** The plan checkpoint is not a ritual: in 43 of 47 it carried answers, a change
or a review. It is also cheap: about twenty seconds of the lead's turn. What could be cut is the
mid-build check-in, where the lead mostly says go while a reviewer reads the step; letting a
builder go on unless the reviewer's round finds something would remove a round trip per step,
which at these latencies saves little. A second hypothesis — that the push on a terse follow-up
like "proceed" picks noise — has no ground here, since the follow-ups are not terse; it was not
measured.
