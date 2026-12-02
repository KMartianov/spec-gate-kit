/**
 * Test harness for plugins/spec-gate.ts.
 *
 * Run FROM THE REPO ROOT (the file is cwd-independent):
 *
 *     node --test config/plugins/__tests__/spec-gate.test.ts
 *
 * and equally from `config/`:
 *
 *     cd config && node --test plugins/__tests__/spec-gate.test.ts
 *
 * Every path (the plugin module, the `spec-approve` CLI, the shared vector
 * file) is resolved from THIS file (`fileURLToPath(import.meta.url)`), never
 * from `process.cwd()`.
 *
 * Isolation (MANDATORY): the plugin reads `os.homedir()` at module load, so
 * `HOME` and `XDG_DATA_HOME` are redirected to a temp dir BEFORE the plugin is
 * dynamically `import()`ed; `spec-approve` additionally gets an explicit
 * `--approvals-dir` under that temp HOME. The harness therefore never creates a
 * record in the real `~/.local/share/opencode/approvals/**`; the explicit guard
 * test at the end snapshots the real store before/after and fails on any drift.
 *
 * Hermeticity (B1): `OPENCODE_SPEC_GATE_AUDIT_FILE` is *pinned* to a fixture
 * path before the import instead of being inherited from the outer environment.
 * Without the pin a hostile/leaked value would silently relocate the whole
 * suite's journal (and break test 25); child processes delete the variable so
 * their default HOME-derived journal is exercised instead.
 *
 * Fixtures live under `$TMPDIR` via `mkdtempSync` and NEVER under
 * `/tmp/opencode/**` (that prefix is exempt in the gate, so block tests there
 * would be meaningless).
 */

import test, { after } from "node:test"
import assert from "node:assert/strict"
import { execFileSync, spawnSync } from "node:child_process"
import { createHash } from "node:crypto"
import {
  appendFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  realpathSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs"
import { homedir, tmpdir } from "node:os"
import path from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"

// --- cwd-independent locations ---------------------------------------------

const HERE = path.dirname(fileURLToPath(import.meta.url))
const PLUGIN = path.resolve(HERE, "..", "spec-gate.ts")
const REPO_ROOT = path.resolve(HERE, "..", "..", "..")
const CLI = path.join(REPO_ROOT, "config", "bin", "spec-approve")
const VECTORS_FILE = path.join(REPO_ROOT, "config", "tools", "gov", "scope_vectors.json")
const AUDIT_VECTORS_FILE = path.join(REPO_ROOT, "config", "tools", "gov", "audit_vectors.json")

// --- real approvals dir snapshot (captured BEFORE the HOME redirect) -------

function snapshotTree(dir: string): string[] {
  if (!existsSync(dir)) return []
  const out: string[] = []
  const walk = (current: string, rel: string): void => {
    for (const entry of readdirSync(current, { withFileTypes: true })) {
      const entryRel = rel ? `${rel}/${entry.name}` : entry.name
      out.push(entry.isDirectory() ? `${entryRel}/` : entryRel)
      if (entry.isDirectory()) walk(path.join(current, entry.name), entryRel)
    }
  }
  walk(dir, "")
  return out.sort()
}

const REAL_HOME = homedir()
const REAL_APPROVALS_DIR = path.join(REAL_HOME, ".local", "share", "opencode", "approvals")
const REAL_APPROVALS_BEFORE = snapshotTree(REAL_APPROVALS_DIR)
const REAL_AUDIT_DIR = path.join(REAL_HOME, ".local", "share", "opencode", "audit")
const REAL_AUDIT_BEFORE = snapshotTree(REAL_AUDIT_DIR)

// --- temp HOME + projects, then dynamic import of the plugin ---------------

const BASE = mkdtempSync(path.join(tmpdir(), "spec-gate-tests-"))
const FAKE_HOME = path.join(BASE, "home")
const PROJECTS = path.join(BASE, "projects")
const APPROVALS_DIR = path.join(FAKE_HOME, ".local", "share", "opencode", "approvals")
mkdirSync(FAKE_HOME, { recursive: true })
mkdirSync(PROJECTS, { recursive: true })

// The plugin computes HOME / APPROVALS_DIR / AUDIT_DIR at import time, so the
// environment must be redirected *before* the dynamic import below.
process.env.HOME = FAKE_HOME
process.env.XDG_DATA_HOME = path.join(FAKE_HOME, ".local", "share")

// B1: pin the journal override deterministically. Never inherit an external
// `OPENCODE_SPEC_GATE_AUDIT_FILE`; the fixture path lives under FAKE_HOME so
// test 25's "not the real journal" guard keeps its meaning.
const FAKE_AUDIT_FILE = path.join(FAKE_HOME, ".local", "share", "opencode", "audit", "spec-gate.jsonl")
process.env.OPENCODE_SPEC_GATE_AUDIT_FILE = FAKE_AUDIT_FILE

const mod = await import(pathToFileURL(PLUGIN).href)
const specGate = mod.default as { setup: (ctx: unknown) => Promise<unknown> }
const SpecGate = mod.SpecGate as (ctx: unknown) => Promise<Record<string, unknown>>
const __test = mod.__test as Record<string, any>

const AUDIT_FILE = __test.AUDIT_FILE as string
const APPROVER = __test.APPROVER as string

// The pin must actually take effect (guards against a typo / path drift).
assert.equal(
  path.resolve(AUDIT_FILE),
  path.resolve(FAKE_AUDIT_FILE),
  "harness must pin AUDIT_FILE to the fixture path, not inherit the outer environment",
)

// --- fresh-process child (boot canary / legacy marker) ----------------------
//
// Boot is exactly-once-per-process, so the only honest way to exercise it under
// a temporarily set `OPENCODE_SPEC_GATE=off` (and the `chain-start` marker on a
// legacy journal) is a fresh `node` process whose `HOME` is its own temp dir.

const CHILD_SCRIPT = path.join(BASE, "audit-child.mjs")
writeFileSync(
  CHILD_SCRIPT,
  [
    'import { pathToFileURL } from "node:url"',
    "const mod = await import(pathToFileURL(process.env.CHILD_PLUGIN).href)",
    "const hooks = await mod.SpecGate({ directory: process.env.CHILD_DIR })",
    'const before = hooks["tool.execute.before"]',
    "await before(",
    '  { tool: "edit", sessionID: "ses_child", callID: "call_child" },',
    "  { args: { filePath: process.env.CHILD_TARGET } },",
    ")",
    'process.stdout.write("CHILD_OK\\n")',
    "",
  ].join("\n"),
  "utf8",
)

/** Child env with its own isolated HOME and no inherited test overrides. */
function childEnv(home: string, extra: Record<string, string> = {}): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    HOME: home,
    XDG_DATA_HOME: path.join(home, ".local", "share"),
    CHILD_PLUGIN: PLUGIN,
  }
  delete env.OPENCODE_SPEC_GATE
  delete env.OPENCODE_SPEC_GATE_AUDIT_FILE
  return { ...env, ...extra }
}

function runChild(env: NodeJS.ProcessEnv, script: string = CHILD_SCRIPT): string {
  const res = spawnSync(process.execPath, [script], { env, encoding: "utf8" })
  assert.equal(res.status, 0, `child failed (status ${res.status}):\n${res.stdout}\n${res.stderr}`)
  return res.stdout
}

// --- fault-injection child (B2/B3: retry after a failed audit write) --------
//
// `CHILD_BLOCKER` starts life as a *regular file* sitting on the journal's
// parent path, so `mkdirSync(dirname(AUDIT_FILE), { recursive: true })` fails
// (ENOTDIR). The child fires one gated (blocked) call, then replaces the file
// with a real directory and fires again: the second write succeeds. A correct
// implementation must (a) retry the boot canary it could not write and (b) not
// consume a `seq` for the failed record.

const FAULT_SCRIPT = path.join(BASE, "audit-fault-child.mjs")
writeFileSync(
  FAULT_SCRIPT,
  [
    'import { mkdirSync, rmSync } from "node:fs"',
    'import { pathToFileURL } from "node:url"',
    "const mod = await import(pathToFileURL(process.env.CHILD_PLUGIN).href)",
    "const hooks = await mod.SpecGate({ directory: process.env.CHILD_DIR })",
    'const before = hooks["tool.execute.before"]',
    "const fire = async () => {",
    "  try {",
    '    await before(',
    '      { tool: "edit", sessionID: "ses_fault", callID: "call_fault" },',
    "      { args: { filePath: process.env.CHILD_TARGET } },",
    "    )",
    "  } catch {",
    "    /* the gate blocks the gated write; the audit attempt is what matters */",
    "  }",
    "}",
    "await fire()",
    'rmSync(process.env.CHILD_BLOCKER, { recursive: true, force: true })',
    'mkdirSync(process.env.CHILD_BLOCKER, { recursive: true })',
    "await fire()",
    'process.stdout.write("FAULT_OK\\n")',
    "",
  ].join("\n"),
  "utf8",
)

// --- symlinked trust-anchor child (C1: both spellings of an anchor root) ----
//
// The plugin resolves CONFIG_DIR / APPROVALS_DIR / AUDIT_DIR once at import
// time. This child gets a HOME whose `.config/opencode` and `.local/share/
// opencode` are symlinks to separate real trees, fires one writer tool per
// target, and reports the verdict for each — so the canonical spelling of the
// anchors (the link target) must be refused exactly like the literal one.

const ANCHOR_SCRIPT = path.join(BASE, "anchor-child.mjs")
writeFileSync(
  ANCHOR_SCRIPT,
  [
    'import { pathToFileURL } from "node:url"',
    "const mod = await import(pathToFileURL(process.env.CHILD_PLUGIN).href)",
    "const hooks = await mod.SpecGate({ directory: process.env.CHILD_DIR })",
    'const before = hooks["tool.execute.before"]',
    "const results = []",
    "for (const target of JSON.parse(process.env.CHILD_TARGETS)) {",
    "  let message = null",
    "  try {",
    "    await before(",
    '      { tool: "write", sessionID: "ses_anchor", callID: "call_anchor" },',
    "      { args: { filePath: target } },",
    "    )",
    "  } catch (err) {",
    "    message = err.message",
    "  }",
    "  results.push({ target, message })",
    "}",
    "process.stdout.write(JSON.stringify(results))",
    "",
  ].join("\n"),
  "utf8",
)

// --- fixtures ---------------------------------------------------------------

