#!/usr/bin/env node
/**
 * Creates the TWA (Trusted Web Activity) project non-interactively.
 * Fetches the live PWA manifest and generates the Android project.
 * Run from the build working directory (~/twa-build in CI).
 */

const path = require('path');
const fs   = require('fs');

// Locate @bubblewrap/core bundled with the globally installed CLI
function findBubblewrapCore() {
  const candidates = [
    // npm global (Linux/macOS)
    path.join(
      require('child_process').execSync('npm root -g').toString().trim(),
      '@bubblewrap/cli/node_modules/@bubblewrap/core'
    ),
    // When run inside the repo after local npm install
    path.join(__dirname, '../node_modules/@bubblewrap/cli/node_modules/@bubblewrap/core'),
    // Direct local install
    path.join(__dirname, '../node_modules/@bubblewrap/core'),
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  throw new Error('Could not locate @bubblewrap/core. Run: npm install -g @bubblewrap/cli');
}

async function main() {
  const corePath = findBubblewrapCore();
  const { TwaManifest, TwaGenerator, ConsoleLog, BufferedLog } = require(corePath);

  const MANIFEST_URL = 'https://al-berro.vercel.app/manifest.webmanifest';
  const OUTPUT_DIR   = process.argv[2] || '.';
  const KEYSTORE_PATH = process.env.KEYSTORE_PATH || path.resolve(OUTPUT_DIR, 'android.keystore');
  const SDK_PATH      = process.env.ANDROID_SDK_ROOT || process.env.ANDROID_HOME || '';
  const JDK_PATH      = process.env.JAVA_HOME || '';

  console.log(`[setup-twa] Fetching manifest from ${MANIFEST_URL} ...`);
  let twaManifest = await TwaManifest.fromWebManifest(MANIFEST_URL);

  // Override with project-specific settings
  twaManifest.packageId   = 'lat.tiendaya.alberro';
  twaManifest.name        = 'Nos Fuimos Al Berro';
  twaManifest.launcherName = 'Al Berro';
  twaManifest.orientation = 'portrait';
  twaManifest.signingKey  = { path: KEYSTORE_PATH, alias: 'alberro' };
  twaManifest.appVersionCode = 1;
  twaManifest.appVersionName = '1.0.0';
  twaManifest.fallbackType = 'customtabs';
  twaManifest.enableNotifications = false;
  twaManifest.isChromeOSOnly = false;
  twaManifest.isMetaQuest   = false;
  twaManifest.alphaDependencies = { enabled: false };
  twaManifest.fingerprints  = [{
    value: '9F:7F:66:AE:2C:D4:5E:65:8D:C2:EA:91:B5:4C:48:9B:46:47:84:43:15:83:48:A0:DF:D8:D7:D6:9B:1D:C7:9B'
  }];

  // Apply theme colors (Color class from the 'color' npm package)
  const Color = require(path.join(corePath, '../../color'));
  twaManifest.themeColor              = new Color('#09040e');
  twaManifest.themeColorDark          = new Color('#09040e');
  twaManifest.navigationColor         = new Color('#000000');
  twaManifest.navigationColorDark     = new Color('#000000');
  twaManifest.navigationDividerColor  = new Color('#000000');
  twaManifest.navigationDividerColorDark = new Color('#000000');
  twaManifest.backgroundColor         = new Color('#09040e');

  // SDK / JDK paths are stored in the bubblewrap config, not twa-manifest.json
  // They are picked up via ANDROID_SDK_ROOT and JAVA_HOME env vars by bubblewrap build

  console.log('[setup-twa] Saving twa-manifest.json ...');
  await twaManifest.saveToFile(path.join(OUTPUT_DIR, 'twa-manifest.json'));

  console.log('[setup-twa] Generating Android project files ...');
  const log = new BufferedLog(new ConsoleLog('TWA'));
  const generator = new TwaGenerator();
  await generator.createTwaProject(OUTPUT_DIR, twaManifest, log, (cur, tot) => {
    process.stdout.write(`\r  ${Math.round((cur / tot) * 100)}%`);
  });
  process.stdout.write('\n');
  log.flush();

  console.log('[setup-twa] Done. Android project created at:', OUTPUT_DIR);
}

main().catch(err => {
  console.error('[setup-twa] FAILED:', err.message);
  process.exit(1);
});
