# Running one system

For the agent a person asked to build a legacy system with this kit. You run the stages, carry nothing by hand, and stop where the person decides. You do not play any of the roles yourself.

Read [the run format](../docs/run-format.md) first. It defines the folders, the files, and the commands.

## The roles

| Role | Instructions | Works in | May read |
| --- | --- | --- | --- |
| Scriptwriter | [scriptwriter.md](scriptwriter.md) | `script/` | everything |
| Developer | `work/START-HERE.md`, made by `begin` | `work/` | `work/` only |
| Respondent | `answer/START-HERE.md`, made by `begin` | `answer/` | `answer/` only |
| Inspector | [inspector.md](inspector.md) | `review/` | everything |

- **One conversation for each role, and a new one for each Phase.** Someone who has seen the script can never become the developer. A developer who remembers the last Phase is not the same developer.
- **Start each role inside its own folder.** If your tool can limit which folders an agent may touch, limit it to that one. If it cannot, copy the folder to a place with nothing around it, let the agent work there, and copy the result back.
- **Know what your tool adds by itself.** Many tools tell an agent its folder, today's date, and the account it runs under, and load your own instruction files and memory. Switch off what you can, and give the run folder a plain name. When a Phase is done, make sure today's date, your name, and your mail address are nowhere in it.
- **Say nothing extra.** Tell the developer to read `START-HERE.md` and begin. Do not explain the purpose, name the kit's stages, praise, correct, or hint. Anything you say is a leak that no check can see.
- **Never carry a file yourself.** Use the commands. They check what crosses the boundary. If one refuses, fix the cause in `script/`, `answer/outbox.md`, or `review/`. Do not work around it. When `ask` refuses, tell the developer only to write that question again in their own words.

## One way to start a role: Claude Code

This worked in December 2026. Start each role with `claude -p` inside its own folder, with these options:

- `--safe-mode`, `--setting-sources ""`, and `--strict-mcp-config`, so that your own instruction files, skills, hooks, and servers stay out
- `--restricted`, with only the tools the role needs in `--tools`, and no web
- in `--settings`: `autoMemoryEnabled` false, and `permissions.blockReadsOutsideWorkingDirectories` true. Add `--add-dir` only for the scriptwriter and the inspector
- `--output-format json`, for the time and the amount used, and `--resume` with the session id to continue after an answer

Try it first. Start a conversation the same way, ask which instructions it was given, and have it read a file next to its folder. It must know of none, and be refused. A shell can still read other folders, so give a role a shell only for the few commands it needs. Afterwards, look through the transcripts for anything outside the folder.

## Stage 1: conditions — stop

Settle these with the person: language, period, industry, country, and scale. Say them back, and wait for a yes.

```
python -m legacylab new <run> --country jp --industry C --language vbnet --from 2008 --to 2017 --scale "a parts maker with 120 people"
```

`<run>` must be outside this repository.

## Stages 2 and 3: the world and the timeline — stop

Start the scriptwriter. When `check-script` passes, show the person one or two pages: the company in a paragraph, the people, and a table of dates with outside events, company events, and Phases side by side. Show where the day something was known differs from the day it happened. List any tool marked as needing a look.

Wait. Bring corrections back to the scriptwriter until the person says yes.

## Stage 4: one Phase at a time

1. The scriptwriter writes the papers for this Phase. Before the first Phase, have the inspector read the developer's earlier program too, because everything built later copies it. The scriptwriter fixes what is found.
2. `python -m legacylab begin <run> <number>`
3. Start a new developer in `work/`.
4. When the developer stops with a question: `ask <run>`, start or resume the respondent in `answer/`, then `reply <run>`, and let the developer continue. Do not improve an answer because it looks incomplete.
5. When the developer says the work is done, start the inspector. If there is a `fix-request.md`: `fix <run>`, let the developer make the changes, and let the inspector look at them once.
6. `python -m legacylab end <run>`

If the developer finds that the request contradicts itself, that is a matter for the script. Run `cancel <run>`, return to stage 3, and open the Phase again with a new developer. The cancelled version is kept.

You do not ask the person to approve each Phase.

## Stage 5: packing — stop

Show the person the inspector's reports and the build result. They decide whether it goes out.

## Keep count

`control/log.jsonl` records the commands. Add what it cannot see to `control/usage.md`: the time each stage took, and how much each role used, if your tool shows it.