function fixtureSpec(): string {
  return [
    "# Task",
    "",
    "- **Статус спецификации:** `draft`",
    "",
    "Original spec body.",
    "",
    "```scope",
    JSON.stringify({ allow: ["src/**"], deny: ["src/secret/**"] }),
    "```",
    "",
    "```dod",
    JSON.stringify({ checks: [{ id: "noop", cmd: "true" }] }),
    "```",
    "",
  ].join("\n")
}

function makeProject(name: string, withSpec: boolean): string {
  const root = path.join(PROJECTS, name)
  mkdirSync(path.join(root, "src"), { recursive: true })
  if (withSpec) {
    mkdirSync(path.join(root, ".slim", "spec"), { recursive: true })
    writeFileSync(path.join(root, ".slim", "spec", "task.md"), fixtureSpec(), "utf8")
  }
  return root
}

/** Spec text with an explicit mandate (used by the gate-control tests). */
function scopedSpec(allow: string[], deny: string[] = []): string {
  return [
    "# Task",
    "",
    "- **Статус спецификации:** `draft`",
    "",
    "Scoped spec body.",
    "",
    "```scope",
    JSON.stringify({ allow, deny }),
    "```",
    "",
    "```dod",
    JSON.stringify({ checks: [{ id: "noop", cmd: "true" }] }),
    "```",
    "",
  ].join("\n")
}

function makeScopedProject(name: string, allow: string[], deny: string[] = []): string {
  const root = makeProject(name, false)
  mkdirSync(path.join(root, ".slim", "spec"), { recursive: true })
  writeFileSync(path.join(root, ".slim", "spec", "task.md"), scopedSpec(allow, deny), "utf8")
  return root
}

/** Approve one spec against the ISOLATED store and parse the CLI's current output. */
function approve(root: string): { spec: string; sha256: string; gate: string } {
  const spec = path.join(root, ".slim", "spec", "task.md")
  // `spec-approve` refuses a non-TTY invocation as human-only; the CLI's
  // documented test hook is exactly this variable (a real terminal remains the
  // guard for an agent shelling out).
  const out = execFileSync(CLI, [spec, "--approvals-dir", APPROVALS_DIR], {
    encoding: "utf8",
    env: { ...process.env, SPEC_GATE_TEST_NONINTERACTIVE: "1" },
  })
  const approved = /^approved (.+) \(sha256 ([0-9a-f]+)\)\s*$/m.exec(out)
  const unchanged = /^already approved, unchanged \(sha256 ([0-9a-f]+)\)\s*$/m.exec(out)
  assert.ok(approved || unchanged, `unexpected spec-approve output:\n${out}`)
  const gate = /^gate: allow via (\S+)/m.exec(out)
  assert.ok(gate, `missing 'gate: allow via <slug>' line in output:\n${out}`)
  const digest = (approved ?? unchanged)![2]
  assert.match(digest, /^[0-9a-f]+$/, "sha256 digest must be hex")
  return { spec, sha256: digest, gate: gate![1] }
}

const P = {
  noGate: makeProject("nogate", false),
  gated: makeProject("gated", true),
  approved: makeProject("approved", true),
  mandate: makeProject("mandate", true),
  serena: makeProject("serena", true),
  offMarker: makeProject("off-marker", true),
  offEnv: makeProject("off-env", true),
  patch: makeProject("patch", true),
  audit: makeProject("audit", true),
  invalidate: makeProject("invalidate", true),
}

async function beforeFor(directory: string) {
  const hooks = await SpecGate({ directory })
  return hooks["tool.execute.before"] as (input: unknown, output: unknown) => Promise<void>
}

function call(tool: string, args: unknown) {
  return { tool, sessionID: "ses_test", callID: "call_test" }
}

async function expectAllowed(directory: string, tool: string, args: unknown): Promise<void> {
  const hook = await beforeFor(directory)
  await hook(call(tool, args), { args })
}

async function expectBlocked(directory: string, tool: string, args: unknown): Promise<string> {
  const hook = await beforeFor(directory)
  try {
    await hook(call(tool, args), { args })
  } catch (err) {
    return (err as Error).message
  }
  throw new Error("expected the spec gate to block, but the call was allowed")
}

function auditLines(): string[] {
  try {
    return readFileSync(AUDIT_FILE, "utf8").split("\n").filter((l) => l.length > 0)
  } catch {
    return []
  }
}

after(() => {
  // The whole sandbox (temp HOME + approvals + projects) lives under BASE.
  rmSync(BASE, { recursive: true, force: true })
})

// --- 1 ---------------------------------------------------------------------
test("1. read-only tool (read) in a gated project, no approval -> allowed", async () => {
  await expectAllowed(P.gated, "read", { filePath: path.join(P.gated, "src", "a.ts") })
})

// --- 2 ---------------------------------------------------------------------
test("2. unknown tool with a path in a gated project, no approval -> BLOCKED", async () => {
  const msg = await expectBlocked(P.gated, "frobnicate", { path: path.join(P.gated, "src", "a.ts") })
  assert.match(msg, /\[SPEC-GATE BLOCKED\]/)
  assert.ok(msg.includes(APPROVER), "message names the absolute approver command")
  assert.ok(msg.includes(path.join(P.gated, ".slim", "spec")), "message names the spec directory")
})

// --- 3 ---------------------------------------------------------------------
test("3. unknown tool with a path in a gated project, after approval -> allowed", async () => {
  approve(P.approved)
  await expectAllowed(P.approved, "frobnicate", { path: path.join(P.approved, "src", "a.py") })
})

// --- 4 ---------------------------------------------------------------------
test("4. serena-shaped relative_path on an unknown tool, no approval -> BLOCKED", async () => {
  const msg = await expectBlocked(P.gated, "serena_write_like", { relative_path: "src/a.py" })
  assert.match(msg, /\[SPEC-GATE BLOCKED\]/)
})

// --- 5 ---------------------------------------------------------------------
test("5. writer-by-name (replace_content) with unparseable args -> BLOCKED (fail-closed)", async () => {
  const msg = await expectBlocked(P.noGate, "replace_content", { old_str: "x", new_str: "y" })
  assert.match(msg, /\[SPEC-GATE BLOCKED\]/)
  assert.match(msg, /could not parse/)
})

// --- 6 ---------------------------------------------------------------------
test("6. non-writer unknown tool with NO path arg -> allowed", async () => {
  await expectAllowed(P.noGate, "bash", { command: "ls" })
})

// --- 7 ---------------------------------------------------------------------
test("7. exempt path under CONFIG_DIR -> allowed", async () => {
  const target = path.join(FAKE_HOME, ".config", "opencode", "foo.ts")
  await expectAllowed("/", "edit", { filePath: target })
})

// --- 8 ---------------------------------------------------------------------
test("8. target under <root>/.serena/ -> allowed", async () => {
  const target = path.join(P.serena, ".serena", "memories", "x.md")
  await expectAllowed(P.serena, "edit", { filePath: target })
})

// --- 9 ---------------------------------------------------------------------
test("9. target in a gated project with <root>/.slim/GATE-OFF -> allowed", async () => {
  writeFileSync(path.join(P.offMarker, ".slim", "GATE-OFF"), "")
  await expectAllowed(P.offMarker, "edit", { filePath: path.join(P.offMarker, "src", "a.ts") })
})

// --- 10 --------------------------------------------------------------------
test("10. OPENCODE_SPEC_GATE=off -> allowed even for a gated write, no approval", async () => {
  const prev = process.env.OPENCODE_SPEC_GATE
  process.env.OPENCODE_SPEC_GATE = "off"
  try {
    await expectAllowed(P.offEnv, "edit", { filePath: path.join(P.offEnv, "src", "a.ts") })
  } finally {
    if (prev === undefined) delete process.env.OPENCODE_SPEC_GATE
    else process.env.OPENCODE_SPEC_GATE = prev
  }
})

// --- 11 --------------------------------------------------------------------
test("11. target outside any gated project -> allowed", async () => {
  await expectAllowed(P.noGate, "edit", { filePath: path.join(P.noGate, "src", "a.ts") })
})

// --- 12 --------------------------------------------------------------------
test("12. audit JSONL gets a decision:allowed line for a successful gated write", async () => {
  approve(P.audit)
  const before = auditLines().length
  const target = path.join(P.audit, "src", "audited.py")
  await expectAllowed(P.audit, "write", { filePath: target })
  const lines = auditLines()
  assert.ok(lines.length > before, `expected AUDIT_FILE to grow (${before} -> ${lines.length})`)
  const last = JSON.parse(lines[lines.length - 1])
  assert.equal(last.decision, "allowed")
  assert.equal(last.tool, "write")
  assert.equal(last.root, realpathSync(P.audit))
  assert.ok(last.targets.includes(__test.canonicalize(target, P.audit)))
  assert.equal(typeof last.ts, "string")
  assert.ok(existsSync(AUDIT_FILE))
})

// --- 13 --------------------------------------------------------------------
test("13. patch tool with zero parseable paths -> BLOCKED (fail-closed)", async () => {
  const msg = await expectBlocked(P.patch, "apply_patch", { patchText: "this is not a patch" })
  assert.match(msg, /\[SPEC-GATE BLOCKED\]/)
  assert.match(msg, /could not parse/)
})

// --- extras ----------------------------------------------------------------

test("14. v2 setup registers both execute.before and execute.after", async () => {
  const calls: string[] = []
  const ctx = {
    tool: {
      hook: async (name: string, _handler: unknown) => {
        calls.push(name)
      },
    },
    directory: "/",
  }
  await specGate.setup(ctx)
  assert.deepEqual(calls, ["execute.before", "execute.after"])
})

test("15. relative and ~ paths canonicalize correctly", () => {
  const root = P.noGate
  const real = realpathSync(root)
  assert.equal(__test.canonicalize("src/../src/a.ts", root), path.join(real, "src", "a.ts"))
  assert.equal(__test.canonicalize("./b.ts", root), path.join(real, "b.ts"))
  assert.equal(__test.canonicalize("a/b/../../c", root), path.join(real, "c"))
  assert.equal(__test.canonicalize("~/ml_base/x.ts", root), path.join(FAKE_HOME, "ml_base", "x.ts"))
  assert.equal(__test.isExempt(path.join("/tmp/opencode", "x.ts")), true)
  assert.equal(__test.isExempt(path.join(FAKE_HOME, ".config", "opencode", "x.ts")), true)
  assert.equal(__test.isExempt(path.join(FAKE_HOME, ".local", "share", "opencode", "audit", "x.jsonl")), true)
  assert.equal(__test.isExempt(path.join(FAKE_HOME, "ml_base", "x.ts")), false)
})

