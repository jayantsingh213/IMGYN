import test from 'node:test'
import assert from 'node:assert/strict'
import { buildTransformationConfig, inspectUploads, validatePipeline } from '../src/utils/batchConfig.js'

const file = (name, type, size) => ({ name, type, size })

test('upload inspection enforces backend formats, byte limits, and count limits', () => {
  const config = { allowed_formats: ['JPEG', 'PNG'], max_upload_bytes: 10, max_files_per_batch: 2 }
  const current = [file('existing.png', 'image/png', 3)]
  const inspected = inspectUploads([
    file('ok.jpg', 'image/jpeg', 9),
    file('oversized.png', 'image/png', 11),
    file('vector.svg', 'image/svg+xml', 4),
  ], config, current)
  assert.deepEqual(inspected.accepted.map((item) => item.name), ['ok.jpg'])
  assert.deepEqual(inspected.rejected.map((item) => item.reason), ['size', 'format'])
  assert.equal(inspected.exceedsLimit, false)
  assert.equal(inspectUploads([file('one.png', 'image/png', 1), file('two.png', 'image/png', 1)], config, current).exceedsLimit, true)
})

test('pipeline conversion keeps enabled execution order and numeric parameter types', () => {
  const converted = buildTransformationConfig([
    { type: 'Resize', enabled: true, width: '800', height: '600', fit: 'contain' },
    { type: 'Grayscale', enabled: false },
    { type: 'Gaussian Blur', enabled: true, radius: '2.5' },
  ])
  assert.deepEqual(converted, [
    { type: 'resize', width: 800, height: 600, fit: 'contain' },
    { type: 'gaussian_blur', radius: 2.5 },
  ])
})

test('pipeline validation rejects NaN and out-of-range settings', () => {
  const errors = validatePipeline([
    { id: 'resize', type: 'Resize', width: 'NaN', height: '16001' },
    { id: 'blur', type: 'Gaussian Blur', radius: 'NaN' },
    { id: 'watermark', type: 'Watermark', text: '  ' },
  ])
  assert.deepEqual(Object.keys(errors).sort(), ['blur', 'resize', 'watermark'])
})
