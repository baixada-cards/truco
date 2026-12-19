// Exercise the parallel asset traffic of a cold browser visit.
const origin = new URL(process.argv[2]).origin
async function download(path, type) {
  const response = await fetch(origin + path, { signal: AbortSignal.timeout(30000) })
  if (!response.ok || !response.headers.get('content-type')?.includes(type)) {
    throw new Error(`Unexpected response for ${path} (HTTP ${response.status})`)
  }
  const body = await response.arrayBuffer()
  if (!body.byteLength) throw new Error(`Empty response for ${path}`)
  return body
}

const html = new TextDecoder().decode(await download('/en', 'text/html'))
const paths = [...new Set(Array.from(
  html.matchAll(/(?:src|href)="(\/_next\/static\/[^"]+?\.(?:js|css)(?:\?[^"]*)?)"/g),
  match => match[1]
))]
if (!paths.some(p => p.includes('.js')) || !paths.some(p => p.includes('.css'))) {
  throw new Error('Missing scripts or styles in the launcher')
}
for (let i = 0; i < paths.length; i += 16) {
  await Promise.all(paths.slice(i, i + 16).map(path =>
    download(path, path.includes('.css') ? 'text/css' : 'javascript')))
}
await download('/offline/engine.wasm', 'application/wasm')
console.log(`Verified ${paths.length} launcher assets and the offline engine`)