test("16. writer-by-name heuristic is case-insensitive and broad", () => {
  for (const t of ["write", "replace_content", "replace_in_files", "replace_symbol_body", "insert_before_symbol", "insert_after_symbol", "rename_symbol", "safe_delete_symbol", "multiedit", "apply_patch", "move_file"]) {
    assert.equal(__test.isWriterByName(t), true, `${t} should look like a writer`)
  }
  for (const t of ["bash", "read", "grep", "frobnicate", "list_directory"]) {
    assert.equal(__test.isWriterByName(t), false, `${t} should not look like a writer`)
  }
})

test("17. editing the spec invalidates an approval", async () => {
  approve(P.invalidate)
  await expectAllowed(P.invalidate, "edit", { filePath: path.join(P.invalidate, "src", "a.ts") })
  appendFileSync(path.join(P.invalidate, ".slim", "spec", "task.md"), "\nAdded after approval.\n")
  const msg = await expectBlocked(P.invalidate, "edit", { filePath: path.join(P.invalidate, "src", "a.ts") })
  assert.match(msg, /\[SPEC-GATE BLOCKED\]/)
})

// --- mandate path (§3.4.3) --------------------------------------------------

test("18. scope mandate: allow inside / no-mandate outside / deny wins over allow", async () => {
  approve(P.mandate)

  // inside `allow` -> permitted
  await expectAllowed(P.mandate, "edit", { filePath: path.join(P.mandate, "src", "ok.ts") })

  // outside `allow` -> BLOCKED with reason `no-mandate`
  const outside = await expectBlocked(P.mandate, "edit", { filePath: path.join(P.mandate, "test", "x.ts") })
  assert.match(outside, /\[SPEC-GATE BLOCKED\]/)
  assert.ok(outside.includes("no-mandate"), `expected reason no-mandate, got:\n${outside}`)

  // deny-matched even though `allow` covers it -> BLOCKED with the deny reason
  const denied = await expectBlocked(P.mandate, "edit", { filePath: path.join(P.mandate, "src", "secret", "x.ts") })
  assert.match(denied, /\[SPEC-GATE BLOCKED\]/)
  assert.ok(denied.includes("deny:src/secret/**"), `expected a deny reason, got:\n${denied}`)
})

// --- shared parity vectors (§3.1, §3.4.6) -----------------------------------

test("19. scope vectors parity: every pattern_case and scope_case matches TS", () => {
  const vectors = JSON.parse(readFileSync(VECTORS_FILE, "utf8"))
  assert.equal(vectors.version, 1)
  assert.ok(Array.isArray(vectors.pattern_cases) && vectors.pattern_cases.length > 0)
  assert.ok(Array.isArray(vectors.scope_cases) && vectors.scope_cases.length > 0)

  const ids = new Set<string>()
  for (const c of vectors.pattern_cases) {
    assert.ok(!ids.has(c.id), `duplicate vector id: ${c.id}`)
    ids.add(c.id)
    assert.equal(__test.globMatch(c.rel, c.pattern), c.match, `pattern_case ${c.id}`)
  }
  for (const c of vectors.scope_cases) {
    assert.ok(!ids.has(c.id), `duplicate vector id: ${c.id}`)
    ids.add(c.id)
    assert.equal(
      __test.scopeAllows({ allow: c.allow, deny: c.deny }, c.rel),
      c.allowed,
      `scope_case ${c.id}`,
    )
  }

  // The defect-17 vector must be present and must reject the trailing newline.
  const anchor = vectors.pattern_cases.find((c: { id: string }) => c.id === "anchoring-trailing-newline-rejected")
  assert.ok(anchor, "vector anchoring-trailing-newline-rejected must exist")
  assert.equal(anchor.rel, "src/app.ts\n")
  assert.equal(anchor.pattern, "src/*.ts")
  assert.equal(anchor.match, false)
  assert.equal(__test.globMatch(anchor.rel, anchor.pattern), false)
  assert.equal(__test.globMatch("src/app.ts", "src/*.ts"), true)
})

// --- isolation guard (§3.4.4) ----------------------------------------------

test("20. approval-store isolation guard: the real approvals dir was not touched", () => {
  const afterRun = snapshotTree(REAL_APPROVALS_DIR)
  assert.deepEqual(afterRun, REAL_APPROVALS_BEFORE, "the real approvals store changed during this run")

  // Non-vacuous: the harness *did* write approvals, but only under the redirected store.
  const isolated = snapshotTree(APPROVALS_DIR)
  assert.ok(isolated.some((name) => name.endsWith(".json")), "expected at least one isolated approval record")
  assert.notEqual(path.resolve(APPROVALS_DIR), path.resolve(REAL_APPROVALS_DIR))
})

// --- audit chain (§3.9) -----------------------------------------------------

test("21. every audit record carries the chain fields; the single-process chain is linear from GENESIS", () => {
  const lines = auditLines()
  assert.ok(lines.length >= 2, `expected the isolated journal to have records, got ${lines.length}`)
  const records = lines.map((line) => JSON.parse(line))

  const markerIndex = records.findIndex((r) => typeof r.entry_hash === "string" && r.entry_hash.length > 0)
  assert.ok(markerIndex >= 0, "expected a chain root (GENESIS marker) in the isolated journal")

  // Every chained record has the additive fields and replays to its entry_hash.
  let expectedPrev = "GENESIS"
  for (let i = markerIndex; i < records.length; i++) {
    const r = records[i]
    assert.equal(r.prev_hash, expectedPrev, `record ${i}: prev_hash must extend the previous entry_hash`)
    assert.match(r.entry_hash, /^[0-9a-f]{64}$/, `record ${i}: entry_hash must be 64 hex`)
    assert.equal(r.pid, process.pid, `record ${i}: pid is this process`)
    assert.equal(typeof r.seq, "number", `record ${i}: seq is a number`)
    assert.match(r.plugin, /^[0-9a-f]{16}$/, `record ${i}: plugin is 16 hex`)
    assert.equal(__test.entryHash(r.prev_hash, r), r.entry_hash, `record ${i}: entry_hash must replay`)
    expectedPrev = r.entry_hash
  }

  // Legacy lines (if any) must precede the marker and must never carry chain fields.
  for (let i = 0; i < markerIndex; i++) {
    assert.equal(records[i].entry_hash, undefined, `legacy record ${i} must not carry entry_hash`)
  }

  // Exactly one boot record per process, chaining on ordinary terms.
  const boots = records.filter((r) => typeof r.reason === "string" && r.reason.startsWith("audit:boot"))
  assert.equal(boots.length, 1, "boot must be written exactly once per process")
  assert.match(boots[0].reason, /^audit:boot kill=(on|off) plugin=[0-9a-f]{16} pid=\d+$/)
  assert.equal(boots[0].seq, 0)
  assert.deepEqual(boots[0].targets, [])
  assert.equal(boots[0].decision, "allowed")
})

test("22. canonicalization vectors parity: all canon_cases and chain_cases match TS byte-for-byte", () => {
  const vectors = JSON.parse(readFileSync(AUDIT_VECTORS_FILE, "utf8"))
  assert.equal(vectors.version, 1)
  assert.ok(Array.isArray(vectors.canon_cases) && vectors.canon_cases.length > 0)
  assert.ok(Array.isArray(vectors.chain_cases) && vectors.chain_cases.length > 0)

  const ids = new Set<string>()
  for (const c of vectors.canon_cases) {
    assert.ok(!ids.has(c.id), `duplicate vector id: ${c.id}`)
    ids.add(c.id)
    const got = __test.canon(c.entry)
    assert.equal(got, c.canon, `canon_case ${c.id}`)
    assert.equal(Buffer.byteLength(got, "utf8"), Buffer.byteLength(c.canon, "utf8"), `canon_case ${c.id}: byte length`)
  }
  for (const c of vectors.chain_cases) {
    assert.ok(!ids.has(c.id), `duplicate vector id: ${c.id}`)
    ids.add(c.id)
    assert.match(c.entry_hash, /^[0-9a-f]{64}$/)
    assert.equal(__test.entryHash(c.prev, c.entry), c.entry_hash, `chain_case ${c.id}`)
  }

  // Required pins: a Cyrillic raw-UTF-8 case and an ordered multi-target case.
  const cyrillic = vectors.canon_cases.find((c: { id: string }) => c.id === "cyrillic-utf8-raw")
  assert.ok(cyrillic, "the cyrillic-utf8-raw case must exist")
  assert.ok(cyrillic.canon.includes("Кириллица"), "Cyrillic must be pinned raw, not \\uXXXX")
  const multi = vectors.canon_cases.find((c: { entry: { targets?: unknown[] } }) => (c.entry.targets ?? []).length >= 2)
  assert.ok(multi, "an ordered multi-target case must exist")
})

test("23. boot canary is written exactly once even when OPENCODE_SPEC_GATE=off (fresh process)", () => {
  const home = mkdtempSync(path.join(tmpdir(), "spec-gate-bootoff-"))
  const proj = path.join(home, "proj")
  mkdirSync(path.join(proj, "src"), { recursive: true })
  const journal = path.join(home, ".local", "share", "opencode", "audit", "spec-gate.jsonl")
  try {
    runChild(
      childEnv(home, {
        CHILD_DIR: proj,
        CHILD_TARGET: path.join(proj, "src", "a.ts"),
        OPENCODE_SPEC_GATE: "off",
      }),
    )
    const records = readFileSync(journal, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l))
    const boots = records.filter((r) => r.reason.startsWith("audit:boot"))
    assert.equal(boots.length, 1, "boot must be written exactly once under the kill switch")
    assert.match(boots[0].reason, /^audit:boot kill=on plugin=[0-9a-f]{16} pid=\d+$/)
    assert.equal(boots[0].seq, 0)
    // Off suppresses verdicts: the journal is just the marker + boot canary.
    assert.equal(records.length, 2, "kill switch must not emit decision records")
  } finally {
    rmSync(home, { recursive: true, force: true })
  }
})

