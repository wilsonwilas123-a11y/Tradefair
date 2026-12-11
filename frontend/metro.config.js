const { getDefaultConfig } = require('expo/metro-config');
const path = require('path');

const config = getDefaultConfig(__dirname);

config.resolver.assetExts.push('png', 'jpg', 'jpeg', 'svg', 'gif', 'webp');
config.resolver.sourceExts.push('cjs', 'mjs');

config.resolver.alias = {
  '@theme': path.resolve(__dirname, 'src/theme'),
  '@components': path.resolve(__dirname, 'src/components'),
  '@screens': path.resolve(__dirname, 'src/screens'),
  '@utils': path.resolve(__dirname, 'src/utils'),
  '@types': path.resolve(__dirname, 'src/types'),
  '@constants': path.resolve(__dirname, 'src/constants'),
  '@services': path.resolve(__dirname, 'src/services'),
  '@assets': path.resolve(__dirname, 'src/assets'),
};

module.exports = config;
