# TODOS

> Only outstanding or planned work. Done work is deleted, never ticked; git history remembers it if needed.
> No particular order, priorities, statuses, assignees, changelogs. Entries are simply statements.
> Written for a stranger. Every entry must make sense cold without conversation context, including to an outside contributor or AI agent.

Most entries below came from one report: an agent drove Serena's REPL interface and its
bundled clangd (19.1.2, `--background-index --limit-references=0`) over a C firmware port of
about 93 source files and 46 headers, for long enough to hit the rough edges repeatedly. Each
entry keeps the observation behind it. Two things in that report are not todo items: the
refusals it settled on (`rename_symbol` and `safe_delete_symbol` are unusable on a codebase
where functions are also reached through literal address tables and `.S` stubs) are correct
behavior reports, folded into the atomicity entry below; and its configuration findings
(narrow the index, exclude decompiler exports, keep a compilation database) are already
expressible in project configuration and are not code changes.

## Miss cost and a wedged LSP layer

Reported behavior: a lookup for a name that exists nowhere, scoped to a directory (46 headers,
93 files), runs into the request ceiling without an answer — twice — and afterwards every LSP
call stalls, including a file-scoped lookup that had answered in 0.1 s immediately before,
while `fs.find_file` keeps working. The connection returned once after about a minute of idle,
and a batch issued after that recovery hung again. Scoped to a single file, the same miss
returns `[]` in milliseconds. Only hits use the fast path.

This is the worst defect in the report: it costs a session, not a call, and an agent that does
not know the rule will spend its remaining turns on stalled calls. The intended shape is a miss
that costs no more than a hit and cannot poison later calls — a bounded wait with a partial
result, whatever the reference search does internally to identify "nothing to look for". The
file-scoped fast path shows the information to decide early is available before dispatching.

Not verified in this repository yet; the first step is reproducing it, since the fix depends on
whether the ceiling is hit inside clangd's reference search, in the LSP client's wait, or in the
symbol matcher that fans a pattern over a file set. Critical: it bites today for anyone using a
directory scope.

Where to look: requests wait on `ResponseResult.get_result` with
`DEFAULT_LS_REQUEST_TIMEOUT` (300 s) in `src/solidlsp/ls_process.py` and raise `TimeoutError`, so
a single slow request is loud, not silent. A session that stalls on *every* following call
therefore points at the request-handling thread never draining the queue, not at a swallowed
timeout — that hypothesis is unverified and needs a live language server.

## Empty result versus ceiling hit

`find_referencing_symbols` and the symbol search return an empty result both when there is
nothing to find and when the request was abandoned at the character or time ceiling, so an agent
cannot tell "no callers" from "gave up". In the report this ambiguity was dangerous precisely
where it matters — a symbol that appeared unreferenced, on a codebase where the real uses are
address tables clangd never sees.

The intended shape is partial results plus a stated reason when a search was cut short, so a
truncated answer reads as truncated. This is the reporting half of the previous entry and can
land independently. Critical: it is the difference between a wrong conclusion and an incomplete
one.

The rendering half is already labeled: `TextOutputUtils.limit_length` prefixes every shortened
result with "The answer is too long (N characters)", and the reference renderer names its
fallback level (references without surrounding lines, counts per file, total count). So the
remaining ambiguity is not in rendering but in the search itself — a request that is abandoned
or times out and yields an empty list, which would look exactly like "no references". Unverified;
it needs the reproduction described in the first entry.

## Recovering a stuck language server

`RestartLanguageServerTool` exists (`src/serena/tools/symbol_tools.py`), but the report's only
recovery from a stalled LSP layer was ending and restarting the session, which loses the
conversation. Asked for: a cancel, a per-call timeout, or a restart that actually clears a
wedged request.

Open question: whether that tool is exposed under the shipped mode configuration, and whether
it recovers a request that is already stuck rather than only a server that idles. Answer that
before designing anything new — the cheapest fix may be to make an existing tool reachable and
effective. The wedge described in the first entry happens inside request handling rather than at
startup, so a restart is not obviously enough; reproduce before building on the assumption.

## Macro search

`#define` macros are not symbols, so a name-only lookup cannot resolve them. The report's whole
RAM map lives in macros (`RAM_BATTERY_UNITS` and hundreds more), and the answer for them was
"grep it", which is exactly what the symbolic tools exist to avoid.

Asked for: index `#define` macros or add a macro search that resolves a macro name to its
definition sites. Open question: whether clangd's index can be asked for macros at all in the
supported version, or whether this becomes a cheap regex layer over the indexed files — the
second is smaller and does not depend on the LSP backend. Critical: an itch for
macro-heavy C, invisible to projects that use few macros.

