import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const TEST_DIR = path.dirname(fileURLToPath(import.meta.url));
const SKILL_DIR = path.resolve(TEST_DIR, "..");
const WRAPPER_PATH = path.join(SKILL_DIR, "scripts", "clip-import");
const MJS_PATH = path.join(SKILL_DIR, "scripts", "clip-import.mjs");

function makeTmp(t, prefix = "tolaria-clip-test-") {
  const dir = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), prefix)));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function makeFakeEgoBrowser(binDir, { exitCode = 0, captureFile = null } = {}) {
  fs.mkdirSync(binDir, { recursive: true });
  const binPath = path.join(binDir, "ego-browser");
  const lines = ["#!/usr/bin/env bash", "set -euo pipefail"];
  if (captureFile) {
    lines.push(`printf '%s\\n' "$@" > "${captureFile}.args"`);
    lines.push(`cat > "${captureFile}.stdin"`);
  }
  lines.push(`exit ${exitCode}`);
  fs.writeFileSync(binPath, `${lines.join("\n")}\n`, { mode: 0o755 });
  return binPath;
}

function runClipImport(args, { cwd = SKILL_DIR, env = {} } = {}) {
  return spawnSync("bash", [WRAPPER_PATH, ...args], {
    cwd,
    env: { ...process.env, ...env },
    encoding: "utf8",
  });
}

test("CLI help and argument validation exit codes", (t) => {
  const tmp = makeTmp(t);
  const help = runClipImport(["--help"], { env: { HOME: tmp } });
  assert.equal(help.status, 0, help.stderr);
  assert.match(help.stdout, /scripts\/clip-import/);

  const missingUrl = runClipImport([], { env: { HOME: tmp } });
  assert.equal(missingUrl.status, 2);

  const unknownFlag = runClipImport(["--bogus", "https://example.com"], { env: { HOME: tmp } });
  assert.equal(unknownFlag.status, 2);

  const extraPositional = runClipImport(["https://example.com/a", "https://example.com/b"], { env: { HOME: tmp } });
  assert.equal(extraPositional.status, 2);

  for (const flag of ["--vault", "--topic", "--status"]) {
    const missingVal = runClipImport(["https://example.com/a", flag], { env: { HOME: tmp } });
    assert.equal(missingVal.status, 2, `expected exit 2 for ${flag} without value`);
  }
});

