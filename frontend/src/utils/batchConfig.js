const typeNames = {
  Resize: 'resize',
  Grayscale: 'grayscale',
  'Gaussian Blur': 'gaussian_blur',
  Compression: 'compression',
  'Format Conversion': 'format_conversion',
  Watermark: 'watermark',
}

export function inspectUploads(fileList, config, currentFiles = []) {
  const files = Array.from(fileList || [])
  const allowed = new Set((config?.allowed_formats || []).map((format) => String(format).toUpperCase()))
  const maxBytes = config?.max_upload_bytes ?? 20 * 1024 * 1024
  const maxFiles = config?.max_files_per_batch ?? 50
  const accepted = []
  const rejected = []
  for (const file of files) {
    const format = file.type?.split('/')[1]?.toUpperCase().replace('JPG', 'JPEG')
    const supported = file.type?.startsWith('image/') && (!allowed.size || allowed.has(format))
    if (!supported || file.size > maxBytes) {
      rejected.push({ file, reason: !supported ? 'format' : 'size' })
      continue
    }
    if (!currentFiles.some((existing) => existing.name === file.name && existing.size === file.size)) accepted.push(file)
  }
  const exceedsLimit = currentFiles.length + accepted.length > maxFiles
  return { accepted: exceedsLimit ? [] : accepted, rejected, exceedsLimit, maxFiles }
}

export function buildTransformationConfig(pipeline) {
  return pipeline.filter((step) => step.enabled !== false).map((step) => {
    const type = typeNames[step.type]
    if (!type) throw new Error(`Unsupported transformation: ${step.type}`)
    if (step.type === 'Resize') return { type, width: Number(step.width), height: Number(step.height), fit: step.fit }
    if (step.type === 'Gaussian Blur') return { type, radius: Number(step.radius) }
    if (step.type === 'Compression') return { type, quality: Number(step.quality) }
    if (step.type === 'Format Conversion') return { type, format: step.format }
    if (step.type === 'Watermark') return { type, text: step.text, position: step.position, opacity: Number(step.opacity) / 100 }
    return { type }
  })
}

export function validatePipeline(pipeline) {
  const errors = {}
  pipeline.forEach((step) => {
    if (step.type === 'Resize' && (!Number.isInteger(Number(step.width)) || !Number.isInteger(Number(step.height)) || Number(step.width) < 1 || Number(step.height) < 1 || Number(step.width) > 12000 || Number(step.height) > 12000)) {
      errors[step.id] = 'Enter a width and height from 1 to 12,000.'
    }
    if (step.type === 'Gaussian Blur' && (!Number.isFinite(Number(step.radius)) || Number(step.radius) < 0 || Number(step.radius) > 50)) errors[step.id] = 'Radius must be between 0 and 50.'
    if (step.type === 'Compression' && (!Number.isFinite(Number(step.quality)) || Number(step.quality) < 1 || Number(step.quality) > 100)) errors[step.id] = 'Quality must be between 1 and 100.'
    if (step.type === 'Watermark' && !step.text?.trim()) errors[step.id] = 'Add watermark text.'
  })
  return errors
}
