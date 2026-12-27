# Run folder and script format

English | [日本語](run-format.ja.md)

> The Japanese version is authoritative. If the two versions differ, follow the Japanese version.

The shape of the run folder used to build one legacy system, and the rules for the files the Scriptwriter writes. It is written so that the Scriptwriter and the agent running one system need to read only this document. The reasoning is in the [Design](design.md), and the outside-world timeline is in the [Timeline format](timeline-format.md). Stage 1 to stage 5 refer to the five stages in the requirements (stage 1 Conditions, stage 2 World, stage 3 Timeline, stage 4 Implementation, stage 5 Packaging). A date in parentheses is the date the rule was decided.

## The run folder

A run folder is created outside this repository, one for each system. `python -m legacylab new` creates it (decided 2026-12-26).

```
<name of the system>/
  control/                 Written by the kit
    conditions.json        The conditions from stage 1
    state.json             The current Phase and work date
    log.jsonl              The record of commands (when, what, in which Phase)
    kept/01/               The decision notes, questions and answers, and a copy of the code of a closed Phase
  script/                  Written by the Scriptwriter. The Inspector only reads it
    source.sqlite          The outside-world timeline (the source table, with verification and sources)
    world/                 Stage 2: the world. Free text is fine. Never handed to anyone
    people.json            Stage 2: the people
    events.jsonl           Stage 3: the company events (tool adoptions go here too)
    phases.json            Stage 3: the Phases
    phases/01/
      notes.md             The Scriptwriter's private notes. Never handed to anyone (optional)
      work/                Papers and real things handed to the Developer at stage 4
      answer/<person id>/  That person's papers and real things, handed to the Respondent at stage 4
  work/                    The Developer's place
    START-HERE.md          The Developer's instructions
    papers/                The papers and real things of the time
    timeline.sqlite        The tables of what was known by the work date
    notes/questions.md     Questions and answers
    notes/decisions.md     Decision notes
    notes/fix-request.md   The Inspector's fix request (only when there is one)
    src/                   The code. It stays when the Phase changes
  answer/                  The Respondent's place
    START-HERE.md          The Respondent's instructions
    inbox.md / outbox.md   Questions that arrived / answers written
    people/<person id>/    That person's papers, real things, tables, and what they were asked so far
  review/01/               The Inspector's report and fix request
  preview/                 Pages for humans to look at
  output/                  The finished output
```

## Conditions (control/conditions.json)

`new` writes the conditions settled at stage 1. They are not changed later.

| Field | Content | Example |
| --- | --- | --- |
| country | Country (two letters). It must have a timeline | `jp` |
| industry | Industry. An ISIC Rev.4 code | `C` |
| language | The language to build in, as named in the timeline's `tech` | `vbnet` |
| from, to | The years in which the system's story starts and ends. Work dates fall within them | `2008`, `2017` |
| scale | The size, and a few words about the company (free text) | `従業員120人の部品メーカー` |
| timeline | The fingerprint (SHA-256) of the outside-world timeline that was used. `new` computes and writes it | |

## Files the Scriptwriter writes

### people.json (people)

An array with one object per person.

| Field | Required | Content |
| --- | --- | --- |
| id | Required | Lowercase letters, digits, and hyphens (e.g. `sato`) |
| name | Required | What the person is called, in the language of the country |
| title | Required | Department and job |
| role | Required | `developer` (the Developer), `respondent` (someone who answers questions), or `other` (someone who appears, but cannot answer when asked) |
| areas | Required for respondent | The business areas the person knows, from the 10 terms in the [Timeline format](timeline-format.md) |
| from, until | Optional | The first and last day the person is with the company (YYYY-MM-DD). Without them, the person is always there |

- On the work date of every Phase there is exactly one developer. A change of developer is expressed with `from` and `until`.

### events.jsonl (company events)

One event per line of JSON. The rules for dates, stages, and threads are the same as in the outside-world timeline.

