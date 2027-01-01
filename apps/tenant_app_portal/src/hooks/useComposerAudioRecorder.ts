import { pickRecorderMimeType, recordingFileFromBlob } from '@/lib/chatAudioRecorder'
import { useLayoutEffect, useRef, useState } from 'react'

interface UseComposerAudioRecorderOptions {
  draftKey: string
  disabled: boolean
  onRecorded: (file: File) => void
  onError: (
    messageKey:
      | 'workbench.recordAudioUnsupported'
      | 'workbench.recordAudioDenied'
      | 'workbench.recordAudioFailed'
  ) => void
}

interface RecordingSession {
  stream?: MediaStream
  recorder?: MediaRecorder
  save: boolean
}

function release({ recorder, stream }: RecordingSession) {
  if (recorder) {
    recorder.onstop = null
    recorder.onerror = null
    recorder.ondataavailable = null
    if (recorder.state !== 'inactive') recorder.stop()
  }
  stream?.getTracks().forEach((track) => track.stop())
}

export function useComposerAudioRecorder({
  draftKey,
  disabled,
  onRecorded,
  onError,
}: UseComposerAudioRecorderOptions) {
  const [phase, setPhase] = useState<'idle' | 'requesting' | 'recording'>('idle')
  const active = useRef<RecordingSession | null>(null)

  useLayoutEffect(() => {
    setPhase('idle')
    return () => {
      const session = active.current
      active.current = null
      if (session) release(session)
    }
  }, [draftKey, disabled])

  async function startRecording() {
    if (disabled || active.current) return
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      onError('workbench.recordAudioUnsupported')
      return
    }
    // Reserve the session before prompting. Permission may arrive after the draft is gone.
    const session: RecordingSession = { save: false }
    active.current = session
    setPhase('requesting')
    function finish() {
      if (active.current !== session) return false
      active.current = null
      release(session)
      setPhase('idle')
      return true
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      session.stream = stream
      if (active.current !== session) {
        release(session)
        return
      }
      const mimeType = pickRecorderMimeType()
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream)
      session.recorder = recorder
      const chunks: Blob[] = []
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunks.push(event.data)
      }
      recorder.onerror = () => {
        if (finish()) onError('workbench.recordAudioFailed')
      }
      recorder.onstop = () => {
        if (!finish() || !session.save || !chunks.length) return
        const blob = new Blob(chunks, {
          type: recorder.mimeType || mimeType || 'audio/webm',
        })
        onRecorded(recordingFileFromBlob(blob))
      }
      recorder.start()
      setPhase('recording')
    } catch (error) {
      if (!finish()) return
      const denied =
        error instanceof DOMException &&
        (error.name === 'NotAllowedError' || error.name === 'SecurityError')
      onError(denied ? 'workbench.recordAudioDenied' : 'workbench.recordAudioFailed')
    }
  }

  function cancelRecording() {
    const session = active.current
    active.current = null
    if (session) release(session)
    setPhase('idle')
  }

  function finishRecording() {
    const session = active.current
    if (session?.recorder?.state === 'recording') {
      session.save = true
      session.recorder.stop()
    }
  }

  return {
    recording: phase === 'recording',
    requesting: phase === 'requesting',
    startRecording,
    finishRecording,
    cancelRecording,
  }
}
