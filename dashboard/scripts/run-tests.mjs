// `npm test`: run every src/**/*.test.js with Node's built-in test runner.
// A wrapper (not `node --test src/`) so extra CLI flags from CI, such as
// `-- --watchAll=false`, are ignored instead of breaking the run, and so it
// works the same on Node 20 and 22.
import { spawnSync } from 'node:child_process'
import { readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'

function collect(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name)
    if (statSync(p).isDirectory()) return collect(p)
    return name.endsWith('.test.js') ? [p] : []
  })
}

const files = collect('src').sort()
if (files.length === 0) {
  console.error('no test files found under src/')
  process.exit(1)
}
const result = spawnSync(process.execPath, ['--test', ...files], { stdio: 'inherit' })
process.exit(result.status ?? 1)
