// Optional isolated QMD lexical ranking. Input is a dedicated authorized
// directory of SAM/1 notes and one or more plain queries. No global collection.
import { resolve, join } from 'node:path'
import { tmpdir } from 'node:os'
import { pathToFileURL } from 'node:url'
import { mkdtemp, rm, readdir, readFile, mkdir, writeFile } from 'node:fs/promises'
import { performance } from 'node:perf_hooks'

const [directory, ...queries] = process.argv.slice(2)
if (!directory || !queries.length) throw Error('Expected scope folder and queries')
const sdk = process.env.SAM_QMD_SDK
const { createStore } = await import(sdk ? pathToFileURL(resolve(sdk)).href : '@tobilu/qmd')
const temp = await mkdtemp(join(tmpdir(), 'sam-rank-'))
try {
  const docs = join(temp, 'docs')
  await mkdir(docs)
  const ids = new Map()
  for (const entry of await readdir(directory, {withFileTypes: true})) {
    if (!entry.isFile() || !entry.name.endsWith('.md')) continue
    if (entry.name.includes('.sync-conflict-')) throw Error('Resolve conflicting copies first')
    const text = await readFile(join(directory, entry.name), 'utf8')
    if (!text.trimStart().startsWith('# SAM/1')) throw Error('Expected SAM/1 notes')
    for (const block of text.split(/\r?\n## /).slice(1)) {
      const id = block.split(/\r?\n/)[0].trim()
      if (!/^[\w-]+$/.test(id)) throw Error('Bad record ID')
      const name = 'r' + ids.size
      ids.set(name, id)
      await writeFile(join(docs, name + '.md'), '# ' + block)
    }
  }
  const store = await createStore({
    dbPath: join(temp, 'test.sqlite'),
    config: {collections: {sam: {path: docs, pattern: '**/*.md'}}}
  })
  try {
    await store.update({collections: ['sam']})
    const result = []
    for (const query of queries) {
      const start = performance.now()
      const rows = await store.searchLex(query, {collection: 'sam', limit: 20})
      const ranked = rows.map(r => ids.get(r.displayPath.split('/').pop().replace(/\.md$/, '')))
      if (ranked.includes(undefined)) throw Error('Unexpected index path')
      result.push({ranked, ms: performance.now() - start})
    }
    console.log(JSON.stringify(queries.length === 1 ? result[0].ranked : result))
  } finally { await store.close() }
} finally { await rm(temp, {recursive: true, force: true}) }