test("resolves vault in priority order: --vault > TOLARIA_VAULT > vaults.json", (t) => {
  const tmp = makeTmp(t);
  const binDir = path.join(tmp, "bin");
  const captureBase = path.join(tmp, "capture");
  makeFakeEgoBrowser(binDir, { captureFile: captureBase });

  const vaultCli = path.join(tmp, "vault-cli");
  const vaultEnv = path.join(tmp, "vault-env");
  const vaultActive = path.join(tmp, "vault-active");
  const vaultFallback = path.join(tmp, "vault-fallback");
  fs.mkdirSync(vaultCli, { recursive: true });
  fs.mkdirSync(vaultEnv, { recursive: true });
  fs.mkdirSync(vaultActive, { recursive: true });
  fs.mkdirSync(vaultFallback, { recursive: true });

  const cfgDir = path.join(tmp, ".config", "com.tolaria.app");
  fs.mkdirSync(cfgDir, { recursive: true });
  const cfgPath = path.join(cfgDir, "vaults.json");
  fs.writeFileSync(
    cfgPath,
    JSON.stringify({
      active_vault: vaultActive,
      vaults: [{ path: vaultFallback, mounted: true }],
    }),
  );

  const baseEnv = {
    HOME: tmp,
    PATH: `${binDir}:${process.env.PATH}`,
    TOLARIA_VAULT: vaultEnv,
  };

  // 1) --vault overrides TOLARIA_VAULT and vaults.json
  const r1 = runClipImport(["https://example.com/1", "--vault", vaultCli], { env: baseEnv });
  assert.equal(r1.status, 0, r1.stderr);
  const job1 = JSON.parse(fs.readFileSync(`${captureBase}.stdin`, "utf8").split("\n")[0].replace(/^const JOB = /, "").replace(/;$/, ""));
  assert.equal(job1.vault, fs.realpathSync(vaultCli));

  // 2) TOLARIA_VAULT overrides vaults.json
  const r2 = runClipImport(["https://example.com/2"], { env: baseEnv });
  assert.equal(r2.status, 0, r2.stderr);
  const job2 = JSON.parse(fs.readFileSync(`${captureBase}.stdin`, "utf8").split("\n")[0].replace(/^const JOB = /, "").replace(/;$/, ""));
  assert.equal(job2.vault, fs.realpathSync(vaultEnv));

  // 3) active_vault from vaults.json
  const noEnv = { HOME: tmp, PATH: `${binDir}:${process.env.PATH}`, TOLARIA_VAULT: "" };
  const r3 = runClipImport(["https://example.com/3"], { env: noEnv });
  assert.equal(r3.status, 0, r3.stderr);
  const job3 = JSON.parse(fs.readFileSync(`${captureBase}.stdin`, "utf8").split("\n")[0].replace(/^const JOB = /, "").replace(/;$/, ""));
  assert.equal(job3.vault, fs.realpathSync(vaultActive));

  // 4) fallback to mounted vault when active_vault directory does not exist
  fs.writeFileSync(
    cfgPath,
    JSON.stringify({
      active_vault: path.join(tmp, "missing-active"),
      vaults: [
        { path: path.join(tmp, "unmounted"), mounted: false },
        { path: vaultFallback, mounted: true },
      ],
    }),
  );
  const r4 = runClipImport(["https://example.com/4"], { env: noEnv });
  assert.equal(r4.status, 0, r4.stderr);
  const job4 = JSON.parse(fs.readFileSync(`${captureBase}.stdin`, "utf8").split("\n")[0].replace(/^const JOB = /, "").replace(/;$/, ""));
  assert.equal(job4.vault, fs.realpathSync(vaultFallback));

  // 5) nonexistent vault fails with exit 2
  const r5 = runClipImport(["https://example.com/5", "--vault", path.join(tmp, "nope")], { env: noEnv });
  assert.equal(r5.status, 2);
});

test("skips idempotently when source_url already exists outside attachments/ and .git/", (t) => {
  const tmp = makeTmp(t);
  const binDir = path.join(tmp, "bin");
  makeFakeEgoBrowser(binDir, { exitCode: 99 });

  const vault = path.join(tmp, "vault");
  fs.mkdirSync(path.join(vault, "attachments", "clips"), { recursive: true });
  const targetUrl = "https://x.com/example/status/123456";

  // An .md under attachments/ must not trigger deduplication
  fs.writeFileSync(
    path.join(vault, "attachments", "clips", "ignored.md"),
    `---\nsource_url: "${targetUrl}"\n---\n`,
  );
  const captureBase = path.join(tmp, "cap");
  const binAllow = path.join(tmp, "bin-allow");
  makeFakeEgoBrowser(binAllow, { exitCode: 0, captureFile: captureBase });

  const rIgnore = runClipImport([targetUrl, "--vault", vault], {
    env: { HOME: tmp, PATH: `${binAllow}:${process.env.PATH}` },
  });
  assert.equal(rIgnore.status, 0, rIgnore.stderr);
  assert.equal(fs.existsSync(`${captureBase}.stdin`), true);

  // Real note in vault root must skip before invoking ego-browser (exitCode 99 would fail if called)
  const existingNote = path.join(vault, "existing-clip.md");
  fs.writeFileSync(
    existingNote,
    `---\ntype: Clip\nsource_url: "${targetUrl}"\n---\n\n# Existing\n`,
  );

  const rSkip = runClipImport([targetUrl, "--vault", vault], {
    env: { HOME: tmp, PATH: `${binDir}:${process.env.PATH}` },
  });
  assert.equal(rSkip.status, 0, rSkip.stderr);
  assert.match(rSkip.stderr, /跳过/);
  assert.match(rSkip.stderr, /existing-clip\.md/);
});

