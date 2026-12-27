// Check what a fresh browser receives through the deployed, same-origin routes.
// The build already checks every compressed file against this signed-off pin.
import { createHash } from 'node:crypto'
import assert from 'node:assert/strict'

const [base, pin] = process.argv.slice(2)
const origin = new URL(base).origin
const digest = bytes => createHash('sha256').update(new Uint8Array(bytes)).digest('hex')

async function read(path, mime) {
  const response = await fetch(origin + path, { redirect: 'error', signal: AbortSignal.timeout(45_000) })
  assert.equal(response.status, 200, path)
  assert.ok(response.headers.get('content-type')?.includes(mime), path)
  return response
}

const page = await read('/en/lab/study/locks', 'text/html')
assert.equal(page.headers.get('cross-origin-opener-policy'), 'same-origin')
assert.equal(page.headers.get('cross-origin-embedder-policy'), 'require-corp')
await page.arrayBuffer()

const api = '/api/study/opening/'
const manifest = await (await read(api + 'release.json', 'application/json')).arrayBuffer()
assert.equal(digest(manifest), pin)
const data = JSON.parse(new TextDecoder().decode(manifest))
assert.equal(data.format, 'locks-0-0-six-v2')
for (const [file, mime] of [[data.worker, 'javascript'], [data.module, 'application/wasm'],
  [data.catalog, 'application/json']]) {
  const bytes = await (await read(api + file, mime)).arrayBuffer()
  assert.equal(digest(bytes), file.split('.')[0])
  if (file === data.module) assert.ok(WebAssembly.validate(bytes))
}

// Exercise Brotli decoding on the index, warm strategy and largest game chunk.
const largest = data.assets.reduce((a, b) => a.bytes > b.bytes ? a : b)
for (const { file, size } of [data.index, data.warm, largest]) {
  const res = await read(api + file, 'application/octet-stream')
  assert.equal(res.headers.get('content-encoding'), 'br')
  assert.equal((await res.arrayBuffer()).byteLength, size, file)
}
console.log('Verified node locking isolation, manifest, worker, WASM, catalog and Brotli delivery')
