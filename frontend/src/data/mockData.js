export const initialPipeline = [
  { id: 'resize', type: 'Resize', enabled: true, width: 1600, height: 1200, fit: 'contain' },
  { id: 'watermark', type: 'Watermark', enabled: true, text: 'IMGYN Studio', position: 'bottom-right', opacity: 55 },
  { id: 'convert', type: 'Format Conversion', enabled: true, format: 'WebP' },
]
export const defaultSettings = { workers: 4, memory: 512, format: 'WebP', quality: 84, preserveMetadata: false, continueOnError: true }
const imageSet = [
  { name: 'alpine-lake.jpg', size: 2483000, format: 'JPEG', url: 'https://images.unsplash.com/photo-1501785888041-af3ef285b470?w=720&auto=format&fit=crop&q=85' },
  { name: 'coastal-morning.png', size: 1824000, format: 'PNG', url: 'https://images.unsplash.com/photo-1473116763249-2faaef81ccda?w=720&auto=format&fit=crop&q=85' },
  { name: 'forest-trail.jpg', size: 3160000, format: 'JPEG', url: 'https://images.unsplash.com/photo-1448375240586-882707db888b?w=720&auto=format&fit=crop&q=85' },
  { name: 'desert-light.jpg', size: 1950000, format: 'JPEG', url: 'https://images.unsplash.com/photo-1509316785289-025f5b846b35?w=720&auto=format&fit=crop&q=85' },
  { name: 'blue-hour.png', size: 2890000, format: 'PNG', url: 'https://images.unsplash.com/photo-1470770841072-f978cf4d019e?w=720&auto=format&fit=crop&q=85' },
]
export const initialBatches = [
  { id: 'B-2408', name: 'Summer campaign assets', createdAt: 'Today, 10:42 AM', status: 'processing', images: imageSet, completed: 3, progress: 60, simulated: true },
  { id: 'B-2407', name: 'Product catalog · June', createdAt: 'Today, 9:18 AM', status: 'completed', images: imageSet.slice(0, 4), completed: 4, progress: 100, simulated: true },
  { id: 'B-2406', name: 'Editorial selects', createdAt: 'Yesterday, 4:06 PM', status: 'completed', images: imageSet.slice(1, 5), completed: 4, progress: 100, simulated: true },
  { id: 'B-2405', name: 'Homepage refresh', createdAt: 'Yesterday, 11:30 AM', status: 'failed', images: imageSet.slice(0, 3), completed: 2, progress: 67, failed: 1, simulated: true },
]
export const activityData = [ { day: 'Mon', images: 420 }, { day: 'Tue', images: 610 }, { day: 'Wed', images: 520 }, { day: 'Thu', images: 810 }, { day: 'Fri', images: 680 }, { day: 'Sat', images: 920 }, { day: 'Sun', images: 760 } ]
export const transformationTypes = ['Resize', 'Grayscale', 'Gaussian Blur', 'Compression', 'Format Conversion', 'Watermark']
