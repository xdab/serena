# AGENTS.md

This is a **personal fork of Serena** (the MCP server providing language-server-backed semantic
code tools; see `README.md` for what it is and `docs/` for upstream documentation).

## This fork is not for contributing back

Changes on this fork are private customizations. They are **not** upstream contributions.

- Do not prepare, split, rebase, or reformat work here as a pull request against `oraios/serena`.
- Do not add `CHANGELOG.md` entries, news fragments under `news/`, or follow
  `CONTRIBUTING.md`'s contribution flow for changes made here.
- If an upstream change is ever worth contributing, do it from a separate branch cut from
  `origin/main`, not from the customization branch — do not untangle it from local changes.
- Do not push to `upstream`. Do not push anywhere without being asked.

Remotes: `origin` is the personal fork, `upstream` is `oraios/serena`.

Branches: `main` mirrors upstream and is not modified locally; all customization lives on the
`custom` branch, which is expected to sit permanently on top of upstream `main`.

## Why this fork exists

To apply machine- and preference-specific customization — client registration, token-frugality
settings, and the ability to patch behavior that has no upstream knob — while remaining able to
pull upstream development. `git pull --rebase upstream main` on `custom` is the intended sync
path.

## Customizations in effect

### Build and install from source

- Built with `uv` (Python 3.11–3.14; hatchling backend). There is no compile step: "build" means
  resolving dependencies and installing the console scripts.
- `uv build -p 3.13 .` produces sdist + wheel in `dist/`.
- Installed as a tool with `uv tool install --reinstall -p 3.13 .` (per `CONTRIBUTING.md`),
  providing `serena`, `serena-agent`, and `serena-hooks` on `PATH`.
- The install is a **copy, not editable**. After any source change, re-run the install command
  before testing; the installed tool is otherwise a frozen snapshot of the checked-out commit.

### Global configuration (`~/.serena/serena_config.yml`)

- `default_modes: [no-memories]` — drops the six memory tools and the onboarding workflow, and
  removes the `mem` facade from the REPL. Rationale: project knowledge is maintained as plain
  markdown files and read with the agent's own file tools; Serena's memory tooling adds schema
  and prompt cost for no benefit here.
- `default_max_tool_answer_chars: 16000` (upstream default: `150000`) — a soft ceiling on tool
  result length. The model can still raise it per call via `max_answer_chars`; this only changes
  the default, so a wide `find_referencing_symbols` or C/C++ header expansion cannot silently
  flood the context.
- `base_modes: [interactive, editing]` retained. Verified harmless in combination with
  `no-memories`: `editing` excludes only `replace_lines`, `insert_at_line`, `delete_lines`;
  `interactive` excludes nothing.
- `language_backend: LSP`.

### Client registrations

All three clients run Serena over **stdio**, with `--context=ide --project-from-cwd`:

- `--context=ide` excludes Serena's `read_file`, `create_text_file`, `execute_shell_command`,
  `find_file`, `list_dir` — the clients' own file/shell tools cover those, so this avoids
  duplicated functionality and prompt cost.
- `--project-from-cwd` makes the client's session directory the project; combined with `ide`'s
  `single_project: true`, `activate_project` then disappears from the tool set entirely.
- stdio is preferred over a persistent HTTP server: fewer failure modes, nothing to keep running.

Registered in: pi (`~/.pi/agent/mcp.json`, `exposure: direct`, `timeout: 600`), opencode
(`~/.config/opencode/opencode.jsonc`, under `mcp.servers`), ZCode (`~/.zcode/cli/config.json`,
under `mcp.servers` with `timeoutMs`).

Timeouts are set high (600 s) because the first symbol lookup in a project starts the language
server and may index, which far exceeds a typical MCP default of 60 s.

### Deliberately not done

- **No `serena-hooks` lifecycle hooks** (`activate` / `remind` / `cleanup` / `auto-approve`).
  They are in-repo and already installed, but `remind` *denies* tool calls after a burst of
  grep/read calls; that friction is not wanted. Revisit only if the agent demonstrably
  over-relies on grep.
- **No MCP proxies or "code-mode" wrappers.** The REPL interface already exposes a single tool.
- **No additional MCP extensions** for any client.
- **No tree-sitter indexers** as a Serena replacement.
- **No routing rules in this file.** Telling agents when to prefer grep over symbolic tools is
  each project's business; this fork does not impose a policy.

## Serena usage in this fork

- Interface: **REPL** (`--agent-interface repl`, the default). Tools are `initial_instructions`
  and `serena_repl`; all functionality is reached by writing Python against the `s` object
  (`s.lsp`, `s.fs`, `s.edit`, `s.shell`, `s.cfg`). `s.info("<facade>")` documents a facade.
  The per-operation `tools` interface is not used here.
- `s.mem` does **not** exist under `no-memories`.
- Because memory tools are disabled, Serena renders only a *listing* of project memories, never
  their contents. To read project knowledge, open the markdown files in `.serena/memories/`
  directly — start with `critical_info.md`. That file's content usually also arrives embedded in
  the project activation prompt, since this project's `.serena/project.yml` sets
  `initial_prompt: "{{ embed_memory("critical_info") }}"` (a project-level embed that
  `no-memories` does not suppress).
- Upstream's own `AGENTS.md` convention — "always call `initial_instructions`" — still holds;
  it is what yields Serena's manual, the session id, and the project activation message.

## Build, test, quality gates

- Environment: `uv venv -p 3.13 && uv sync --extra dev` (see `CONTRIBUTING.md`).
- Formatting and type checking: `poe lint` (checks only), `poe format` (rewrites all of
  `src scripts test`), `poe type-check`; see "Change procedure" for the per-file invocation.