test("24. legacy preamble is never rewritten; chain-start marker anchors it (fresh process)", () => {
  const home = mkdtempSync(path.join(tmpdir(), "spec-gate-legacy-"))
  const proj = path.join(home, "proj")
  mkdirSync(path.join(proj, "src"), { recursive: true })
  const auditDir = path.join(home, ".local", "share", "opencode", "audit")
  mkdirSync(auditDir, { recursive: true })
  const journal = path.join(auditDir, "spec-gate.jsonl")

  const legacy = [
    { ts: "2026-09-30T23:59:58Z", sessionID: "ses_legacy", tool: "edit", targets: ["old/a.py"], root: "/old", decision: "allowed", reason: "allowed-via:old", spec: null },
    { ts: "2026-09-30T23:59:59Z", sessionID: "ses_legacy", tool: "write", targets: ["old/b.py"], root: "/old", decision: "blocked", reason: "deny:docs/**", spec: null },
  ]
  const legacyBytes = Buffer.from(legacy.map((l) => JSON.stringify(l)).join("\n") + "\n", "utf8")
  writeFileSync(journal, legacyBytes)
  try {
    runChild(childEnv(home, { CHILD_DIR: proj, CHILD_TARGET: path.join(proj, "src", "a.ts") }))

    const raw = readFileSync(journal)
    assert.ok(
      raw.subarray(0, legacyBytes.length).equals(legacyBytes),
      "legacy preamble bytes must be untouched",
    )

    const records = raw.toString("utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l))
    const marker = records.find((r) => typeof r.reason === "string" && r.reason.startsWith("audit:chain-start"))
    assert.ok(marker, "a chain-start marker must be appended after the legacy preamble")
    assert.equal(marker.prev_hash, "GENESIS")
    assert.equal(marker.seq, 0)
    assert.equal(marker.tool, "spec-gate")
    const tailSha = createHash("sha256").update(Buffer.from(JSON.stringify(legacy[legacy.length - 1]), "utf8")).digest("hex")
    assert.equal(
      marker.reason,
      `audit:chain-start legacy_lines=2 legacy_tail_ts=2026-09-30T23:59:59Z legacy_tail_sha256=${tailSha}`,
    )
    assert.equal(typeof marker.entry_hash, "string")
    assert.equal(__test.entryHash(marker.prev_hash, marker), marker.entry_hash)

    // The boot canary chains from the marker on ordinary terms.
    const boot = records.find((r) => typeof r.reason === "string" && r.reason.startsWith("audit:boot"))
    assert.ok(boot, "boot canary must follow the marker")
    assert.equal(boot.prev_hash, marker.entry_hash)
  } finally {
    rmSync(home, { recursive: true, force: true })
  }
})

test("25. audit-journal isolation guard: the real journal was not touched", () => {
  assert.ok(AUDIT_FILE.startsWith(FAKE_HOME + path.sep), "AUDIT_FILE must live under the redirected temp HOME")
  assert.notEqual(
    path.resolve(AUDIT_FILE),
    path.resolve(path.join(REAL_AUDIT_DIR, "spec-gate.jsonl")),
    "AUDIT_FILE must not be the real live journal",
  )
  assert.deepEqual(
    snapshotTree(REAL_AUDIT_DIR),
    REAL_AUDIT_BEFORE,
    "the real audit directory changed during this run",
  )
})

// --- env override (B1) ------------------------------------------------------

test("26. OPENCODE_SPEC_GATE_AUDIT_FILE override redirects the journal (fresh process)", () => {
  const home = mkdtempSync(path.join(tmpdir(), "spec-gate-auditfile-"))
  const proj = path.join(home, "proj")
  mkdirSync(path.join(proj, "src"), { recursive: true })
  const override = path.join(home, "custom-audit", "pinned.jsonl")
  const defaultJournal = path.join(home, ".local", "share", "opencode", "audit", "spec-gate.jsonl")
  try {
    runChild(
      childEnv(home, {
        CHILD_DIR: proj,
        CHILD_TARGET: path.join(proj, "src", "a.ts"),
        OPENCODE_SPEC_GATE_AUDIT_FILE: override,
      }),
    )
    assert.ok(existsSync(override), "the override journal must be created")
    const records = readFileSync(override, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l))
    const boots = records.filter((r) => typeof r.reason === "string" && r.reason.startsWith("audit:boot"))
    assert.equal(boots.length, 1, "the boot canary must land in the override journal")
    assert.equal(boots[0].seq, 0)
    assert.equal(
      existsSync(defaultJournal),
      false,
      "the default HOME journal must not be created when the override is set",
    )
  } finally {
    rmSync(home, { recursive: true, force: true })
  }
})

// --- failed-write resilience (B2 + B3) --------------------------------------

test("27. a failed audit write is retryable: boot is not consumed and seq has no gap (fresh process)", () => {
  const home = mkdtempSync(path.join(tmpdir(), "spec-gate-fault-"))
  const proj = path.join(home, "proj")
  mkdirSync(path.join(proj, "src"), { recursive: true })
  mkdirSync(path.join(proj, ".slim", "spec"), { recursive: true })
  writeFileSync(path.join(proj, ".slim", "spec", "task.md"), fixtureSpec(), "utf8")
  const blocker = path.join(home, "blocker")
  writeFileSync(blocker, "not a directory\n", "utf8")
  const journal = path.join(blocker, "audit", "spec-gate.jsonl")
  try {
    runChild(
      childEnv(home, {
        CHILD_DIR: proj,
        CHILD_TARGET: path.join(proj, "src", "a.ts"),
        CHILD_BLOCKER: blocker,
        OPENCODE_SPEC_GATE_AUDIT_FILE: journal,
      }),
      FAULT_SCRIPT,
    )
    const records = readFileSync(journal, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l))
    const boots = records.filter((r) => typeof r.reason === "string" && r.reason.startsWith("audit:boot"))
    assert.equal(boots.length, 1, "the boot canary must be retried after a failed write and land exactly once")
    assert.equal(boots[0].seq, 0)
    const blocked = records.filter((r) => r.decision === "blocked")
    assert.equal(blocked.length, 1, "the second (successful) call must record exactly one blocked verdict")
    assert.equal(blocked[0].seq, 1, "the failed write must not consume a seq (chain must stay gap-free)")
  } finally {
    rmSync(home, { recursive: true, force: true })
  }
})

// --- drafts zone (§3.1 / §3.7) ----------------------------------------------
//
// `.slim/drafts/**` is always writable (no approval needed, no mandate
// granted); `docs/**` stays refused — including a drafts-looking path nested
// under docs and under an active `.slim/GATE-OFF`.

const draftsProject = makeProject("drafts", true)
const draftsGateOff = makeProject("drafts-gate-off", true)
writeFileSync(path.join(draftsGateOff, ".slim", "GATE-OFF"), "")

test("28. .slim/drafts/** is writable without approval and grants no mandate", async () => {
  const target = path.join(draftsProject, ".slim", "drafts", "notes.md")
  await expectAllowed(draftsProject, "edit", { filePath: target })

  // The drafts write is audited with its own reason, as an allowed gated decision.
  const last = JSON.parse(auditLines().at(-1)!)
  assert.equal(last.decision, "allowed")
  assert.equal(last.reason, "drafts-zone")

  // Drafting grants nothing: an unknown writer on code is still fail-closed
  // (no approval exists in this project).
  const msg = await expectBlocked(draftsProject, "frobnicate", { path: path.join(draftsProject, "src", "a.ts") })
  assert.match(msg, /\[SPEC-GATE BLOCKED\]/)
  assert.ok(msg.includes("no-approval"), `expected reason no-approval, got:\n${msg}`)
})

test("29. docs/** stays blocked: drafts never open it, not even with GATE-OFF", async () => {
  const viaDrafts = await expectBlocked(draftsProject, "write", { filePath: path.join(draftsProject, "docs", "reference", "x.md") })
  assert.match(viaDrafts, /docs-immutable/)

  // A drafts-looking segment under docs/ is still docs.
  const nested = await expectBlocked(draftsGateOff, "write", {
    filePath: path.join(draftsGateOff, "docs", ".slim", "drafts", "x.md"),
  })
  assert.match(nested, /docs-immutable/)
})

test("30. .slim/spec/** remains writable without approval (spec-dir)", async () => {
  await expectAllowed(draftsProject, "edit", { filePath: path.join(draftsProject, ".slim", "spec", "task.md") })
  const last = JSON.parse(auditLines().at(-1)!)
  assert.equal(last.reason, "spec-dir")
})

test("31. drafts detection is path-based, not name-based", () => {
  const root = draftsProject
  assert.equal(__test.DRAFTS_REL, path.join(".slim", "drafts"))
  assert.equal(__test.isDraftPath(root, path.join(root, ".slim", "drafts", "x.md")), true)
  assert.equal(__test.isDraftPath(root, path.join(root, ".slim", "drafts")), true)
  assert.equal(__test.isDraftPath(root, path.join(root, ".slim", "drafts-other", "x.md")), false)
  assert.equal(__test.isDraftPath(root, path.join(root, ".slim", "spec", "x.md")), false)
  // drafts is not a spec path and vice versa
  assert.equal(__test.isSpecPath(root, path.join(root, ".slim", "drafts", "x.md")), false)
})

// --- trust anchors (§3.1) ---------------------------------------------------
//
// Writer tools may never touch the gate's own trust anchors, even though those
// paths stay readable and non-anchor `~/.config/opencode` paths keep the old
// exemption.

test("32. tool writes to trust anchors are blocked; reads and non-anchors are not", async () => {
  const anchors = [
    path.join(FAKE_HOME, ".local", "share", "opencode", "approvals", "forged.json"),
    path.join(FAKE_HOME, ".config", "opencode", "plugins", "spec-gate.ts"),
    path.join(FAKE_HOME, ".config", "opencode", "bin", "spec-approve"),
    path.join(FAKE_HOME, ".config", "opencode", "command", "spec-approve.md"),
    path.join(FAKE_HOME, ".local", "share", "opencode", "audit", "spec-gate.jsonl"),
  ]

  for (const target of anchors) {
    for (const tool of ["write", "edit"]) {
      const msg = await expectBlocked("/", tool, { filePath: target })
      assert.match(msg, /\[SPEC-GATE BLOCKED\]/)
      assert.match(msg, /trust-anchor/)
      const last = JSON.parse(auditLines().at(-1)!)
      assert.equal(last.decision, "blocked")
      assert.equal(last.reason, "trust-anchor")
    }
    // Reading the same paths stays allowed (read-only allowlist, step 2).
    await expectAllowed("/", "read", { filePath: target })
  }

  // A non-anchor config path keeps the historical read/write exemption.
  await expectAllowed("/", "write", { filePath: path.join(FAKE_HOME, ".config", "opencode", "skills", "note.md") })
  // ...and `/tmp/opencode` is not a trust anchor either.
  await expectAllowed("/", "write", { filePath: path.join("/tmp/opencode", "scratch.md") })
})

