export const initialPipeline = [
  { id: 'resize', type: 'Resize', enabled: true, width: 1600, height: 1200, fit: 'contain' },
  { id: 'watermark', type: 'Watermark', enabled: true, text: 'IMGYN Studio', position: 'bottom-right', opacity: 55 },
  { id: 'convert', type: 'Format Conversion', enabled: true, format: 'WebP' },
]

export const transformationTypes = ['Resize', 'Grayscale', 'Gaussian Blur', 'Compression', 'Format Conversion', 'Watermark']
