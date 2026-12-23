import test from 'node:test'
import assert from 'node:assert/strict'
import { createBatchConnection, parseBatchEvent, reconnectDelay, reduceBatchEvent } from '../src/services/batchEvents.js'

const batchId = 'batch-123'
const event = (type, data = {}) => ({ type, batch_id: batchId, timestamp: '2026-12-23T12:00:00+00:00', data })

class FakeTimers {
  nextId = 1
  now = 0
  tasks = new Map()
  setTimeout(callback, delay = 0) {
    const id = this.nextId++
    this.tasks.set(id, { callback, at: this.now + delay })
    return id
  }
  clearTimeout(id) { this.tasks.delete(id) }
  async advance(milliseconds) {
    const target = this.now + milliseconds
    while (true) {
      const next = [...this.tasks.entries()].sort((left, right) => left[1].at - right[1].at)[0]
      if (!next || next[1].at > target) break
      this.tasks.delete(next[0])
      this.now = next[1].at
      next[1].callback()
      await Promise.resolve()
    }
    this.now = target
    await Promise.resolve()
  }
}

class FakeSocket {
  static instances = []
  constructor(url) { this.url = url; this.readyState = 0; this.closed = false; FakeSocket.instances.push(this) }
  open() { this.readyState = 1; this.onopen?.() }
  message(value) { this.onmessage?.({ data: typeof value === 'string' ? value : JSON.stringify(value) }) }
  disconnect() { this.readyState = 3; this.onclose?.() }
  close() { this.closed = true; this.readyState = 3; this.onclose?.() }
}

test('parses only well-formed events for the subscribed batch', () => {
  assert.equal(parseBatchEvent(JSON.stringify(event('batch_progress')), batchId)?.type, 'batch_progress')
  assert.equal(parseBatchEvent('{bad json', batchId), null)
  assert.equal(parseBatchEvent(event('batch_progress'), 'another-batch'), null)
  assert.equal(parseBatchEvent(event('unknown'), batchId), null)
  assert.equal(parseBatchEvent({ ...event('batch_progress'), timestamp: 'yesterday' }, batchId), null)
})

test('reduces live progress and image status events into actual state', () => {
  const initial = { images: [{ image_id: 'img-1', status: 'pending' }], progress_percent: 0 }
  const progress = reduceBatchEvent(initial, event('batch_progress', { progress_percent: 50, completed_images: 1 }))
  assert.equal(progress.progress_percent, 50)
  const image = reduceBatchEvent(progress, event('image_completed', { image_id: 'img-1', status: 'completed', output_filename: 'out.png' }))
  assert.equal(image.images[0].status, 'completed')
  assert.equal(image.images[0].output_filename, 'out.png')
  assert.equal(reduceBatchEvent(image, event('batch_completed', { status: 'partially_failed' })).status, 'partially_failed')
})

test('opens one socket, parses frames, and closes on cleanup', () => {
  FakeSocket.instances = []
  const received = []
  const states = []
  const client = createBatchConnection({ batchId, url: 'ws://test/ws/batch-123', WebSocketImpl: FakeSocket, timers: new FakeTimers(), onEvent: (item) => received.push(item), onState: (state) => states.push(state) })
  client.start()
  client.start()
  assert.equal(FakeSocket.instances.length, 1)
  const socket = FakeSocket.instances[0]
  socket.open()
  socket.message(event('batch_progress', { progress_percent: 37 }))
  socket.message({ ...event('batch_progress'), batch_id: 'other' })
  assert.equal(client.getState(), 'connected')
  assert.equal(received.length, 1)
  assert.equal(received[0].data.progress_percent, 37)
  client.stop()
  assert.equal(socket.closed, true)
  assert.equal(client.getState(), 'stopped')
  assert.deepEqual(states.slice(0, 2), ['connecting', 'connected'])
})

test('uses bounded exponential reconnection and falls back to REST polling', async () => {
  FakeSocket.instances = []
  const timers = new FakeTimers()
  let polls = 0
  const client = createBatchConnection({ batchId, url: 'ws://test/ws/batch-123', WebSocketImpl: FakeSocket, timers, poll: () => { polls += 1 } })
  client.start()
  for (let attempt = 1; attempt <= 5; attempt += 1) {
    FakeSocket.instances.at(-1).disconnect()
    assert.equal(client.getState(), 'reconnecting')
    assert.equal(reconnectDelay(attempt), Math.min(1000 * (2 ** (attempt - 1)), 10000))
    await timers.advance(reconnectDelay(attempt))
  }
  FakeSocket.instances.at(-1).disconnect()
  assert.equal(client.getState(), 'polling')
  await timers.advance(0)
  assert.equal(polls, 1)
  await timers.advance(2000)
  assert.equal(polls, 2)
  client.stop()
  assert.equal(timers.tasks.size, 0)
})

test('immediately polls when WebSockets are unavailable and stops polling on cleanup', async () => {
  const timers = new FakeTimers()
  let polls = 0
  const client = createBatchConnection({ batchId, url: 'ws://test/ws/batch-123', WebSocketImpl: null, timers, poll: () => { polls += 1 } })
  client.start()
  assert.equal(client.getState(), 'polling')
  await timers.advance(0)
  assert.equal(polls, 1)
  client.stop()
  await timers.advance(5000)
  assert.equal(polls, 1)
})