// --- gate-control (§3.3) ----------------------------------------------------

test("33. .slim/GATE-OFF and ARCH.md are human-only even with allow: [\"**\"]", async () => {
  const root = makeScopedProject("gate-control", ["**"])
  approve(root)

  // The mandate covers everything, so the ordinary path is allowed.
  await expectAllowed(root, "write", { filePath: path.join(root, "src", "ok.ts") })

  const markerMsg = await expectBlocked(root, "write", { filePath: path.join(root, ".slim", "GATE-OFF") })
  assert.match(markerMsg, /gate-control/)
  const policyMsg = await expectBlocked(root, "write", { filePath: path.join(root, "ARCH.md") })
  assert.match(policyMsg, /gate-control/)
  assert.equal(JSON.parse(auditLines().at(-1)!).reason, "gate-control")

  // A marker created by a human (outside the tool loop) still opens the gate...
  writeFileSync(path.join(root, ".slim", "GATE-OFF"), "", "utf8")
  await expectAllowed(root, "write", { filePath: path.join(root, "src", "after-marker.ts") })
  assert.equal(JSON.parse(auditLines().at(-1)!).reason, "gate-off")

  // ...but it never opens docs and never unlocks the gate-control paths.
  assert.match(
    await expectBlocked(root, "write", { filePath: path.join(root, "docs", "guide.md") }),
    /docs-immutable/,
  )
  assert.match(
    await expectBlocked(root, "write", { filePath: path.join(root, ".slim", "GATE-OFF") }),
    /gate-control/,
  )
  assert.match(await expectBlocked(root, "write", { filePath: path.join(root, "ARCH.md") }), /gate-control/)
})

// --- logical + canonical paths (§3.2) ---------------------------------------

test("34. a symlink escaping the project root is blocked as path-escape", async () => {
  const root = makeProject("symlink-escape", true)
  const outside = path.join(BASE, "outside-escape")
  mkdirSync(outside, { recursive: true })
  symlinkSync(outside, path.join(root, "src", "escape"), "dir")

  const target = path.join(root, "src", "escape", "x.ts")
  const resolved = __test.resolveTarget(target, root)
  assert.equal(resolved.logical, target)
  assert.equal(resolved.canonical, path.join(outside, "x.ts"))

  const msg = await expectBlocked(root, "write", { filePath: target })
  assert.match(msg, /path-escape/)
  const last = JSON.parse(auditLines().at(-1)!)
  assert.equal(last.decision, "blocked")
  assert.equal(last.reason, "path-escape")
})

test("35. a docs symlink alias does not open docs", async () => {
  const root = makeProject("docs-alias", true)
  mkdirSync(path.join(root, "documentation"), { recursive: true })
  symlinkSync("documentation", path.join(root, "docs"), "dir")

  const msg = await expectBlocked(root, "write", { filePath: path.join(root, "docs", "guide.md") })
  assert.match(msg, /docs-immutable/)
})

test("36. .slim/drafts symlinked to docs and dangling .slim links fail closed", async () => {
  // The whole drafts zone is a symlink to docs.
  const alias = makeProject("drafts-to-docs", true)
  mkdirSync(path.join(alias, "docs"), { recursive: true })
  symlinkSync("../docs", path.join(alias, ".slim", "drafts"), "dir")
  assert.match(
    await expectBlocked(alias, "write", { filePath: path.join(alias, ".slim", "drafts", "x.md") }),
    /docs-immutable/,
  )

  // A single dangling draft link whose target would be created under docs.
  const danglingDocs = makeProject("dangling-docs", true)
  mkdirSync(path.join(danglingDocs, "docs"), { recursive: true })
  mkdirSync(path.join(danglingDocs, ".slim", "drafts"), { recursive: true })
  symlinkSync(
    path.join(danglingDocs, "docs", "new.md"),
    path.join(danglingDocs, ".slim", "drafts", "x.md"),
  )
  assert.match(
    await expectBlocked(danglingDocs, "write", { filePath: path.join(danglingDocs, ".slim", "drafts", "x.md") }),
    /docs-immutable/,
  )

  // A dangling link under .slim whose target is inside the root but outside
  // drafts has no verifiable real location: fail closed as path-escape.
  const danglingInside = makeProject("dangling-inside", true)
  mkdirSync(path.join(danglingInside, ".slim", "drafts"), { recursive: true })
  symlinkSync(
    path.join(danglingInside, "newdir", "file.md"),
    path.join(danglingInside, ".slim", "drafts", "y.md"),
  )
  const msg = await expectBlocked(danglingInside, "write", {
    filePath: path.join(danglingInside, ".slim", "drafts", "y.md"),
  })
  assert.match(msg, /path-escape/)
})

test("37. .slim/drafts traversal normalizes before any zone exemption", async () => {
  const root = makeScopedProject("drafts-traversal", ["**"])
  approve(root)

  // `..` collapses first: the spec and mandate zones stay reachable.
  await expectAllowed(root, "write", { filePath: `${root}/.slim/drafts/../spec/evil.md` })
  await expectAllowed(root, "write", { filePath: `${root}/.slim/drafts/../../src/ok.ts` })

  // ...but a traversal that lands in docs is docs, not drafts.
  const msg = await expectBlocked(root, "write", { filePath: `${root}/.slim/drafts/../../docs/x.md` })
  assert.match(msg, /docs-immutable/)
})

test("38. resolveTarget keeps logical and canonical views (and canonicalize stays compatible)", () => {
  const root = P.noGate
  const real = realpathSync(root)
  const resolved = __test.resolveTarget("src/../src/a.ts", root)
  assert.equal(resolved.logical, path.join(root, "src", "a.ts"))
  assert.equal(resolved.canonical, path.join(real, "src", "a.ts"))
  assert.equal(resolved.dangling, false)
  assert.equal(__test.canonicalize("src/../src/a.ts", root), resolved.canonical)
})

test("39. a raw '..' after a symlink resolves against the link target, not lexically", async () => {
  const root = makeScopedProject("symlink-dotdot", ["**"])
  approve(root)
  const realRoot = realpathSync(root)
  const realBase = realpathSync(BASE)

  // A link whose `..` stays inside the project: canonical follows the link
  // target, and the write remains covered by the mandate.
  mkdirSync(path.join(root, "src", "nested"), { recursive: true })
  symlinkSync(path.join(root, "src", "nested"), path.join(root, "src", "up"), "dir")
  const inside = `${root}/src/up/../ok.ts`
  const insideResolved = __test.resolveTarget(inside, root)
  assert.equal(insideResolved.logical, path.join(root, "src", "ok.ts"))
  assert.equal(insideResolved.canonical, path.join(realRoot, "src", "ok.ts"))
  assert.equal(insideResolved.dangling, false)
  await expectAllowed(root, "write", { filePath: inside })

  // A link that leaves the project: the collapsed logical form still matches
  // `allow: ["**"]`, but the real target is `<base>/evil.ts` -> path-escape.
  const outside = path.join(BASE, "outside-dotdot")
  mkdirSync(outside, { recursive: true })
  symlinkSync(outside, path.join(root, "src", "out"), "dir")
  const escape = `${root}/src/out/../evil.ts`
  const escapeResolved = __test.resolveTarget(escape, root)
  assert.equal(escapeResolved.logical, path.join(root, "src", "evil.ts"))
  assert.equal(escapeResolved.canonical, path.join(realBase, "evil.ts"))
  const msg = await expectBlocked(root, "write", { filePath: escape })
  assert.match(msg, /path-escape/)
  assert.equal(JSON.parse(auditLines().at(-1)!).reason, "path-escape")

  // The same shape through a symlinked `.slim/drafts` scratch zone: `..` after
  // the link must not turn the always-writable drafts exemption into docs (or
  // any other path) access.
  const draftsRoot = makeProject("drafts-dotdot", true)
  const scratch = path.join(BASE, "scratch-dotdot")
  mkdirSync(scratch, { recursive: true })
  symlinkSync(scratch, path.join(draftsRoot, ".slim", "drafts"), "dir")
  const draftEscape = `${draftsRoot}/.slim/drafts/../docs/x.md`
  const draftResolved = __test.resolveTarget(draftEscape, draftsRoot)
  // Lexical collapse turns `.slim/drafts/..` into `.slim`; the kernel goes to
  // the link target's parent instead.
  assert.equal(draftResolved.logical, path.join(draftsRoot, ".slim", "docs", "x.md"))
  assert.equal(draftResolved.canonical, path.join(realBase, "docs", "x.md"))
  assert.match(await expectBlocked(draftsRoot, "write", { filePath: draftEscape }), /path-escape/)
})

test("40. a symlinked config/data root cannot smuggle writes past the trust anchors (fresh process)", () => {
  const home = mkdtempSync(path.join(tmpdir(), "spec-gate-anchors-"))
  const configReal = path.join(home, "opt-oc-config")
  const dataReal = path.join(home, "opt-oc-data")
  mkdirSync(path.join(configReal, "plugins"), { recursive: true })
  mkdirSync(path.join(configReal, "bin"), { recursive: true })
  mkdirSync(path.join(dataReal, "approvals"), { recursive: true })
  mkdirSync(path.join(dataReal, "audit"), { recursive: true })
  mkdirSync(path.join(home, ".config"), { recursive: true })
  mkdirSync(path.join(home, ".local", "share"), { recursive: true })
  symlinkSync(configReal, path.join(home, ".config", "opencode"), "dir")
  symlinkSync(dataReal, path.join(home, ".local", "share", "opencode"), "dir")

  const blockedTargets = [
    // canonical spelling (what a target realpaths to when the root is a link)
    path.join(configReal, "plugins", "spec-gate.ts"),
    path.join(configReal, "bin", "spec-approve"),
    path.join(dataReal, "approvals", "forged.json"),
    path.join(dataReal, "audit", "spec-gate.jsonl"),
    // literal spelling must keep working as well
    path.join(home, ".config", "opencode", "plugins", "spec-gate.ts"),
  ]
  const allowedTarget = path.join(configReal, "skills", "note.md")

  try {
    const stdout = runChild(
      childEnv(home, {
        CHILD_DIR: home,
        CHILD_TARGETS: JSON.stringify([...blockedTargets, allowedTarget]),
      }),
      ANCHOR_SCRIPT,
    )
    const results = JSON.parse(stdout.trim().split("\n").at(-1)!) as Array<{
      target: string
      message: string | null
    }>
    assert.equal(results.length, blockedTargets.length + 1)
    for (const result of results.slice(0, blockedTargets.length)) {
      assert.ok(result.message, `expected a block for ${result.target}`)
      assert.match(result.message!, /\[SPEC-GATE BLOCKED\]/)
      assert.match(result.message!, /trust-anchor/)
    }
    assert.equal(
      results.at(-1)!.message,
      null,
      "a non-anchor path under the symlinked config root stays writable",
    )
  } finally {
    rmSync(home, { recursive: true, force: true })
  }
})

