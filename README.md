# legacy-lab

**Reproduce legacy business systems with AI agents: era-bounded, with the timeline and decisions behind the code.**

legacy-lab is a kit for building synthetic legacy codebases to test migration tools and AI-driven modernization. You give it conditions (language, era, industry, country, scale). It builds a fictional company, a timeline of the business events that shaped its system, and the code itself, written phase by phase by a developer agent that only knows what was known on its work date.

Each output comes as a pair: **code + provenance** (the event timeline and the developer's decision notes). With the provenance, you can check whether a migration preserved the business decisions, not just the syntax.

The first release targets Japanese business systems on .NET Framework (VB.NET and C#, 2002 onward).

> **Status:** Requirements approved (2026-10-30). Basic design decided (2026-11-12). Implementation in progress: the timeline commands (`check`, `index`, `export`) run; building a whole system does not yet.

## Documents

- [Requirements](REQUIREMENTS.md) ([日本語](REQUIREMENTS.ja.md))
- [Timeline format](docs/timeline-format.md) ([日本語](docs/timeline-format.ja.md)): how to write timeline rows. Start here if you want to send a pull request.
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

## Background

legacy-lab generalizes [AI-LMC](https://github.com/mori-ikuri/ai-lmc), a hand-built corpus in which an AI developer, "Yamada," maintained a fictional company's VB.NET system from 2008 to 2017, one business event at a time.

## License

- Kit (scripts and instructions): MIT ([LICENSE](LICENSE))
- Timeline data (`data/`): CC BY 4.0 ([data/LICENSE](data/LICENSE))

To credit the timeline data: "legacy-lab timeline data by Puyun and contributors, CC BY 4.0, https://github.com/mori-ikuri/legacy-lab". Pull requests follow the license note at the end of [Timeline format](docs/timeline-format.md).

---

## 日本語

legacy-lab は、言語・年代・業種・国・規模を条件として入れると、その時代らしいレガシー業務システムを「コード+成り立ち(出来事の年表と判断メモ)」で再現する仕組みです。移行ツールやAIによるモダナイゼーションを試す人のための題材づくりを目的にしています。

いまは実装の途中で、年表を点検し、作業日で切る命令(check・index・export)が動きます。1本を作るところはまだです。詳しくは[要件定義](REQUIREMENTS.ja.md)、[年表の書き方](docs/timeline-format.ja.md)、[仕組みの設計](docs/design.ja.md)を見てください。ライセンスは、仕組み(スクリプト・指示書)がMIT、年表のデータ(`data/`)がCC BY 4.0です。
