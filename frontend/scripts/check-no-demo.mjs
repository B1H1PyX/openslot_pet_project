// Fails if the production bundle (dist/) contains any code from the demo mock.
// The demo is meant for the static GitHub Pages build only (npm run build:demo).
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'

const MARKERS = ['openslot-demo-db', 'demoFetch', '/api/demo/']

function* files(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) yield* files(path)
    else if (/\.(js|css|html)$/.test(name)) yield path
  }
}

const hits = []
for (const path of files('dist')) {
  const text = readFileSync(path, 'utf8')
  for (const marker of MARKERS) if (text.includes(marker)) hits.push(`${path}: ${marker}`)
}
if (hits.length) {
  console.error('Demo code leaked into the production bundle:\n' + hits.join('\n'))
  process.exit(1)
}
console.log('OK: production bundle has no demo code.')
