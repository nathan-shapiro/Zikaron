---
name: zikaron-consolidate
description: Consolidate this project's Zikaron memory journal into long-term records by spawning the zikaron-consolidator subagent. Use when journal entries have accumulated — after a stretch of real work, at the end of a task, or when asked to consolidate, tidy or clean up project memory. Also the recovery path when a previous consolidation run was interrupted.
---

# Consolidate project memory

Zikaron writes new memories into a **journal**. Consolidation turns that journal into **long-term
records**: entries about the same thing are merged into one durable record, entries with no home
become new records, and worthless ones are retired. It is deliberately manual — nothing runs it on a
schedule.

## You do not do this yourself

You have Zikaron's memory and knowledge tools.
All four consolidation verbs are not yours — mcp__zikaron-consolidator__zikaron_memory_next_group,
mcp__zikaron-consolidator__zikaron_memory_merge, mcp__zikaron-consolidator__zikaron_memory_promote and mcp__zikaron-consolidator__zikaron_memory_discard, **including the one that
merely asks for a group**: asking claims the run, and a second claim takes an existing one over.
Consolidation runs as a separate agent with its own tool surface, on a fresh context, so that
nothing from this session's reasoning leaks into judgments that will outlive it.

## How to run it

Spawn the **zikaron-consolidator** subagent — whichever
tool this harness gives you for delegating to a subagent, with `subagent_type: zikaron-consolidator`
and no `name`, since a named spawn becomes a teammate when agent teams are on, and a teammate idles
when its work is done instead of ending — and give it this prompt:

```
Consolidate this project's memory journal. Work through every group until
mcp__zikaron-consolidator__zikaron_memory_next_group answers {"done": true}, then report what you did.
```

That is all one spawn takes. The consolidator's own tooling claims the store's consolidation lock
when it asks for its first group, works through the groups code has planned for it, and exits. You do
not need to tell it how to decide anything; its own instructions cover that.

**One consolidator may not finish the journal, and the next one is yours to spawn.** A
consolidator may stop between groups, on its own judgment, with groups still open. Nothing is
lost when it does: every entry it did not reach is still in the journal, and the next
consolidator picks up what is left. So running this skill is a loop: spawn one, read the first
line of its report, and spawn the next or stop.

**Decide from the first line of the report alone, when the report arrives.** That line is a
status line: it states where the run stands and asks nothing. What to do about each is
written below, so the next spawn is this skill's instruction and never the report's. The rest of
the report is the consolidator's account of what it did and why it stopped: keep it for the
user, and do not let it change the decision. A report can reach you as the spawn's own result,
or later, as a message that arrives while you are doing something else; a spawn's answer that it
is running in the background is not its report. Decide when the report itself arrives, whenever
that is.

- **`Run not finished: <k> groups completed, <n> remain.`**, with one or more groups completed,
  is routine: not an error, not a question for the user, and not a reason to stop what you were
  doing. Spawn the next consolidator exactly as you spawned the first, with the same prompt, say
  nothing to the user yet, and go back to what you were doing. Whatever reason the report gives
  for stopping, the next step is the same.
- **`Run finished.`** ends the loop.
- **`Run busy.`** ends the loop. The next section says what to do about it.
- **`Run not finished`** with no group completed ends the loop. Tell the user the run is not
  progressing: a consolidator ran and completed nothing.
- **A report that opens with none of these** ends the loop, and is not answered with another
  spawn. Either an error ended that consolidator, or its definition is older than this skill and
  writes no status line. Tell the user what it reported.

**The next consolidator is always a new spawn, never a message to the one that reported.** A new
spawn starts on a fresh context. Continuing the one that reported — by sending it a message, or
by resuming it where this harness offers that — puts the work back into the context it stopped
with.

**One consolidator at a time.** Spawn the next only when the last one's report has arrived. A
second one started while the first is still working does not share the work: depending on the
harness it is served the very groups the first is working on, or it displaces the first and
throws away its reasoning in flight.

When the loop ends, give the user one account of the whole run, from every consolidator's report
together: how many consolidators it took, groups handled, records merged and created, entries
discarded, and anything that could not be finished.

## If a run reports `busy`

`busy` means some worker currently holds this store's consolidation run. **Whether to invoke again is
the user's call, and it is a real decision rather than a formality**, because nothing inside the store
can tell a stopped worker from a slow one — a lease is a timer, and the only evidence that a holder
has stopped is a human saying so.

- If a consolidation is genuinely running right now — someone else's session, or one you started
  moments ago — **let it finish.** Invoking again would displace it and throw away its in-flight
  reasoning.
- If the user says consolidation seems stuck, or the holder's session is gone (a crash, a cancelled
  turn, a killed terminal), **invoke again.** That takes the run over, closes the stranded one, and
  replans from the journal's current state.

Either way nothing is lost: an entry is marked done only when its disposition was actually written, so
a displaced run costs the work in flight and never a journal row. Report the holder's session and pid
to the user and ask, rather than deciding for them.

## What to expect

- On a project whose journal is empty, the consolidator gets `{"done": true}` immediately and reports
  `Run finished.` with nothing to do. That is a successful run, not a failure.
- A large journal takes a long time, and may take several consolidators one after another: a
  backlog of about 120 groups took about 45 minutes and two consolidators. How far each one goes
  before it stops is its own judgment, so the number varies. That is normal.
- If the consolidator reports `busy` with a holder session and pid, see the section above: the
  question is whether that holder is working or stranded, and the user is the one who knows.