| Field | Required | Content |
| --- | --- | --- |
| id | Required | `co-<year>-<short name>` (e.g. `co-2008-double-billing`) |
| thread | Only for stories with two or more stage rows | A name that links the same story |
| known | Required | The day the company learned of it |
| occurred | Required | The day it happened. For something still to come, the planned date. `null` if not decided |
| stage | Required | decided, confirmed, changed, effective, cancelled |
| title | Required | Headline |
| impact | Required | What it made necessary in the work or the systems (one line) |
| areas | Required | Business areas. One or more of the 10 terms |
| people | Required | The ids of the people who know of it. `["*"]` for everyone in the company |
| world | Optional | The id of the outside-world timeline row that set it off |
| phase | Optional | The number of the Phase whose changes respond to the event |
| tool | Only for the adoption of a tool | The tool that was adopted. See the next table |

Inside `tool`:

| Field | Required | Content |
| --- | --- | --- |
| product, version | Required | The same names and versions as `tech` in the outside-world timeline |
| basis | Required | The id of the row that shows the version had become available. `null` if there is not enough to go on |

- Company events have no sources and no verification (sources, status, verified), so that a fictional story does not carry invented evidence.
- For the adoption of a tool, `stage` is `effective`, and `occurred` is the day the company started using it. The `basis` row is a verified effective row for the same product and version, and it happened on or before the day the company started using the tool.
- A tool whose `basis` is `null` is not regarded as available. It is listed as "needs a look" and shown to the human at stage 3.

### phases.json (Phases)

An array with one object per Phase, numbered in order from 1.

| Field | Required | Content |
| --- | --- | --- |
| number | Required | A serial number from 1 |
| work_date | Required | The work date: the day work on the Phase starts |
| due | Required | The day of handing over. On or before the work date of the next Phase |
| title | Required | Headline |
| purpose | Required | The business purpose |
| includes | Required | What changes this time (array) |
| leaves | Required | What is left alone this time (array) |
| questions | Optional | How many questions the Developer can ask. 5 if left out |
| ahead | Optional | Dates later than the day of handing over that may be written in the papers (array). E.g. `["2008-12"]` |

- A Phase has one work date. The Developer starts building with only what had reached them by the work date (decided 2026-12-26).
- Dates written in code comments fall between the work date and the day of handing over.

### Inside phases/01/ (the papers and real things of the time)

- What is placed in `work/` goes into the Developer's `work/papers/` as it is. Put in everything the Developer has at hand at that time. Papers from the previous Phase do not stay automatically, so anything that should still be at hand is placed again.
- `answer/<person id>/` must hold `about.md` (what the person knows, how they talk, and what they do not know). Real things they can hand over when asked go in `documents/`. The folder names are the same as the ids of the respondents who are with the company on that work date.
- Papers are written in the language of the country settled at stage 1. They are written as if by someone of the time, and hold no words from the kit's side, such as AI, script, or Phase.
- The program the Developer wrote earlier (the model to follow) is written at stage 2 and placed in `phases/01/work/`. The other papers are added at stage 4 (decided 2026-12-26).
- Part numbers, slip numbers, and other numbers are not given a form that can be read as a date (`2008-4`, `20080408`, and so on; also `4/8/08` in a country that writes the month first), because 5 of the gate stops them.
- Papers for the second and later Phases are written after the code of the previous Phase exists, and after reading it.

## The gate

Everything that crosses the partitions of the run folder to reach the Developer or the Respondent passes the gate. If anything is caught, nothing is handed over, and the command stops and lists every file name and reason (decided 2026-12-26).

| What is looked at | When it stops |
| --- | --- |
| 1. Origin | A file from outside the place decided for handing over (`phases/<number>/work/` or `phases/<number>/answer/<person id>/`), a symbolic link, or a file whose name starts with `.` |
| 2. Same content | The whole content is the same as a file in a place that is not handed over (`world/`, `notes.md`, the JSON files of the script, anything in a Phase not yet opened). When handing to the Developer, files in that Phase's `answer/` are compared too. For `notes.md`, even one long line written in it as it is stops the command: 20 or more characters, not counting spaces, or 40 or more when the country is `us` |
| 3. What is not known yet | The id or title of a row that becomes known after the work date (outside world and company) is written in it |
| 4. What the person does not know | The id or title of a company event whose `people` does not include the receiver is written in it |
| 5. Dates ahead | A date later than the day of handing over is written in it. Planned dates visible as of the work date, and dates listed in `ahead`, pass |
| 6. Words of today | The name of an AI, or a word from the kit's side, is written in it |

