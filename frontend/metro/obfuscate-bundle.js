/**
 * Release bundle obfuscation (javascript-obfuscator), applied to the
 * assembled, already-minified bundle — after terser, before Hermes.
 *
 * Why not per-module (transform worker): Expo's optimize path defers
 * module wrapping to the serializer's reconcile plugin. Returning
 * code-only transform output skips that wrapping, so the serializer's
 * define-call parameter insertion lands inside the obfuscator's
 * string-array machinery — the shipped bundle contained
 * `return _0x5d0c(,832,[833,...])`, invalid JS rejected by both V8 and
 * hermesc (verified empirically; reproduced with terser compress fully
 * disabled, ruling the minifier out). Obfuscating the assembled bundle
 * avoids module boundaries entirely: one string array, one rotation
 * pass, applied to code terser already renamed.
 *
 * Two seams, because Expo's export pipeline has two exits:
 *  1. Bytecode (production Android/iOS export): Chunk.js converts the
 *     JS string to .hbc via hermesArtifacts →
 *     exportHermes.buildHermesBundleAsync. That module is lazily
 *     required at first use, so installing a wrapper in the require
 *     cache at config-load time (installHermesObfuscation) intercepts
 *     the exact { code, map, minify } payload hermesc will consume.
 *  2. Plain JS output (--no-bytecode, web): artifacts reach the
 *     outermost customSerializer as strings; wrapSerializer obfuscates
 *     those. In bytecode mode this seam sees Buffer sources and passes
 *     them through untouched (seam 1 already did the work) — no double
 *     obfuscation.
 *
 * Scope: the WHOLE release bundle (app code + dependencies) — no
 * per-file boundary remains at this stage. Globals are never renamed
 * and Metro runtime names are reserved, so __d registration, lazy
 * requires and the Hermes prelude keep their exact shape. String
 * literals everywhere (URLs, header names, error text) become
 * rc4-encoded array entries with decode-on-first-use caching: a static
 * strings-dump of the .hbc shows ciphertext for application strings.
 *
 * Options rationale (measured on this repo's bundle, hermesc -O):
 *  - compact: false. With compact output, hermesc's benign
 *    "variable was not declared" warnings (33, identical to stock —
 *    legitimate globals like Promise/Intl) re-print megabyte-long
 *    source lines: 132MB of stderr per build, buffered by the CLI's
 *    spawn. Non-compact output keeps lines short (log ≈ 0 MB) and was
 *    the fastest hermesc variant despite the larger JS.
 *  - controlFlowFlattening: true @ 0.25. Compiles cleanly with the
 *    stock warning profile. At 0.5 with dead-code injection the .hbc
 *    grew +192% and hermesc emitted 16,861 undeclared-variable
 *    warnings — deadCodeInjection is therefore OFF (not proven safe),
 *    CFF kept mild. Revisit only with a device benchmark.
 *  - Source maps are dropped on the bytecode seam (map: null):
 *    obfuscation rewrites positions wholesale, so a composed map would
 *    be fiction. Obfuscated release builds accept degraded crash
 *    symbolication. Plain-JS artifacts keep whatever map the
 *    serializer produced, likewise stale after obfuscation.
 *
 * Measured deltas (sandbox, linux x64 hermesc; see
 * docs/SECURITY_AND_SCALING.md for the full table):
 *  stock:          JS 3.25MB → .hbc 4.69MB, hermesc 11s
 *  strings only:   JS 11.63MB → .hbc 8.13MB (+73%), hermesc 14s
 *  + CFF 0.25:     .hbc ≈ 9.7MB (+106% vs stock), hermesc ≈ 19s
 * Obfuscation itself takes ~30–50s of build time. Runtime startup cost
 * (rotation pass + lazy RC4 decode + CFF dispatch) is NOT measured
 * here — no device/emulator in CI; use
 * frontend/scripts/benchmark-cold-start.sh on a low-end device before
 * enabling in a release you care about.
 *
 * Gating: only when TF_OBFUSCATE=1 (production EAS profile sets it)
 * AND the bundle is non-dev. Kill switch: build without TF_OBFUSCATE=1
 * — the stock pipeline runs byte-for-byte untouched.
 */

/**
 * @type {import('javascript-obfuscator').ObfuscatorOptions}
 */
const OBFUSCATOR_OPTIONS = {
  target: 'browser',
  // Non-compact output: see rationale above (hermesc warning volume).
  compact: false,
  stringArray: true,
  stringArrayEncoding: ['rc4'],
  stringArrayThreshold: 1,
  stringArrayShuffle: true,
  rotateStringArray: true,
  stringArrayWrappersCount: 1,
  controlFlowFlattening: true,
  controlFlowFlatteningThreshold: 0.25,
  // OFF, deliberately: at threshold 0.2 (with CFF 0.5) hermesc reported
  // 16,861 undeclared-variable warnings vs 33 stock — not proven safe
  // under Hermes. See header.
  deadCodeInjection: false,
  numbersToExpressions: false,
  simplify: true,
  renameGlobals: false,
  selfDefending: false,
  debugProtection: false,
  unicodeEscapeSequence: false,
  transformObjectKeys: false,
  splitStrings: false,
  reservedNames: [
    '__d',
    '__r',
    'require',
    'module',
    'exports',
    'global',
    'globalThis',
    'HermesInternal',
    'nativeRequire',
    'process',
    'queueMicrotask',
    'registerSegment',
  ],
};

