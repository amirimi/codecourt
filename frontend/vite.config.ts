import {createHash} from 'node:crypto'
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {gzipSync} from 'node:zlib'
import {build, type Plugin} from 'vite'
import {defineConfig} from 'vitest/config'
import react from '@vitejs/plugin-react'
import manifest from './runtime/pyodide.json' with {type: 'json'}

const root = fileURLToPath(new URL('.', import.meta.url))

async function bundle(entry: string, define: Record<string, string>): Promise<string> {
  const result = await build({
    configFile: false,
    logLevel: 'warn',
    define,
    build: {
      write: false,
      minify: true,
      target: 'es2022',
      lib: {entry: `${root}${entry}`, formats: ['iife'], name: 'licodeRuntime', fileName: () => 'bundle.js'},
    },
  })
  const outputs = Array.isArray(result) ? result : [result]
  for (const output of outputs) {
    if (!('output' in output)) continue
    const chunk = output.output.find((item) => item.type === 'chunk')
    if (chunk && chunk.type === 'chunk') return chunk.code
  }
  throw new Error(`Building ${entry} produced no script.`)
}

/**
 * Copies the pinned Pyodide files into the build, refusing any whose digest differs from the manifest, writes a
 * gzip copy of each, and builds the runner frame as one classic script with its Worker embedded.
 */
function runtimeBuild(): Plugin {
  return {
    name: 'licode-runtime',
    apply: 'build',
    async closeBundle() {
      const target = `${root}dist/runtime/pyodide/${manifest.version}/`
      mkdirSync(target, {recursive: true})
      for (const [name, expected] of Object.entries(manifest.files)) {
        const bytes = readFileSync(`${root}node_modules/pyodide/${name}`)
        const digest = createHash('sha256').update(bytes).digest('hex')
        if (digest !== expected.sha256 || bytes.length !== expected.bytes) {
          throw new Error(`${name} does not match runtime/pyodide.json. Expected ${expected.sha256}, found ${digest}.`)
        }
        writeFileSync(`${target}${name}`, bytes)
        writeFileSync(`${target}${name}.gz`, gzipSync(bytes, {level: 9}))
      }
      const worker = await bundle('src/runtime/workerEntry.ts', {})
      const frame = await bundle('src/runtime/frameEntry.ts', {WORKER_SOURCE: JSON.stringify(worker)})
      if (frame.includes('</script')) throw new Error('The runner frame script cannot be inlined.')
      writeFileSync(`${root}dist/runtime/frame.js`, frame)
    },
  }
}

export default defineConfig({
  plugins: [react(), runtimeBuild()],
  build: {
    sourcemap: 'hidden',
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/runtime': 'http://127.0.0.1:8000',
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    include: ['src/**/*.test.{ts,tsx}'],
  },
})