- The same content as a paper of a closed Phase does not stop. This is so that a paper still at hand can be handed over again.
- In 2, for files that can be read as text, a different kind of line ending or spaces at the ends of lines do not count as a difference. The real things in `documents/` that `reply` hands over are left out of what 2 compares with, because they are decided to be handed over when asked for.
- In 3 and 4, files that can be read as text are compared with spaces and line breaks taken out, so that a title broken over two lines is found too.
- 5 lets dates from the work date to the day of handing over pass because the real things of the time normally hold dates a little ahead, such as delivery dates of orders and planned meetings (decided 2026-12-26).
- 3, 4, and 6 also search files that cannot be read as text (such as spreadsheet files), as bytes, in UTF-8, UTF-16, and the country's old character encoding (CP932 for Japan, CP1252 for the United States). 5 looks only at files that can be read as text. The names of files that could not be looked at are shown on screen.
- Forms of dates looked at in 5: `2008-04-08`, `2008/4/8`, `2008.4.8`, `20080408` (an eight-digit number), `2008-04`, `2008/4`, `2008年4月8日`, `2008年4月`, `2008年`, `平成20年4月8日`, `平成20年4月`, `平成20年`, and `H20.4.8`. The Reiwa era (`令和`, `R`) is looked at in the same forms. The first year of an era, written `平成元年` or `令和元年`, is looked at too. File names are looked at too.
- In 5, a form that is only digits, with no `年` and no era name, counts as a date only when the year is from 1900 to 2049, so that part numbers and other numbers are not taken for dates (decided 2026-12-26).
- In 5, for a country that writes the month first (`us` for now), these forms are looked at too (decided 2026-12-27). In all of them, the year is from 1900 to 2049.
  - Forms that are only digits are read as month, day, year: `9/12/2008`, `09-12-2008`, `09.12.2008`, `9/12/08`, and `10/2012`. A two-digit year is looked at only with `/`; 00 to 49 are the 2000s, and 50 to 99 the 1900s. `10-12-08` is a common form of part number, so it is not looked at.
  - The name of the month is read in full, in its short form, and in capitals: `Sept. 12, 2008`, `SEP 12 2008`, `September 12th, 2008`, `12 September 2008`, `12-Sep-08`, `September 2008`, and `September of 2008`.
  - The name of the month with a two-digit year is looked at only with `-` or `'` between them: `Sep-08`, `Sep '08`, and `Dec. '12`. `Sep 08` cannot be told from a day, so it is not looked at. A day written `Sep-08` is read as September 2008.
  - In a range, the last day or the last year is looked at: `Sept. 12-14, 2008`, `September 12 - 14, 2008`, `2012-2013`, and `2012 to 2013`. Two years are a range only when the earlier one comes first.
  - Four digits alone are a year only after a word that says so, such as `in 2012`, `end of 2012`, or `FY2012` (in, by, since, until, through, thru, during, before, after, early, late, mid, end of, year, FY, CY, copyright, (c), ©).
  - The year of a model is not looked at: `model year 2012`, `2012 model year`, and `MY2012`. Car makers speak of the cars of later years all the time.
  - A date with no year (`9/12`), a date that does not exist (`13/45/2008`), a quarter (`Q4 2012`), an eight-digit number that starts with the month (`09122008`), and four digits with no such word (`2012 pcs`) are not looked at.
- The instructions (START-HERE.md) are the voice of the kit, so 5 and 6 are not applied to them.

## Commands and flow