// --- worktree lanes (spec worktree-lanes-p0 §3.1/§3.5) ----------------------
//
// Real temp git repositories: identity helpers, repo-scoped approval stores and
// fail-closed lane detection are exercised against actual `git worktree`,
// submodule and `--separate-git-dir` layouts. All fixtures live under BASE and
// all approval records under the redirected (fake) HOME.

const GIT_SCRUB = ["GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"]

/** Run git hermetically: scrubbed discovery env, fixed dates, local identity. */
function gitRun(cwd: string, args: string[]): string {
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    GIT_AUTHOR_DATE: "2026-01-01T00:00:00Z",
    GIT_COMMITTER_DATE: "2026-01-01T00:00:00Z",
  }
  for (const key of GIT_SCRUB) delete env[key]
  return execFileSync("git", args, {
    cwd,
    encoding: "utf8",
    env,
    stdio: ["ignore", "pipe", "pipe"],
  }).trim()
}

function initGitRepo(dir: string): string {
  mkdirSync(dir, { recursive: true })
  gitRun(dir, ["init", "-q", "-b", "main"])
  gitRun(dir, ["config", "user.email", "spec-gate@example.com"])
  gitRun(dir, ["config", "user.name", "Spec Gate Tests"])
  gitRun(dir, ["config", "commit.gpgsign", "false"])
  writeFileSync(path.join(dir, "README.md"), "# fixture\n", "utf8")
  gitRun(dir, ["add", "."])
  gitRun(dir, ["commit", "-q", "-m", "init"])
  return dir
}

function commitAll(dir: string, message: string): void {
  gitRun(dir, ["add", "-A"])
  gitRun(dir, ["commit", "-q", "-m", message])
}

test("41. repoKey: main and lane agree; clone and subprojects differ; non-git falls back", () => {
  const repo = initGitRepo(path.join(BASE, "lanes-repo"))
  const lane = path.join(BASE, "lanes-repo-lane")
  gitRun(repo, ["worktree", "add", "-q", "-b", "lane-a", lane])

  const realRepo = realpathSync(repo)
  assert.equal(__test.gitTopLevel(repo), realRepo)
  assert.equal(__test.gitTopLevel(lane), realpathSync(lane))
  assert.equal(__test.gitCommonDir(repo), path.join(realRepo, ".git"))
  assert.equal(__test.gitCommonDir(lane), path.join(realRepo, ".git"))
  assert.notEqual(__test.gitDir(repo), __test.gitDir(lane))

  // Main and lane of the same project share one repo key...
  assert.equal(__test.repoKey(repo), __test.repoKey(lane))
  // ...computed by the documented formula (root at the top: rel = "").
  const expected = createHash("sha256")
    .update(path.join(realRepo, ".git") + "\u0000")
    .digest("hex")
    .slice(0, 16)
  assert.equal(__test.repoKey(repo), expected)

  // A clone has its own common dir -> a different key.
  const clone = path.join(BASE, "lanes-clone")
  gitRun(BASE, ["clone", "-q", repo, clone])
  assert.notEqual(__test.repoKey(clone), __test.repoKey(repo))

  // Two gated subprojects of one repository differ; main and lane of the same
  // subproject agree (the project subpath is part of the key).
  for (const sub of ["sub-a", "sub-b"]) {
    mkdirSync(path.join(repo, sub, ".slim", "spec"), { recursive: true })
    writeFileSync(path.join(repo, sub, ".slim", "spec", "task.md"), fixtureSpec(), "utf8")
  }
  commitAll(repo, "subprojects")
  const subA = path.join(repo, "sub-a")
  const subB = path.join(repo, "sub-b")
  assert.notEqual(__test.repoKey(subA), __test.repoKey(subB))
  assert.notEqual(__test.repoKey(subA), __test.repoKey(repo))

  // The lane predates that commit; the directory alone is enough for identity.
  const laneSubA = path.join(lane, "sub-a")
  mkdirSync(laneSubA, { recursive: true })
  assert.equal(__test.repoKey(subA), __test.repoKey(laneSubA))

  // Non-git: fallback to the legacy root hash.
  const plain = path.join(BASE, "lanes-plain")
  mkdirSync(plain, { recursive: true })
  assert.equal(__test.gitCommonDir(plain), null)
  assert.equal(__test.gitTopLevel(plain), null)
  assert.equal(__test.repoKey(plain), __test.rootHash(plain))
})

test("42. isLinkedWorktree: lane yes; main, submodule and --separate-git-dir no", () => {
  const repo = initGitRepo(path.join(BASE, "identity-repo"))

  // Submodule first, so the lane is created from a commit that has it.
  const subSrc = initGitRepo(path.join(BASE, "identity-subsrc"))
  gitRun(repo, ["-c", "protocol.file.allow=always", "submodule", "add", "-q", subSrc, "vendor/sub"])
  commitAll(repo, "add submodule")

  const lane = path.join(BASE, "identity-lane")
  gitRun(repo, ["worktree", "add", "-q", "-b", "lane-identity", lane])
  assert.equal(__test.isLinkedWorktree(lane), true)
  assert.equal(__test.isLinkedWorktree(repo), false)

  // A submodule has a `.git` file but common dir == git dir: not a lane.
  const submodule = path.join(repo, "vendor", "sub")
  assert.equal(existsSync(path.join(submodule, ".git")), true)
  assert.equal(__test.gitCommonDir(submodule), __test.gitDir(submodule))
  assert.equal(__test.isLinkedWorktree(submodule), false)

  // The same submodule inside a linked worktree is still a submodule.
  gitRun(lane, ["-c", "protocol.file.allow=always", "submodule", "update", "--init", "vendor/sub"])
  const laneSubmodule = path.join(lane, "vendor", "sub")
  assert.equal(existsSync(path.join(laneSubmodule, ".git")), true)
  assert.equal(__test.gitCommonDir(laneSubmodule), __test.gitDir(laneSubmodule))
  assert.equal(__test.isLinkedWorktree(laneSubmodule), false)

  // --separate-git-dir: `.git` is a file, but common == git dir.
  const sepStore = path.join(BASE, "identity-sep-store")
  const sepWorktree = path.join(BASE, "identity-sep-wt")
  mkdirSync(sepStore, { recursive: true })
  gitRun(BASE, ["init", "-q", "-b", "main", `--separate-git-dir=${sepStore}`, sepWorktree])
  assert.equal(existsSync(path.join(sepWorktree, ".git")), true)
  assert.equal(__test.gitCommonDir(sepWorktree), __test.gitDir(sepWorktree))
  assert.equal(__test.isLinkedWorktree(sepWorktree), false)
})

test("43. approvalScan: both stores, relative/absolute spec, repo-key wins, exact digest", () => {
  const repo = initGitRepo(path.join(BASE, "approvals-repo"))
  const root = path.join(repo, "sub", "proj")
  mkdirSync(path.join(root, ".slim", "spec"), { recursive: true })
  const specText = scopedSpec(["src/**"])
  const specPath = path.join(root, ".slim", "spec", "task.md")
  writeFileSync(specPath, specText, "utf8")
  commitAll(repo, "spec")

  const digest = createHash("sha256").update(specText, "utf8").digest("hex")
  const key = __test.repoKey(root)
  assert.notEqual(key, __test.rootHash(root), "a git root must not use the legacy key")
  const repoStore = path.join(APPROVALS_DIR, key)
  const legacyStore = path.join(APPROVALS_DIR, __test.rootHash(root))

  const record = (spec: string, sha: string): Record<string, unknown> => ({
    root,
    spec,
    spec_sha256: sha,
    task: "task",
    approved_by: "human",
    approved_at: "2026-11-30T00:00:00+00:00",
  })
  const writeRecord = (dir: string, name: string, body: Record<string, unknown>): string => {
    mkdirSync(dir, { recursive: true })
    const file = path.join(dir, name)
    writeFileSync(file, JSON.stringify(body) + "\n", "utf8")
    return file
  }

  // Legacy store, absolute spec: dual-accept read.
  const legacyFile = writeRecord(legacyStore, "legacy.json", record(specPath, digest))
  let scan = __test.approvalScan(root)
  assert.equal(scan.records, 1)
  assert.equal(scan.approvals.length, 1)
  assert.equal(scan.approvals[0].spec, __test.canonicalize(specPath, root))
  assert.equal(scan.approvals[0].record, legacyFile)

  // Repo-key store, root-relative spec: wins over the legacy duplicate.
  const repoFile = writeRecord(repoStore, "repo.json", record(".slim/spec/task.md", digest))
  scan = __test.approvalScan(root)
  assert.equal(scan.records, 2, "records counts parseable records from both stores")
  assert.equal(scan.approvals.length, 1, "one canonical spec path -> one approval")
  assert.equal(scan.approvals[0].record, repoFile)

  // Exact digest only; an unparseable file is not counted.
  writeRecord(repoStore, "stale.json", record(".slim/spec/task.md", "0".repeat(64)))
  writeFileSync(path.join(repoStore, "broken.json"), "{not json", "utf8")
  scan = __test.approvalScan(root)
  assert.equal(scan.records, 3)
  assert.equal(scan.approvals.length, 1)

  // A relative spec in the legacy store is accepted as well.
  rmSync(repoStore, { recursive: true, force: true })
  rmSync(legacyFile)
  const legacyRel = writeRecord(legacyStore, "legacy-rel.json", record(".slim/spec/task.md", digest))
  scan = __test.approvalScan(root)
  assert.equal(scan.approvals.length, 1)
  assert.equal(scan.approvals[0].record, legacyRel)

  // Class matters: an index file never carries a mandate.
  const indexText = specText.replace("`draft`", "`roadmap`")
  writeFileSync(specPath, indexText, "utf8")
  const indexDigest = createHash("sha256").update(indexText, "utf8").digest("hex")
  writeRecord(legacyStore, "legacy-index.json", record(".slim/spec/task.md", indexDigest))
  scan = __test.approvalScan(root)
  assert.equal(scan.records, 2)
  assert.equal(scan.approvals.length, 0, "index files carry no mandate")
})

