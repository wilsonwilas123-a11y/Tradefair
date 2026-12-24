const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..');
const scanRoots = [
  path.join(root, 'src', 'screens'),
  path.join(root, 'src', 'components'),
];
const screenFiles = [];

function visit(directory) {
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    const absolute = path.join(directory, entry.name);
    if (entry.isDirectory()) visit(absolute);
    else if (entry.isFile() && /\.tsx?$/.test(entry.name)) screenFiles.push(absolute);
  }
}

for (const directory of scanRoots) visit(directory);
screenFiles.push(path.join(root, 'App.tsx'));

const candidates = screenFiles.filter((file) => {
  const source = fs.readFileSync(file, 'utf8');
  return /<Text\b|<TextInput\b|Alert\.alert\(|accessibilityLabel=/.test(source);
});
const untranslatedFiles = candidates.filter((file) => {
  const source = fs.readFileSync(file, 'utf8');
  return !/\buseAppLocale\s*\(/.test(source) && !/\bLocalizedText\b/.test(source);
});

console.log(`Locale-aware screen/component files: ${candidates.length - untranslatedFiles.length}/${candidates.length}`);
if (untranslatedFiles.length) {
  console.log('Files with visible UI copy not yet wired to the locale provider:');
  untranslatedFiles.forEach((file) => console.log(` - ${path.relative(root, file).replace(/\\/g, '/')}`));
  process.exitCode = 1;
} else {
  console.log('All discovered screen/component copy is connected to the locale provider.');
}