| Command | What it does |
| --- | --- |
| `new <run>` | Takes the conditions from stage 1, creates the seven sections and `conditions.json`, and builds `source.sqlite` |
| `check-script <run>` | Checks the script: the writing rules, the links between ids, and the order of dates. Also lists the tools that need a look |
| `begin <run> <number>` | Opens a Phase. Checks the script, passes the gate, and lays out only the things of that time in the Developer's and the Respondent's places |
| `ask <run>` | Carries the Developer's new questions through the gate to the Respondent's `inbox.md`. Counts them, and does not carry them past the set number |
| `reply <run>` | Carries the answers and real things in the Respondent's `outbox.md` through the gate to the Developer |
| `fix <run>` | Carries the Inspector's `review/<number>/fix-request.md` through the gate to the Developer. Once per Phase |
| `end <run>` | Closes the Phase. Leaves only `src/` and moves the rest to `control/kept/<number>/`. `src/` is also copied |
| `cancel <run>` | Gives up the open Phase. Moves `work/`, `answer/`, and `review/<number>/` to `control/kept/<number>-cancelled-<how many times>/`, and puts `src/` back as it was before the Phase was opened |

- If the run folder would be inside the repository, `new` stops without creating it.
- `cancel` is for when work cannot go on without changing the script, such as a request that contradicts itself. After changing the script, open the same number again with `begin`. What was cancelled is kept too, not lost.
- `check-script` does not stop when papers are missing from a Phase that is not opened yet. It shows what is missing on screen as "not there yet". `begin` stops unless all the papers of the Phase being opened are there.
- `begin` works only when the previous Phase is closed and the number is next in order.
- The review happens after the Developer finishes building and before `end`. Fixes are finished within the same Phase.
- `end` stops when a question has no answer yet, or when there is a link in `src/`. It writes the number of files and lines in `src/`, the number of questions, and the number of decisions to `log.jsonl`, and empties the Respondent's place.

### Tables handed to the Developer (work/timeline.sqlite)

- `events`, `plans`: the outside-world timeline. Rows for the industry from stage 1 that are verified and were known by the work date. The columns handed over are the same as in `export`.
- `company_events`, `company_plans`: the company events. Rows known by the work date whose `people` includes the Developer. `people`, `world`, and `phase` are left out.
- `tools`: the tools and versions the company uses on the work date. Only those whose first day of use is on or before the work date. If a product has several versions, the one adopted last.
- `meta`: the work date and the day of handing over.

The Respondent gets tables of the same shape for each person. Outside-world rows are only those that overlap the person's `areas`, and `tools` is left out.

## How to write questions and answers

The Developer adds to the end of `work/notes/questions.md` and stops working.

```
## Q1 -> sato
請求の端数は、明細ごとに丸めていますか。

## D1 -> suzuki
得意先の一覧があれば、見せてください。
```

- `Q` is a question. `D` asks to be shown a document that already exists. Each is numbered in order from 1.
- Only `Q` is counted. One `Q` asks one thing.
- It is addressed to the id of a respondent who is with the company at that time.

The Respondent writes in `answer/outbox.md`. To hand over real things, the last line starts with `hand over:`, followed by the names of files in that person's `documents/` (one per line if there are several).

```
## Q1
消費税は、月の合計に1回かけてるわよ。

## D1
はい、これ。去年のだけどね。
hand over: 得意先一覧.xls
```

- `reply` adds the answer right under the question in `questions.md` as `### A1` or `### AD1`, and puts the real things in `work/papers/handed/`.
- Questions and answers that have been carried are also kept in that person's `asked.md`, so that the next time the same person is asked, they do not contradict what they said before.

## How to write decision notes

The Developer writes what they decided themselves, without getting an answer, in `work/notes/decisions.md`.

```
## 1. <何を決めたか、1行で>
根拠: <何を見て、どう考えたか>
迷った案: <ほかに考えたもの。なければ「なし」>
影響: <この判断が効いているところ>
```

(In order: what was decided, in one line; the grounds: what was seen and how it was weighed; the alternatives considered, or "none"; and where the decision has an effect.)

- The decision notes become the provenance of the output. Their content is not written in code, comments, screens, or the papers of the time.
- When the Phase is closed they move to `control/kept/` and are not handed to the Developer of the next Phase, because that Developer starts from having forgotten the earlier reasons.
