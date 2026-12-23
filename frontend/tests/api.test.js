import test from 'node:test'
import assert from 'node:assert/strict'
import { ApiError, batchZipUrl, createBatch, getBatch, getConfig, imageResultUrl, listBatches } from '../src/services/api.js'

function withFetch(implementation, callback) {
  const previous = globalThis.fetch
  globalThis.fetch = implementation
  return Promise.resolve().then(callback).finally(() => { globalThis.fetch = previous })
}

test('loads backend configuration, batch list, and combined batch/image status', async () => {
  await withFetch(async (url) => {
    if (String(url).endsWith('/config')) return { ok: true, json: async () => ({ max_workers: 4 }) }
    if (String(url).endsWith('/batches')) return { ok: true, json: async () => ({ batches: [{ batch_id: 'b1' }] }) }
    if (String(url).endsWith('/batches/b1/images')) return { ok: true, json: async () => ({ images: [{ image_id: 'i1', status: 'completed' }] }) }
    return { ok: true, json: async () => ({ batch_id: 'b1', status: 'completed' }) }
  }, async () => {
    assert.deepEqual(await getConfig(), { max_workers: 4 })
    assert.deepEqual(await listBatches(), [{ batch_id: 'b1' }])
    assert.deepEqual(await getBatch('b1'), { batch_id: 'b1', status: 'completed', images: [{ image_id: 'i1', status: 'completed' }] })
  })
})

test('sends actual files and ordered transformation configuration as multipart data', async () => {
  let observed
  await withFetch(async (_url, options) => {
    observed = options
    return { ok: true, json: async () => ({ batch_id: 'created' }) }
  }, async () => {
    const image = new Blob(['image bytes'], { type: 'image/png' })
    const response = await createBatch([image], [{ type: 'grayscale' }, { type: 'resize', width: 8, height: 8 }], 'Campaign')
    assert.equal(response.batch_id, 'created')
    assert.equal(observed.method, 'POST')
    assert.equal(observed.body.get('batch_name'), 'Campaign')
    assert.deepEqual(JSON.parse(observed.body.get('transformations')), [{ type: 'grayscale' }, { type: 'resize', width: 8, height: 8 }])
    assert.equal(observed.body.getAll('files').length, 1)
  })
})

test('surfaces API errors and builds download URLs for result controls', async () => {
  await withFetch(async () => ({ ok: false, status: 422, json: async () => ({ error: { message: 'Bad transformation', code: 'invalid_input' } }) }), async () => {
    await assert.rejects(getConfig(), (error) => error instanceof ApiError && error.status === 422 && error.message === 'Bad transformation')
  })
  assert.equal(batchZipUrl('batch/1'), '/api/v1/batches/batch%2F1/download')
  assert.equal(imageResultUrl('batch 1', 'image 1'), '/api/v1/batches/batch%201/images/image%201')
})

test('explains when the frontend host returns HTML instead of a backend API response', async () => {
  await withFetch(async () => ({
    ok: true,
    status: 200,
    headers: { get: () => 'text/html; charset=utf-8' },
  }), async () => {
    await assert.rejects(getConfig(), (error) => error instanceof ApiError
      && error.code === 'api_origin_misconfigured'
      && error.message.includes('VITE_API_BASE_URL'))
  })
})