test("44. gate: a repo-key approval is visible in the lane; editing invalidates it", async () => {
  const repo = initGitRepo(path.join(BASE, "lane-gate-repo"))
  const root = path.join(repo, "sub", "proj")
  mkdirSync(path.join(root, ".slim", "spec"), { recursive: true })
  const specText = scopedSpec(["src/**"])
  writeFileSync(path.join(root, ".slim", "spec", "task.md"), specText, "utf8")
  commitAll(repo, "spec")

  const lane = path.join(BASE, "lane-gate-wt")
  gitRun(repo, ["worktree", "add", "-q", "-b", "lane-gate", lane])
  const laneRoot = path.join(lane, "sub", "proj")
  const laneSpec = path.join(laneRoot, ".slim", "spec", "task.md")
  assert.equal(readFileSync(laneSpec, "utf8"), specText, "lane must carry the approved bytes")

  // No approval yet: the identical spec is blocked in the lane.
  const blocked = await expectBlocked(laneRoot, "write", { filePath: path.join(laneRoot, "src", "a.ts") })
  assert.ok(blocked.includes("no-approval"), blocked)

  // Approve on main: the CLI phase writes the repo-key store with a
  // root-relative spec (same shape here).
  const digest = createHash("sha256").update(specText, "utf8").digest("hex")
  const repoStore = path.join(APPROVALS_DIR, __test.repoKey(root))
  mkdirSync(repoStore, { recursive: true })
  writeFileSync(
    path.join(repoStore, "task.json"),
    JSON.stringify({
      root,
      spec: ".slim/spec/task.md",
      spec_sha256: digest,
      task: "task",
      approved_by: "human",
      approved_at: "2026-11-30T00:00:00+00:00",
    }) + "\n",
    "utf8",
  )

  // The main approval now covers the lane: same repo key, same bytes.
  await expectAllowed(laneRoot, "write", { filePath: path.join(laneRoot, "src", "a.ts") })
  const last = JSON.parse(auditLines().at(-1)!)
  assert.equal(last.decision, "allowed")
  assert.equal(last.reason, "allowed-via:task")

  // Editing the lane spec invalidates the shared approval there.
  appendFileSync(laneSpec, "\nLane-only edit.\n")
  const invalid = await expectBlocked(laneRoot, "write", { filePath: path.join(laneRoot, "src", "a.ts") })
  assert.ok(invalid.includes("inactive-spec"), invalid)
})

test("45. findRoot: a lane without .slim/spec is gated; a submodule stays a boundary", async () => {
  const repo = initGitRepo(path.join(BASE, "lane-find-root-repo"))
  mkdirSync(path.join(repo, ".slim", "spec"), { recursive: true })
  writeFileSync(path.join(repo, ".slim", "spec", "task.md"), fixtureSpec(), "utf8")
  commitAll(repo, "spec")

  const lane = path.join(BASE, "lane-find-root-wt")
  gitRun(repo, ["worktree", "add", "-q", "-b", "lane-find-root", lane])
  rmSync(path.join(lane, ".slim"), { recursive: true, force: true })
  mkdirSync(path.join(lane, "src"), { recursive: true })
  assert.equal(existsSync(path.join(lane, ".slim", "spec")), false)

  // The lane root is returned even without `.slim/spec` (fail closed)...
  assert.equal(__test.findRoot(path.join(lane, "src", "a.ts")), realpathSync(lane))
  // ...code writes are blocked with zero approvals...
  const msg = await expectBlocked(lane, "write", { filePath: path.join(lane, "src", "a.ts") })
  assert.ok(msg.includes("no-approval"), msg)
  // ...and `.slim/spec/**` stays writable so the lane can be fixed.
  await expectAllowed(lane, "write", { filePath: path.join(lane, ".slim", "spec", "task.md") })
  assert.equal(JSON.parse(auditLines().at(-1)!).reason, "spec-dir")

  // A submodule `.git` file is not a lane: the boundary stays closed.
  const subSrc = initGitRepo(path.join(BASE, "lane-find-root-subsrc"))
  gitRun(repo, ["-c", "protocol.file.allow=always", "submodule", "add", "-q", subSrc, "vendor/sub"])
  commitAll(repo, "add submodule")
  const submodule = path.join(repo, "vendor", "sub")
  assert.equal(__test.isLinkedWorktree(submodule), false)
  mkdirSync(path.join(submodule, "src"), { recursive: true })
  assert.equal(__test.findRoot(path.join(submodule, "src", "a.ts")), null)

  // The same submodule inside a linked worktree keeps the boundary too.
  const lane2 = path.join(BASE, "lane-find-root-wt2")
  gitRun(repo, ["worktree", "add", "-q", "-b", "lane-find-root-2", lane2])
  gitRun(lane2, ["-c", "protocol.file.allow=always", "submodule", "update", "--init", "vendor/sub"])
  const laneSubmodule = path.join(lane2, "vendor", "sub")
  assert.equal(__test.isLinkedWorktree(laneSubmodule), false)
  mkdirSync(path.join(laneSubmodule, "src"), { recursive: true })
  assert.equal(__test.findRoot(path.join(laneSubmodule, "src", "a.ts")), null)
  // The enclosing lane is still detected above it.
  assert.equal(__test.findRoot(path.join(lane2, "src", "a.ts")), realpathSync(lane2))
})

test("46. git identity: discovery env is scrubbed; nulls are not cached; successes are", () => {
  const repo = initGitRepo(path.join(BASE, "identity-env-repo"))
  const saved: Record<string, string | undefined> = {}
  try {
    for (const key of GIT_SCRUB) {
      saved[key] = process.env[key]
      process.env[key] = path.join(BASE, "bogus", key)
    }
    // A fresh root (not cached yet) must still resolve the real repository.
    assert.equal(__test.gitCommonDir(repo), path.join(realpathSync(repo), ".git"))
    assert.equal(__test.gitTopLevel(repo), realpathSync(repo))
    assert.equal(__test.isLinkedWorktree(repo), false)
  } finally {
    for (const key of GIT_SCRUB) {
      if (saved[key] === undefined) delete process.env[key]
      else process.env[key] = saved[key]
    }
  }

  // A transient null is recomputed, not cached forever.
  const late = path.join(BASE, "identity-late-repo")
  mkdirSync(late, { recursive: true })
  assert.equal(__test.gitCommonDir(late), null)
  gitRun(late, ["init", "-q", "-b", "main"])
  assert.equal(__test.gitCommonDir(late), path.join(realpathSync(late), ".git"))

  // A successful lookup is cached per process (the path stays authoritative).
  const cached = initGitRepo(path.join(BASE, "identity-cache-repo"))
  const first = __test.gitCommonDir(cached)
  assert.equal(first, path.join(realpathSync(cached), ".git"))
  rmSync(path.join(cached, ".git"), { recursive: true, force: true })
  assert.equal(__test.gitCommonDir(cached), first)
})

test("47. approvalDirs: repo-key first then legacy; non-git has a single store", () => {
  const repo = initGitRepo(path.join(BASE, "dirs-repo"))
  const root = path.join(repo, "sub", "proj")
  mkdirSync(root, { recursive: true })

  const dirs = __test.approvalDirs(root)
  assert.equal(dirs.length, 2)
  assert.equal(dirs[0], path.join(APPROVALS_DIR, __test.repoKey(root)))
  assert.equal(dirs[1], path.join(APPROVALS_DIR, __test.rootHash(root)))
  assert.notEqual(dirs[0], dirs[1])

  const plain = path.join(BASE, "dirs-plain")
  mkdirSync(plain, { recursive: true })
  assert.deepEqual(__test.approvalDirs(plain), [path.join(APPROVALS_DIR, __test.rootHash(plain))])
})

test("48. oracle P1: a subproject lane without any .slim/spec fails closed at the lane top", async () => {
  const repo = initGitRepo(path.join(BASE, "lane-subproject-repo"))
  mkdirSync(path.join(repo, "sub", "proj", "src"), { recursive: true })
  writeFileSync(path.join(repo, "sub", "proj", "src", "main.ts"), "export const x = 1\n", "utf8")
  commitAll(repo, "subproject")

  const lane = path.join(BASE, "lane-subproject-wt")
  gitRun(repo, ["worktree", "add", "-q", "-b", "lane-subproject", lane])

  // Documented limitation (oracle P1): the fail-closed fallback root is the
  // lane top, not `<lane>/sub/proj` -- the nested project has no `.slim/spec`
  // and the walk stops at the lane's `.git`. Recreate the lane from the
  // approved commit, or repair it outside the tool loop (bash/human).
  assert.equal(existsSync(path.join(lane, "sub", "proj", ".slim", "spec")), false)
  assert.equal(existsSync(path.join(lane, ".slim")), false)
  assert.equal(__test.findRoot(path.join(lane, "sub", "proj", "src", "a.ts")), realpathSync(lane))

  // Subproject code is gated at the lane top with zero approvals.
  const code = await expectBlocked(lane, "write", { filePath: path.join(lane, "sub", "proj", "src", "a.ts") })
  assert.ok(code.includes("no-approval"), code)

  // The nested project spec dir is not this root's spec zone: creating it is
  // an ordinary gated write (`no-approval`), not a `spec-dir` exemption.
  const nested = await expectBlocked(lane, "write", {
    filePath: path.join(lane, "sub", "proj", ".slim", "spec", "x.md"),
  })
  assert.ok(nested.includes("no-approval"), nested)

  // Only `<lane>/.slim/spec/**` is the always-writable spec zone of that root.
  await expectAllowed(lane, "write", { filePath: path.join(lane, ".slim", "spec", "x.md") })
  assert.equal(JSON.parse(auditLines().at(-1)!).reason, "spec-dir")
})

// --- autonomy hardening regressions (0.9.0) ---------------------------------
//
// Unknown tools are potential writers: a call whose file targets cannot be
// parsed has no verifiable mandate, so it fails closed whatever the project
// state. Only the deliberate non-file writers (shell/Code-Mode bypasses and
// the memory graph) are exempt, and that exemption is explicit and anchored.