/**
 * Whether this serializer invocation should obfuscate. Exported for tests.
 */
function shouldObfuscate(options, env = process.env) {
  if (env.TF_OBFUSCATE !== '1') return false;
  if (options && options.dev === true) return false;
  return true;
}

function obfuscateBundleCode(code) {
  // Required lazily: pass-through builds must not pay the load cost (and
  // must keep working if the devDependency is ever pruned).
  const { obfuscate } = require('javascript-obfuscator');
  return obfuscate(code, OBFUSCATOR_OPTIONS).getObfuscatedCode();
}

/**
 * Wrap config.serializer.customSerializer so plain-JS release artifacts
 * are obfuscated after Metro's serialization (which includes terser
 * minification in release). Handles the return shapes Metro/Expo use
 * (string, { code, map }, and Expo's { artifacts[] } protocol);
 * anything else — including Buffer (.hbc) sources already handled by
 * the Hermes seam — passes through untouched.
 */
function wrapSerializer(config) {
  const serializer = config.serializer || (config.serializer = {});
  const original = serializer.customSerializer;
  if (typeof original !== 'function') {
    throw new Error(
      'TF_OBFUSCATE=1 but no default customSerializer to wrap — ' +
        'refusing to guess the serializer contract. Unset TF_OBFUSCATE to build stock.',
    );
  }
  serializer.customSerializer = async (entryFile, prepend, graph, options) => {
    const result = await original(entryFile, prepend, graph, options);
    if (!shouldObfuscate(options)) return result;
    if (typeof result === 'string') {
      return obfuscateBundleCode(result);
    }
    if (result && typeof result.code === 'string') {
      return { ...result, code: obfuscateBundleCode(result.code) };
    }
    // Expo's artifact protocol (SDK 58): { artifacts: [{ type: 'js',
    // filename, source, ... }], assets }. The bundle JS rides in
    // artifact.source (string, or { code, map }); in bytecode mode it
    // is already a Buffer and is left alone.
    if (result && Array.isArray(result.artifacts)) {
      const artifacts = result.artifacts.map((artifact) => {
        if (!artifact || artifact.type !== 'js') return artifact;
        if (typeof artifact.source === 'string') {
          return { ...artifact, source: obfuscateBundleCode(artifact.source) };
        }
        if (artifact.source && typeof artifact.source.code === 'string') {
          return {
            ...artifact,
            source: { ...artifact.source, code: obfuscateBundleCode(artifact.source.code) },
          };
        }
        return artifact;
      });
      return { ...result, artifacts };
    }
    return result;
  };
  return config;
}

let hermesObfuscationInstalled = false;

/**
 * Bytecode seam: wrap @expo/metro-config's exportHermes module in the
 * require cache so the bundle code hermesc receives is obfuscated
 * first. hermesArtifacts lazily requires exportHermes at first use
 * (and captures the function reference then), and metro.config.js runs
 * before any bundling — so installing here is effective. Idempotent.
 *
 * The source map is dropped (map: null): post-obfuscation positions no
 * longer correspond to it (see header). The `minify` flag is preserved
 * — it only toggles hermesc -O inside exportHermes, and our measured
 * numbers are with -O.
 */
function installHermesObfuscation() {
  if (hermesObfuscationInstalled) return;
  const exportHermesPath = require.resolve(
    '@expo/metro-config/build/serializer/exportHermes',
  );
  const realBuild = require(exportHermesPath).buildHermesBundleAsync;
  if (typeof realBuild !== 'function') {
    throw new Error(
      'TF_OBFUSCATE=1 but @expo/metro-config exportHermes.buildHermesBundleAsync ' +
        'is missing — refusing to guess the Hermes seam. Unset TF_OBFUSCATE to build stock.',
    );
  }
  require.cache[exportHermesPath].exports = {
    buildHermesBundleAsync: async (options) => {
      if (process.env.TF_OBFUSCATE !== '1' || !options || typeof options.code !== 'string') {
        return realBuild(options);
      }
      return realBuild({
        ...options,
        code: obfuscateBundleCode(options.code),
        map: null,
      });
    },
  };
  hermesObfuscationInstalled = true;
}

module.exports = {
  wrapSerializer,
  installHermesObfuscation,
  shouldObfuscate,
  obfuscateBundleCode,
  OBFUSCATOR_OPTIONS,
};
