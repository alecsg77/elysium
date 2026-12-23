// Exercise Renovate's actual matchers and release filter without network access.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const root = '/usr/local/renovate/dist';
const { init } = await import(root + '/logger/index.js');
await init();
const { resolveConfigPresets } = await import(root + '/config/presets/index.js');
const { applyPackageRules } = await import(root + '/util/package-rules/index.js');
const { filterInternalChecks } = await import(root + '/workers/repository/process/lookup/filter-checks.js');
const { filterVersions } = await import(root + '/workers/repository/process/lookup/filter.js');
const { api } = await import(root + '/modules/versioning/semver/index.js');
const { config } = await resolveConfigPresets(JSON.parse(readFileSync('renovate.json', 'utf8')), {});
const hub = 'images/orca-hub/context/Dockerfile';
const knowledge = '.github/workflows/update-knowledge-base.yml';
const publish = '.github/workflows/publish-coder-templates.yaml';

function dependency(manager, datasource, packageName, packageFile) {
  return { ...config, manager, datasource, packageName, depName: packageName, packageFile };
}

const coder = dependency('custom.regex', 'custom.coder-cli-releases', 'coder/coder', hub);
const orca = dependency('custom.regex', 'custom.orca-releases', 'stablyai/orca', 'coder/templates/orca-worker/scripts/start-orca.sh');
const codex = dependency('custom.regex', 'github-releases', 'openai/codex', 'coder/templates/orca-worker/main.tf');
const terraform = dependency('terraform', 'terraform-module', 'registry.coder.com/coder/git-config/coder');
const checkout = dependency('github-actions', 'github-tags', 'actions/checkout', knowledge);
const ubuntu = dependency('dockerfile', 'docker', 'ubuntu', hub);
const published = hours => new Date(Date.now() - hours * 3600000).toISOString();

async function check(dep, updateType, expected, releaseTimestamp = published(80)) {
  const result = await applyPackageRules({ ...dep, updateType, releaseTimestamp });
  assert.equal(result.automerge, expected, [dep.packageName, dep.packageFile, updateType].join(' '));
  if (expected) {
    assert.equal(result.automergeType, 'pr');
    assert.equal(result.automergeStrategy, 'squash');
    assert.equal(result.platformAutomerge, true);
  }
  return result;
}

for (const dep of [coder, orca, codex, terraform, checkout, { ...checkout, packageName: 'actions/upload-artifact' }]) {
  assert.equal((await applyPackageRules(dep)).separateMinorPatch, true);
  assert.equal((await check(dep, 'patch', true, null)).minimumReleaseAge ?? null, null);
  assert.equal((await check(dep, 'minor', true)).minimumReleaseAge, '3 days');
  await check(dep, 'minor', false, null);
  for (const type of ['major', 'digest', 'pinDigest']) await check(dep, type, false);
}

// Classify 0.x releases and test the age boundary at lookup time.
const lookup = { ...codex, currentVersion: '0.180.0', internalChecksFilter: 'strict' };
for (const [version, hours, pending] of [['0.180.1', 1, false], ['0.181.0', 71, true], ['0.181.0', 73, false]]) {
  const result = await filterInternalChecks(lookup, api, 'latest', [{ version, releaseTimestamp: published(hours) }]);
  assert.equal(result.pendingChecks, pending, version + ' at ' + hours + ' hours');
}
assert.equal(filterVersions(lookup, lookup.currentVersion, null, [{ version: '0.181.0-rc.1' }], api).length, 0);
const undated = await applyPackageRules({ ...terraform, updateType: 'minor' });
assert.equal(undated.automerge, false);
assert.equal(undated.minimumReleaseAge ?? null, null);

for (const dep of [
  dependency('custom.regex', 'github-releases', 'k3s-io/k3s'),
  dependency('custom.regex', 'custom.fission-releases', 'fission/fission'),
  dependency('flux', 'docker', 'postgres'),
  dependency('flux', 'github-tags', 'n8n-io/n8n-hosting'),
  { ...checkout, packageFile: publish },
  { ...checkout, packageName: 'other/action' },
  { ...checkout, packageFile: '.github/workflows/pr-validate-simple.yml' },
  { ...ubuntu, packageFile: 'images/colibri/context/Dockerfile' },
]) {
  for (const type of ['patch', 'minor', 'digest']) await check(dep, type, false);
}

assert.equal((await check(checkout, 'patch', true)).groupName, null);
assert.equal((await check({ ...checkout, packageFile: publish }, 'minor', false)).groupName, 'GitHub Actions releases');
assert.equal((await applyPackageRules({ ...checkout, packageFile: '.github/workflows/flux-bootstrap-guard.yml' })).enabled, false);
assert.equal((await check(ubuntu, 'digest', true)).bumpVersions[0].bumpType, 'patch');
await check(ubuntu, 'patch', false);
const calendar = dependency('custom.regex', 'docker', 'codercom/enterprise-node');
assert.equal((await check(calendar, 'minor', true, null)).minimumReleaseAge, null);
await check(calendar, 'major', false);
const claw = dependency('flux', 'docker', 'ghcr.io/openclaw/openclaw', 'apps/base/openclaw/openclaw-release.yaml');
assert.deepEqual((await check(claw, 'minor', true)).schedule, ['* * * * 1']);
await check(claw, 'digest', false);
console.log('Renovate policy checks passed');