test("49. unknown writer with no parseable path (copy) is BLOCKED (fail-closed)", async () => {
  // `copy` is neither read-only nor a non-file writer, and its args carry no
  // path-ish key: nothing can be checked against the gate, so it must not pass.
  const msg = await expectBlocked(P.noGate, "copy", { source: "src/a.ts", destination: "src/b.ts" })
  assert.match(msg, /\[SPEC-GATE BLOCKED\]/)
  assert.match(msg, /could not parse/)

  // A gated project refuses it as well (the refusal is decided pre-root).
  assert.match(await expectBlocked(P.gated, "copy", { from: "a", to: "b" }), /could not parse/)

  // The name heuristic is not what decides: an unknown non-writer name with no
  // args fails closed too.
  assert.match(await expectBlocked(P.noGate, "frobnicate", {}), /could not parse/)
})

test("50. non-file writers stay allowed without a path: bash and the memory graph", async () => {
  // `bash` is the documented bypass: no file target is modeled, so it is not a
  // gated writer (the honest limitation of this soft guardrail).
  await expectAllowed(P.gated, "bash", { command: "ls src" })

  // OpenCode 2.4.3 renamed `bash` to `shell`; `opencode_session_move` carries no
  // file target either and is the sanctioned way to change the writable root.
  await expectAllowed(P.gated, "shell", { command: "ls src" })
  await expectAllowed(P.gated, "opencode_session_move", { directory: "/tmp/example" })

  // Memory MCP graph operations have no filesystem target.
  await expectAllowed(P.gated, "create_entities", {
    entities: [{ name: "x", entityType: "note", observations: [] }],
  })
  await expectAllowed(P.gated, "read_graph", {})

  // The memory exception is anchored to the graph tool names: a lookalike
  // writer without a path still fails closed.
  assert.match(await expectBlocked(P.gated, "create_files", {}), /could not parse/)
})

test("51. opencode.json and AGENTS.md are gate-control, including canonical aliases", async () => {
  const root = makeScopedProject("gate-control-files", ["**"])
  approve(root)

  // The mandate covers everything, so ordinary paths are allowed...
  await expectAllowed(root, "write", { filePath: path.join(root, "src", "ok.ts") })

  // ...but the human-only policy files never are.
  for (const name of ["opencode.json", "AGENTS.md"]) {
    const msg = await expectBlocked(root, "write", { filePath: path.join(root, name) })
    assert.match(msg, /gate-control/)
    assert.equal(JSON.parse(auditLines().at(-1)!).reason, "gate-control")
  }

  // A symlink alias cannot smuggle: the resolved spelling is gate-control too.
  const realConfig = path.join(root, "config-real.json")
  writeFileSync(realConfig, "{}\n", "utf8")
  symlinkSync("config-real.json", path.join(root, "opencode.json"))
  assert.match(await expectBlocked(root, "write", { filePath: realConfig }), /gate-control/)
  assert.match(
    await expectBlocked(root, "write", { filePath: path.join(root, "opencode.json") }),
    /gate-control/,
  )

  // The whole project reached through a symlinked directory alias: the
  // canonical view still identifies the same policy file.
  const alias = path.join(BASE, "gate-control-alias")
  symlinkSync(root, alias, "dir")
  assert.match(
    await expectBlocked(alias, "write", { filePath: path.join(alias, "AGENTS.md") }),
    /gate-control/,
  )
})

test("52. findRoot has no depth cap: a root 40 levels above the target is found", async () => {
  const root = makeProject("deep-root", true)
  let deep = root
  for (let i = 0; i < 40; i++) deep = path.join(deep, `d${i}`)
  mkdirSync(deep, { recursive: true })
  const target = path.join(deep, "a.ts")
  assert.equal(path.relative(root, target).split(path.sep).length, 41)

  // The walk reaches the root far beyond the retired 32-level cap...
  assert.equal(__test.findRoot(target), root)
  // ...and the gate really gates at that depth (no approval -> blocked).
  const msg = await expectBlocked(root, "write", { filePath: target })
  assert.ok(msg.includes("no-approval"), msg)
})

test("53. a non-dangling .slim/spec symlink cannot inherit the spec-dir exemption", async () => {
  const root = makeScopedProject("spec-link-escape", ["src/**"])
  approve(root)
  mkdirSync(path.join(root, "test"), { recursive: true })
  symlinkSync(path.join(root, "test"), path.join(root, ".slim", "spec", "link"), "dir")

  const viaLink = path.join(root, ".slim", "spec", "link", "x.ts")
  const resolved = __test.resolveTarget(viaLink, root)
  assert.equal(resolved.dangling, false, "the fixture link must resolve")
  assert.equal(resolved.canonical, path.join(realpathSync(root), "test", "x.ts"))

  // The logical view is inside the always-writable spec zone; the real target
  // is not, so the mandate (allow: src/**) decides and refuses it.
  const msg = await expectBlocked(root, "write", { filePath: viaLink })
  assert.ok(msg.includes("no-mandate"), msg)

  // The same shape aimed at a mandated directory is an ordinary mandated write.
  symlinkSync(path.join(root, "src"), path.join(root, ".slim", "spec", "code"), "dir")
  await expectAllowed(root, "write", { filePath: path.join(root, ".slim", "spec", "code", "ok.ts") })
  assert.equal(JSON.parse(auditLines().at(-1)!).reason, "allowed-via:task")

  // A link straight to `src` when `src` is NOT mandated: the resolved path is
  // what the scope checks, so the spec-dir spelling grants nothing.
  const srcRoot = makeScopedProject("spec-link-src", ["test/**"])
  approve(srcRoot)
  symlinkSync(path.join(srcRoot, "src"), path.join(srcRoot, ".slim", "spec", "code"), "dir")
  const srcMsg = await expectBlocked(srcRoot, "write", {
    filePath: path.join(srcRoot, ".slim", "spec", "code", "evil.ts"),
  })
  assert.ok(srcMsg.includes("no-mandate"), srcMsg)

  // Without any approval the link grants nothing either: no-approval, not
  // spec-dir.
  const open = makeProject("spec-link-noapproval", true)
  mkdirSync(path.join(open, "test"), { recursive: true })
  symlinkSync(path.join(open, "test"), path.join(open, ".slim", "spec", "link"), "dir")
  const noApproval = await expectBlocked(open, "write", {
    filePath: path.join(open, ".slim", "spec", "link", "x.ts"),
  })
  assert.ok(noApproval.includes("no-approval"), noApproval)
})

test("54. '**' is a whole path component: a** is rejected by patternError and the scope parser", () => {
  for (const bad of ["a**", "**a", "src/a**", "src/**a/b", "x/**y"]) {
    assert.notEqual(__test.patternError(bad), null, `${bad} must be rejected`)
  }
  for (const good of ["**", "a/**", "**/b", "src/*.ts", "src/*/x", "a/b"]) {
    assert.equal(__test.patternError(good), null, `${good} must be accepted`)
  }

  const report = __test.scopeReport(scopedSpec(["a**"]))
  assert.equal(report.present, true)
  assert.equal(report.scope, null)
  assert.ok(
    report.errors.some((e: string) => e.includes("whole path component")),
    JSON.stringify(report.errors),
  )
  assert.equal(__test.parseScope(scopedSpec(["a**"])), null)

  // The fence is refused whole: one bad pattern grants nothing, not a subset.
  assert.equal(__test.scopeReport(scopedSpec(["src/**", "a**"])).scope, null)
  assert.equal(__test.parseScope(scopedSpec(["a/**"])).allow[0], "a/**")
})

test("55. '*** Move to:' patch destinations are extracted and gated", async () => {
  const root = makeScopedProject("patch-move", ["src/**"])
  approve(root)

  const movePatch = [
    "*** Begin Patch",
    "*** Update File: src/ok.ts",
    "*** Move to: test/moved.ts",
    "*** End Patch",
  ].join("\n")
  const targets = __test.extractTargets("apply_patch", { patchText: movePatch }, root)
  assert.deepEqual(
    new Set(targets),
    new Set([
      __test.canonicalize(path.join(root, "src", "ok.ts"), root),
      __test.canonicalize(path.join(root, "test", "moved.ts"), root),
    ]),
  )

  // The destination is outside the mandate -> the whole patch is refused.
  const msg = await expectBlocked(root, "apply_patch", { patchText: movePatch })
  assert.ok(msg.includes("no-mandate"), msg)

  // A move inside the mandate stays allowed, and a move-only patch is parsed.
  await expectAllowed(root, "apply_patch", {
    patchText: ["*** Begin Patch", "*** Move to: src/renamed.ts", "*** End Patch"].join("\n"),
  })
})

test("56. a non-dangling .slim/drafts symlink cannot inherit the drafts-zone exemption", async () => {
  // The mandate covers `test/**` only: `src` is outside it.
  const root = makeScopedProject("drafts-link-escape", ["test/**"])
  approve(root)
  mkdirSync(path.join(root, ".slim", "drafts"), { recursive: true })
  symlinkSync(path.join(root, "src"), path.join(root, ".slim", "drafts", "link"), "dir")

  const viaLink = path.join(root, ".slim", "drafts", "link", "x.ts")
  const resolved = __test.resolveTarget(viaLink, root)
  assert.equal(resolved.dangling, false, "the fixture link must resolve")
  assert.equal(resolved.canonical, path.join(realpathSync(root), "src", "x.ts"))

  // The logical view is inside the always-writable drafts zone; the real target
  // is not, so the mandate decides and refuses it.
  const msg = await expectBlocked(root, "write", { filePath: viaLink })
  assert.ok(msg.includes("no-mandate"), msg)

  // The same shape aimed at a mandated directory is an ordinary mandated write.
  mkdirSync(path.join(root, "test"), { recursive: true })
  symlinkSync(path.join(root, "test"), path.join(root, ".slim", "drafts", "ok"), "dir")
  await expectAllowed(root, "write", { filePath: path.join(root, ".slim", "drafts", "ok", "x.ts") })
  assert.equal(JSON.parse(auditLines().at(-1)!).reason, "allowed-via:task")

  // A genuine drafts target (real path inside the zone) still needs no mandate.
  await expectAllowed(root, "write", { filePath: path.join(root, ".slim", "drafts", "notes.md") })
  assert.equal(JSON.parse(auditLines().at(-1)!).reason, "drafts-zone")

  // Without any approval the link grants nothing either: no-approval, not
  // drafts-zone.
  const open = makeProject("drafts-link-noapproval", true)
  mkdirSync(path.join(open, ".slim", "drafts"), { recursive: true })
  symlinkSync(path.join(open, "src"), path.join(open, ".slim", "drafts", "link"), "dir")
  const noApproval = await expectBlocked(open, "write", {
    filePath: path.join(open, ".slim", "drafts", "link", "x.ts"),
  })
  assert.ok(noApproval.includes("no-approval"), noApproval)
})