## Atomic rename

`rename_symbol` is unusable on the reported codebase, and not because of scope: the index was
narrowed to the sources and the blast radius stayed at three files, yet a rename and a rename
back applied three changes in one direction and one in the other, immediately and also after a
twelve-second settle, leaving the header and a call site renamed. The project's own rename
procedure is therefore a batch over its annotation data plus the build's name target, entirely
outside Serena.

The intended shape is the general one, not C-specific: a workspace edit is all-or-nothing —
either every edit applies or none does, verified before writing or rolled back after — or the
operation fails before touching a file. The observation also bears on the reported "rename
reaches into excluded directories" case, which disappears once the edit set is computed and
verified as one unit.

Partial application is worse than refusal for an agent, which cannot reliably see a half-applied
rename and will build on it. Critical: highest in this list after the hang, because silent
corruption survives the session.

## Project-wide diagnostics

There is a per-file and a per-symbol diagnostics call, but no folder or glob variant, so a batch
that wants to know whether its edits introduced warnings must shell out to a build or loop over
files. Asked for: a project-wide (glob or folder) diagnostics call.

Values to settle first: `make tidy`-style projects have their own gate and the LSP view is one
translation unit at a time, so the call should be described as a faster hint, not as a
replacement for the build. Critical: useful in any project whose gate is a whole-tree lint; this
fork's token-frugality default (a 16 000-character answer ceiling) means the result needs to be
filterable by severity and glob, not just concatenated.

## Truthful tool availability

`is_tool_function_available` was reported to answer `False` for `lsp.get_diagnostics_for_symbol`
where the method was enabled and worked, which makes any caller that gates on it wrong. The seam
is `Agent.is_tool_function_available` (`src/serena/agent.py`), delegating in the REPL interface to
`SerenaReplEntrypoint.is_tool_function_available` (`src/serena/repl/repl.py`), which resolves the
method's `corresponding_tool` metadata.

Not reproducible in this checkout: the entrypoint path maps enabled methods to their tool classes
correctly, and `test/serena/repl/test_repl.py::TestToolAvailability` now pins both directions (an
optional method enabled through the API scope reports its tool as available; a method that was
not included does not). The report may predate that code, or passed a method name where a tool
class is expected — the method takes a `type[Tool]`, is not exposed to the REPL, and silently
answers `False` for a string, which is the one plausible remaining defect here.

The intended shape is what the name says: what is reported available is what can be called.
Critical: if the mismatch is real it silently disables features that work — worth one probe in a
live session before either fixing anything or dropping the entry.

## Project activation outside the initial project

A session is bound to one project for its lifetime: paths outside the project root are rejected,
`activate_project` is listed as a tool but unreachable from the session, and there is no per-call
project switch. The report's need is concrete — running write experiments (the rename atomicity
probe, a project-wide diagnostics run) in a git worktree instead of the working tree.

Asked for: project activation and per-call project selection available from the REPL. Open
question: which shape wins — an activation call, a per-call `project` argument, or a second
session — given that a bound session is what makes the index cache and the LSP layer cheap. The
worktree use case only needs read-write isolation, so a per-call path may be enough.

Note for this fork specifically: clients here start Serena with `--context=ide
--project-from-cwd`, and the `ide` context sets `single_project: true`, which is why activation
disappears from the tool set entirely. Any change lands behind that setting, not in place of it.

## Post-upgrade regression checks

Not a defect, a chore that must survive every Serena or clangd upgrade, and the checks the
entries above are measured by. On a C project with a compilation database: `make compdb` still
produces a database the server picks up — the symptom of failure is every file filling with
false `'<header>' file not found` and undeclared-function diagnostics, which makes all
diagnostics worthless; and `find_referencing_symbols` still matches grep on known counts (in the
report: one call for the PLL init, four for the input-escape handler across two files, one for
the menu cursor step).

Each entry above carries its own probe: a directory-scoped miss answers `[]` quickly and leaves
the next file-scoped lookup working; a cut-short search says so; rename out and back leaves
`git status --porcelain` clean; a typedef body including `;` produces a zero-byte diff;
`insert_before_symbol` keeps a doc comment with its definition; a dry run yields ids as data; an
over-budget overview shows a truncated listing; a macro name resolves; a glob diagnostics run is
compared against the project's lint target; availability matches reality; and a worktree session
can repeat the rename and diagnostics checks. Run them in a fresh session — the LSP layer does
not survive an induced hang — and after any probe that writes, require
`git status --porcelain -- src include` to be empty.