test("injects JOB JSON and produces valid ESM input for ego-browser nodejs", (t) => {
  const tmp = makeTmp(t);
  const binDir = path.join(tmp, "bin");
  const captureBase = path.join(tmp, "capture");
  makeFakeEgoBrowser(binDir, { captureFile: captureBase });

  const vault = path.join(tmp, "vault");
  fs.mkdirSync(vault, { recursive: true });

  const res = runClipImport(
    [
      "https://mp.weixin.qq.com/s/demo-id",
      "--vault",
      vault,
      "--topic",
      "[[Eval]]",
      "--topic",
      "[[Agent]]",
      "--status",
      "organized",
      "--dry-run",
    ],
    { env: { HOME: tmp, PATH: `${binDir}:${process.env.PATH}` } },
  );
  assert.equal(res.status, 0, res.stderr);

  const args = fs.readFileSync(`${captureBase}.args`, "utf8").trim().split("\n");
  assert.deepEqual(args, ["nodejs"]);

  const injected = fs.readFileSync(`${captureBase}.stdin`, "utf8");
  const firstNewline = injected.indexOf("\n");
  const firstLine = injected.slice(0, firstNewline);
  const restScript = injected.slice(firstNewline + 1);

  const job = JSON.parse(firstLine.replace(/^const JOB = /, "").replace(/;$/, ""));
  assert.deepEqual(job, {
    url: "https://mp.weixin.qq.com/s/demo-id",
    vault: fs.realpathSync(vault),
    status: "organized",
    dryRun: true,
    topics: ["[[Eval]]", "[[Agent]]"],
  });
  assert.equal(restScript, fs.readFileSync(MJS_PATH, "utf8"));

  const syntax = spawnSync(process.execPath, ["--input-type=module", "--check"], {
    input: injected,
    encoding: "utf8",
  });
  assert.equal(syntax.status, 0, syntax.stderr);
});

test("supports vault-local scripts/ copy without --vault or vaults.json", (t) => {
  const tmp = makeTmp(t);
  const binDir = path.join(tmp, "bin");
  const captureBase = path.join(tmp, "capture");
  makeFakeEgoBrowser(binDir, { captureFile: captureBase });

  const vault = path.join(tmp, "local-vault");
  const scriptsDir = path.join(vault, "scripts");
  fs.mkdirSync(scriptsDir, { recursive: true });
  fs.writeFileSync(path.join(vault, "type.md"), "---\ntype: Type\n---\n");

  const copiedWrapper = path.join(scriptsDir, "clip-import");
  fs.copyFileSync(WRAPPER_PATH, copiedWrapper);
  fs.chmodSync(copiedWrapper, 0o755);
  fs.copyFileSync(MJS_PATH, path.join(scriptsDir, "clip-import.mjs"));

  const res = spawnSync("bash", [copiedWrapper, "https://example.com/local"], {
    cwd: vault,
    env: {
      HOME: tmp,
      PATH: `${binDir}:${process.env.PATH}`,
      TOLARIA_VAULT: "",
    },
    encoding: "utf8",
  });
  assert.equal(res.status, 0, res.stderr);

  const firstLine = fs.readFileSync(`${captureBase}.stdin`, "utf8").split("\n")[0];
  const job = JSON.parse(firstLine.replace(/^const JOB = /, "").replace(/;$/, ""));
  assert.equal(job.vault, fs.realpathSync(vault));
});

test("exits 1 with actionable message when ego-browser is missing from PATH", (t) => {
  const tmp = makeTmp(t);
  const vault = path.join(tmp, "vault");
  fs.mkdirSync(vault, { recursive: true });

  // Provide a minimal PATH where python3/grep exist (via symlinks) but ego-browser does not.
  const minBin = path.join(tmp, "minbin");
  fs.mkdirSync(minBin, { recursive: true });
  const py = spawnSync("which", ["python3"], { encoding: "utf8" }).stdout.trim();
  const grep = spawnSync("which", ["grep"], { encoding: "utf8" }).stdout.trim();
  if (py) fs.symlinkSync(py, path.join(minBin, "python3"));
  if (grep) fs.symlinkSync(grep, path.join(minBin, "grep"));

  const res = runClipImport(["https://example.com/no-ego", "--vault", vault], {
    env: {
      HOME: tmp,
      PATH: `${minBin}:/bin:/usr/bin`,
    },
  });
  assert.equal(res.status, 1);
  assert.match(res.stderr, /ego-browser/);
});
