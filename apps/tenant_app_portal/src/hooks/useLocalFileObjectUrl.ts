import { useEffect, useState } from 'react'

/** Object URL for a local image ``File`` (revoked on change/unmount). */
export function useLocalFileObjectUrl(file: File | undefined, enabled: boolean) {
  const [url, setUrl] = useState<string | null>(null)

  useEffect(() => {
    if (!enabled || !file?.type.startsWith('image/')) {
      setUrl(null)
      return
    }
    const objectUrl = URL.createObjectURL(file)
    setUrl(objectUrl)
    return () => URL.revokeObjectURL(objectUrl)
  }, [enabled, file])

  return url
}
