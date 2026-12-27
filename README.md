# legacy-lab

**Reproduce legacy business systems with AI agents: era-bounded, with the timeline and decisions behind the code.**

legacy-lab is a kit for building synthetic legacy codebases to test migration tools and AI-driven modernization. You give it conditions (language, era, industry, country, scale). It builds a fictional company, a timeline of the business events that shaped its system, and the code itself, written phase by phase by a developer agent that only knows what was known on its work date.

Each output comes as a pair: **code + provenance** (the event timeline and the developer's decision notes). With the provenance, you can check whether a migration preserved the business decisions, not just the syntax.

The first release targets Japanese business systems on .NET Framework (VB.NET and C#, 2002 onward).

> **Status:** Requirements approved (2026-10-30). Basic design decided (2026-11-12). Implementation in progress: the timeline commands and the run-folder commands (from `new` to `end`, and `cancel`) work, so a system can be built Phase by Phase. The machine check for code from the future, the preview pages, and packaging do not exist yet. One system (a Japanese parts maker, seven Phases) has been carried through to the end of stage 4, Implementation.

## Documents

- [Requirements](REQUIREMENTS.md) ([日本語](REQUIREMENTS.ja.md))
- [Timeline format](docs/timeline-format.md) ([日本語](docs/timeline-format.ja.md)): how to write timeline rows. Start here if you want to send a pull request.
- [Run folder and script format](docs/run-format.md) ([日本語](docs/run-format.ja.md)): the folder one system is built in, the files the Scriptwriter writes, and the commands.
- [Running one system](instructions/run.md): **to have an AI agent build a system, give it this file.** It leads to the instructions for each role.
- [Design](docs/design.md) ([日本語](docs/design.ja.md))

For the documents in `docs/`, the Japanese version is authoritative.

## Usage

Python 3.10 or later, standard library only; nothing to install. Run from the repository root:

```
python -m legacylab check
python -m legacylab index --country jp --output ../legacy-lab-runs/sample/script/source.sqlite
python -m legacylab export --source ../legacy-lab-runs/sample/script/source.sqlite --work-date 2008-04-01 --industry C --output ../legacy-lab-runs/sample/work/timeline.sqlite
```

- `check`: checks that the timeline in `data/events/` follows the [Timeline format](docs/timeline-format.md). Every problem is listed as `file:line: id: problem`, and the exit code is 1 if there is any.
- `index`: builds the source SQLite from one country's timeline and the world timeline. It is for the Scriptwriter and is never handed to a worker.
- `export`: writes a new SQLite for a worker, holding only the verified rows known by the work date (with `--industry`, only those for that ISIC Rev.4 code). Source URLs, verification and markers are left out, and a `plans` table gives each thread's plan as of the work date. Unverified rows that were left out are listed on screen. An existing file is never overwritten.
- Tests: `python -m unittest`

To build one system, work in a run folder outside this repository:

```
python -m legacylab new ../legacy-lab-runs/sample --country jp --industry C --language vbnet --from 2008 --to 2017 --scale "a parts maker with 120 people"
python -m legacylab check-script ../legacy-lab-runs/sample
python -m legacylab begin ../legacy-lab-runs/sample 1
python -m legacylab ask ../legacy-lab-runs/sample
python -m legacylab reply ../legacy-lab-runs/sample
python -m legacylab fix ../legacy-lab-runs/sample
python -m legacylab end ../legacy-lab-runs/sample
python -m legacylab cancel ../legacy-lab-runs/sample
```

- `new`: creates the run folder and its source SQLite. `check-script`: checks what the Scriptwriter wrote.
- `begin`: opens a Phase and hands the Developer and the Respondent only what belongs to that time. `end`: closes it and leaves only the code.
- `cancel`: gives up the open Phase when the script has to be changed first. Everything made in it is kept, and the code goes back to what it was before the Phase, so the same Phase can be opened again.
- `ask`, `reply`, `fix`: carry questions, answers, and the fix request between the roles.
- Everything handed over passes one gate. If anything is caught, the command lists every reason and changes nothing.

What each command does is in [Run folder and script format](docs/run-format.md).

## Background

legacy-lab generalizes [AI-LMC](https://github.com/mori-ikuri/ai-lmc), a hand-built corpus in which an AI developer, "Yamada," maintained a fictional company's VB.NET system from 2008 to 2017, one business event at a time.

## License

- Kit (scripts and instructions): MIT ([LICENSE](LICENSE))
- Timeline data (`data/`): CC BY 4.0 ([data/LICENSE](data/LICENSE))

To credit the timeline data: "legacy-lab timeline data by Puyun and contributors, CC BY 4.0, https://github.com/mori-ikuri/legacy-lab". Pull requests follow the license note at the end of [Timeline format](docs/timeline-format.md).

---

## 日本語

legacy-lab は、言語・年代・業種・国・規模を条件として入れると、その時代らしいレガシー業務システムを「コード+成り立ち(出来事の年表と判断メモ)」で再現する仕組みです。移行ツールやAIによるモダナイゼーションを試す人のための題材づくりを目的にしています。

AIのエージェントに1本作らせたい人は、[instructions/run.md](instructions/run.md) を渡してください。役ごとの指示書へは、そこからたどれます。

いまは実装の途中です。年表を点検して作業日で切る命令(check・index・export)と、1本の作業場をPhaseごとに進める命令(new・check-script・begin・ask・reply・fix・end・cancel)が動きます。コードに混ざった未来を拾う機械の点検・人が見る画面はまだです。1本目(日本の部品メーカー、7つのPhase)は、④の実装の最後まで通りました。⑤の梱包はまだです。詳しくは[要件定義](REQUIREMENTS.ja.md)、[年表の書き方](docs/timeline-format.ja.md)、[1本の作業場と、脚本の書き方](docs/run-format.ja.md)、[仕組みの設計](docs/design.ja.md)を見てください。ライセンスは、仕組み(スクリプト・指示書)がMIT、年表のデータ(`data/`)がCC BY 4.0です。