- Tests: `pytest` (configuration in `pyproject.toml`; tests live in `test/`).
- Tools can be exercised without an LLM via `scripts/demo_run_tools.py`.
- A cheap end-to-end smoke test of an install is an MCP handshake over stdio:
  `initialize`, then `tools/list`, against `serena start-mcp-server` — it proves project
  activation and tool exposure without needing a client.

## Change procedure

- Make the change with file-editing tools rather than shell rewrites, and take the smallest
  seam that expresses it: a facade method (`src/serena/repl/api/`), the tool wrapper
  (`src/serena/tools/`), or the shared helper below both (`src/serena/util/`).
- A behavior change ships with a test, and the docstrings that state the old behavior change with
  it — tool and facade docstrings are the LLM's only specification, as are the mode prompts under
  `src/serena/resources/config/modes/`.
- Format and lint **only the touched files**: `ruff check --fix <paths>`, then `ruff format <paths>`.
  `poe format` rewrites all of `src scripts test`, dragging unrelated upstream files into the diff.
- Run `PATH="$PWD/.venv/bin:$PATH" poe type-check` and targeted `pytest` runs; the full suite is
  unnecessary for a local change and pulls in language servers.
- Prefer backend-independent tests: `test/serena/` mirrors `src/serena/`, and tests that need a
  language server are marked and **skip** when that server is unavailable, so a green local run does
  not prove an LSP path works. A change testable without an LSP should be tested without one (e.g.
  `test/serena/repl/api/test_edit_api.py`, `test/serena/test_code_editor_symbol_edits.py` stub the
  editor or the retriever and drive the real code). When stubbing an abstract base such as
  `CodeEditor`, `ty`'s `invalid-method-override` requires the stub to repeat the base parameter
  names exactly and to implement every abstract method.
- Re-run the install command from "Build and install from source", since the tests exercise the
  source tree but clients load the installed copy.
- For a change that needs a real language server, boot an agent against a throwaway project outside
  this tree: `SerenaAgent(project=<path>, serena_config=...)`, then `agent.execute_task(lambda: None)`
  to start the server (activation alone does not). An auto-generated `.serena/project.yml` starts with
  `language_servers: []`, so it needs the language (`[cpp]`) and a `compile_flags.txt` or compilation
  database before anything resolves. Text-based tests cannot stand in for this; the symbol ranges
  and insert positions only appear with a server running. Requests time out after
  `DEFAULT_LS_REQUEST_TIMEOUT` (300 s) and that value is only settable in code, so a probe of a
  suspected hang has to force a shorter one (e.g. wrapping
  `SolidLanguageServer.set_request_timeout`) or it blocks for five minutes per call.
- Commit only the paths touched, by name, and delete the corresponding `TODOS.md` entry — the file
  holds candidate work only, so a landed item leaves it.

## Constraints and known traps

- `poe` executes its tasks with the `simple` executor, so the venv must be on `PATH`:
  `PATH="$PWD/.venv/bin:$PATH" poe type-check`. Otherwise `poe <task>` does not run the task (it
  prints its help screen, or fails with "executable 'ty' could not be found").
- `AGENTS.md` is **upstream-tracked**. This fork's version intentionally diverges; expect
  conflicts on `git pull upstream main` and resolve by keeping the local version. `CLAUDE.md` is
  a one-line `@AGENTS.md` include and needs no change.
- Upstream docs can lag the installed client versions. `docs/02-usage/030_clients.md` describes
  ZCode using a `mcpServers`/HTTP shape, while current ZCode builds read `mcp.servers` with
  stdio fields; verify a client's real config schema before editing its file, and prefer the
  client's own CLI where one exists (e.g. `opencode mcp add`, `pi mcp add`).
- `serena setup` covers only a few clients (`claude-code`, `codebuddy`, `codex`, `grok`); most
  integrations are manual. `docs/02-usage/030_clients.md` has a duplicated `## Copilot CLI`
  heading — an upstream doc defect, not something to mimic.
- Community advice about Serena's token cost is largely about the pre-v2 per-operation tool
  interface. Measure against this build before acting on it: under the REPL interface the fixed
  tool-schema cost is already minimal, so the remaining levers are result-size caps and
  per-session prompt content.
- Configuration keys from third-party write-ups are often stale. Verify a key exists in
  `src/serena/config/serena_config.py` and `src/serena/resources/serena_config.template.yml`
  before "fixing" anything in `serena_config.yml`; a wrong key silently does nothing.
- For C/C++, clangd needs an up-to-date `compile_commands.json` (or `compile_flags.txt`).
  Without it Serena degrades to text/regex search and burns far more tokens in retries. The
  personal C/C++ projects already provide one; generating it is a per-project build concern,
  not a Serena setting.
- Whereas `.serena/project.yml` declares the project's language servers: it currently lists
  `python` and `cpp` for this repository (upstream ships `typescript`).

## Preferences recorded from customization sessions

- Prefer measured numbers over plausible-sounding claims; state when a figure is an estimate and
  correct it when measurement disagrees.
- Do not add machinery (extensions, proxies, daemons, hooks) that the existing configuration can
  express. Fewer moving parts wins.
- Keep configuration in the owning tool's own file — client registrations in the client's config,
  policy in Serena's configuration — rather than in per-project documentation.
- Keep the git history clean and the customization branch linear on top of upstream.
- Verify a captured session's state before acting on a summary of it, especially where an AI
  summary, a doc page, and the installed version disagree.
