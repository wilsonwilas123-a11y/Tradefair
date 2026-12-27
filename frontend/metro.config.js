const { getDefaultConfig } = require('expo/metro-config');
const path = require('path');

const config = getDefaultConfig(__dirname);

// Release obfuscation (see metro/obfuscate-bundle.js for the full
// rationale): when TF_OBFUSCATE=1 (production EAS profile sets it), the
// assembled release bundle is obfuscated after minification, before
// Hermes compilation. Unset = the stock Expo pipeline, byte-for-byte.
if (process.env.TF_OBFUSCATE === '1') {
  const { wrapSerializer, installHermesObfuscation } = require('./metro/obfuscate-bundle');
  // Plain-JS artifacts (web / --no-bytecode) via the serializer seam;
  // bytecode (.hbc) via the exportHermes seam. See that file's header
  // for why per-module transform-time obfuscation is not used.
  wrapSerializer(config);
  installHermesObfuscation();
}

config.resolver.resolveRequest = (context, moduleName, platform) => {
  if (platform === 'web' && moduleName === 'react-native-google-mobile-ads') {
    return {
      filePath: path.resolve(__dirname, 'web-ads-mock.js'),
      type: 'sourceFile',
    };
  }
  return context.resolveRequest(context, moduleName, platform);
};

module.exports = config;
