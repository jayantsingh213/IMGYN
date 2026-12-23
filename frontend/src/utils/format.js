export function formatBytes(bytes) { if (bytes < 1024) return `${bytes} B`; if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(0)} KB`; return `${(bytes / 1024 ** 2).toFixed(1)} MB` }
export function createId() { return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}` }
export function downloadText(filename, contents, type = 'text/plain') { const link = document.createElement('a'); link.href = URL.createObjectURL(new Blob([contents], { type })); link.download = filename; link.click(); URL.revokeObjectURL(link.href) }

function crc32(bytes) {
  let crc = 0xffffffff
  for (const byte of bytes) { crc ^= byte; for (let bit = 0; bit < 8; bit += 1) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1)) }
  return (crc ^ 0xffffffff) >>> 0
}

export function downloadZip(filename, entries) {
  const encoder = new TextEncoder(); const locals = []; const central = []; let offset = 0
  const header = (size) => new Uint8Array(size)
  entries.forEach(({ name, bytes }) => {
    const nameBytes = encoder.encode(name); const crc = crc32(bytes)
    const local = header(30 + nameBytes.length); const localView = new DataView(local.buffer)
    localView.setUint32(0, 0x04034b50, true); localView.setUint16(4, 20, true); localView.setUint16(6, 0x0800, true); localView.setUint16(8, 0, true); localView.setUint32(14, crc, true); localView.setUint32(18, bytes.length, true); localView.setUint32(22, bytes.length, true); localView.setUint16(26, nameBytes.length, true); local.set(nameBytes, 30)
    const directory = header(46 + nameBytes.length); const view = new DataView(directory.buffer)
    view.setUint32(0, 0x02014b50, true); view.setUint16(4, 20, true); view.setUint16(6, 20, true); view.setUint16(8, 0x0800, true); view.setUint16(10, 0, true); view.setUint32(16, crc, true); view.setUint32(20, bytes.length, true); view.setUint32(24, bytes.length, true); view.setUint16(28, nameBytes.length, true); view.setUint32(42, offset, true); directory.set(nameBytes, 46)
    locals.push(local, bytes); central.push(directory); offset += local.length + bytes.length
  })
  const centralSize = central.reduce((sum, part) => sum + part.length, 0); const end = header(22); const endView = new DataView(end.buffer)
  endView.setUint32(0, 0x06054b50, true); endView.setUint16(8, entries.length, true); endView.setUint16(10, entries.length, true); endView.setUint32(12, centralSize, true); endView.setUint32(16, offset, true)
  const link = document.createElement('a'); link.href = URL.createObjectURL(new Blob([...locals, ...central, end], { type: 'application/zip' })); link.download = filename; link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 1500)
}
