// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { ComponentProps } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { uploadChatMedia, type UploadedChatMedia } from '@/lib/chatMediaApi'
import ChatComposer from './ChatComposer'

vi.mock('./workbenchChatI18n', () => ({}))
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }))
vi.mock('@/lib/chatMediaApi', () => ({ uploadChatMedia: vi.fn() }))
vi.mock('@/lib/artifactContextApi', () => ({
  searchArtifactsForMention: async () => [{ id: 1, title: 'Test report', artifact_type: 'report' }],
}))

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => {
    resolve = done
  })
  return { promise, resolve }
}

// Browsers deliver the final data and stop event asynchronously, even after a recorder error.
class FakeRecorder {
  static isTypeSupported = (type: string) => type.startsWith('audio/webm')
  static instances: FakeRecorder[] = []
  state = 'inactive'
  mimeType = 'audio/webm;codecs=opus'
  ondataavailable?: (event: { data: Blob }) => void
  onstop?: () => void
  onerror?: () => void

  start() {
    FakeRecorder.instances.push(this)
    this.state = 'recording'
  }

  stop() {
    if (this.state === 'inactive') throw new Error('Already stopped')
    this.state = 'inactive'
  }

  finish(data = 'sample') {
    this.state = 'inactive'
    this.ondataavailable?.({ data: new Blob([data]) })
    this.onstop?.()
  }
}

const stopTrack = vi.fn()
const stream = { getTracks: () => [{ stop: stopTrack }] }
const getUserMedia = vi.fn()
const audio: UploadedChatMedia = {
  type: 'audio',
  media_id: 'test-audio',
  filename: 'sample.webm',
  mime_type: 'audio/webm',
  status: 'ready',
}

beforeEach(() => {
  FakeRecorder.instances = []
  vi.stubGlobal('MediaRecorder', FakeRecorder)
  getUserMedia.mockResolvedValue(stream)
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } })
  vi.mocked(uploadChatMedia).mockResolvedValue(audio)
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.resetAllMocks()
})

type Props = ComponentProps<typeof ChatComposer>

function mount(options: Partial<Props> = {}) {
  const props: Props = {
    draftKey: 'test-draft',
    ensureThread: vi.fn().mockResolvedValue('test-thread'),
    isBusy: false,
    isLoadingHistory: false,
    threadLoadError: null,
    agentAccessRevoked: false,
    showAgentAccessRevokedNotice: false,
    sendKeyPreference: 'enter',
    artifactsAutoOpen: 'never',
    thinkingEffort: '',
    thinkingEffortOptions: [],
    thinkingEffortControlEnabled: false,
    chatMediaUploadEnabled: true,
    chatMediaAccept: '.webm',
    agentModelId: 'test-model',
    agentProfileName: 'Test',
    modelOptions: [],
    selectedModelProfileId: null,
    onModelProfileChange: vi.fn(),
    onSendMessage: vi.fn().mockResolvedValue(undefined),
    onSendKeyPreferenceChange: vi.fn(),
    onArtifactsAutoOpenChange: vi.fn(),
    onThinkingEffortChange: vi.fn(),
    ...options,
  }
  const view = render(<ChatComposer {...props} />)
  return { ...view, props, input: screen.getByRole<HTMLTextAreaElement>('textbox') }
}

const button = (key: string) =>
  screen.getByRole<HTMLButtonElement>('button', { name: `workbench.${key}` })

async function startRecording() {
  await act(async () => {
    fireEvent.click(button('recordAudio'))
  })
  expect(getUserMedia).toHaveBeenCalledWith({ audio: true })
  expect(FakeRecorder.instances).toHaveLength(1)
  return FakeRecorder.instances[0]
}

describe('composer controls', () => {
  it.each([519, 256])('keeps model and reasoning choices accessible at %ipx', (width) => {
    let resize!: () => void
    let pane!: HTMLElement
    vi.stubGlobal(
      'ResizeObserver',
      class {
        constructor(callback: () => void) {
          resize = callback
        }
        observe(element: HTMLElement) {
          pane = element
        }
        disconnect() {}
      }
    )
    const { props } = mount({
      modelOptions: [
        { profile_id: 1, name: 'Test model', model_id: 'test' },
        { profile_id: 2, name: 'Other model', model_id: 'other' },
      ],
      selectedModelProfileId: 1,
      thinkingEffortControlEnabled: true,
      thinkingEffort: 'medium',
      thinkingEffortOptions: [
        { value: 'medium', name: 'Medium' },
        { value: 'high', name: 'High' },
      ],
    })
    function resizePane(width: number) {
      Object.defineProperty(pane, 'clientWidth', { value: width, configurable: true })
      act(resize)
    }
    resizePane(520)
    expect(screen.getByRole('button', { name: /workbench.reasoning: Medium/ })).toBeTruthy()
    resizePane(width)
    expect(screen.queryByRole('button', { name: /workbench.reasoning: Medium/ })).toBeNull()
    const model = screen.queryByRole('button', { name: /Test model/ })
    expect(Boolean(model)).toBe(width === 519)
    fireEvent.keyDown(model ?? button('composerSettings'), { key: 'Enter' })
    expect(screen.getByRole('menuitemradio', { name: 'Medium' }).getAttribute('aria-checked')).toBe(
      'true'
    )
    const otherModel = screen.getByRole('menuitemradio', { name: 'Other model' })
    if (width === 256) {
      fireEvent.click(otherModel)
      expect(props.onModelProfileChange).toHaveBeenCalledWith(2)
      return
    }
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'High' }))
    expect(props.onThinkingEffortChange).toHaveBeenCalledWith('high')
    expect(props.onModelProfileChange).not.toHaveBeenCalled()
  })

  it('opens artifact search without enabling uploads or leaving a stray @ on escape', async () => {
    const { input } = mount({ chatMediaUploadEnabled: false })
    fireEvent.change(input, { target: { value: 'draft' } })
    fireEvent.keyDown(button('addContext'), { key: 'Enter' })
    expect(screen.queryByRole('menuitem', { name: 'workbench.attachMedia' })).toBeNull()
    fireEvent.click(screen.getByRole('menuitem', { name: 'workbench.attachArtifact' }))
    await screen.findByRole('option')
    expect(document.activeElement).toBe(input)
    fireEvent.keyDown(input, { key: 'Escape' })
    expect(screen.queryByRole('listbox')).toBeNull()
    expect(input.value).toBe('draft')
  })

  it('opens the multiple-file chooser from Add', () => {
    const { container } = mount()
    const chooser = container.querySelector<HTMLInputElement>('input[type=file]')!
    const click = vi.spyOn(chooser, 'click')
    fireEvent.keyDown(button('addContext'), { key: 'Enter' })
    fireEvent.click(screen.getByRole('menuitem', { name: 'workbench.attachMedia' }))
    expect(chooser.multiple).toBe(true)
    expect(click).toHaveBeenCalledOnce()
  })
})

describe('composer recording lifecycle', () => {
  it('shows elapsed time, then discards a cancelled recording without changing the draft', async () => {
    vi.useFakeTimers()
    const { input } = mount()
    fireEvent.change(input, { target: { value: 'draft' } })
    const recorder = await startRecording()
    act(() => vi.advanceTimersByTime(65000))
    expect(screen.getByRole('timer').textContent).toBe('01:05')
    fireEvent.click(button('cancelRecording'))
    act(() => recorder.finish())
    expect(screen.queryByRole('timer')).toBeNull()
    expect(input.value).toBe('draft')
    expect(stopTrack).toHaveBeenCalledTimes(1)
    expect(uploadChatMedia).not.toHaveBeenCalled()
    expect(button('send').disabled).toBe(false)
  })

  it('can cancel a pending permission request and releases the stream if it arrives late', async () => {
    const permission = deferred<typeof stream>()
    getUserMedia.mockReturnValue(permission.promise)
    const { input, props } = mount()
    fireEvent.change(input, { target: { value: 'draft' } })
    fireEvent.click(button('recordAudio'))
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(props.onSendMessage).not.toHaveBeenCalled()
    fireEvent.click(button('cancelRecording'))
    await act(async () => permission.resolve(stream))
    expect(FakeRecorder.instances).toHaveLength(0)
    expect(stopTrack).toHaveBeenCalledTimes(1)
    expect(button('send').disabled).toBe(false)
  })

  it.each([{ chatMediaAccept: '.pdf' }, { chatMediaUploadEnabled: false }])(
    'hides recording when audio is unavailable: %o',
    (options) => {
      mount(options)
      expect(screen.queryByRole('button', { name: 'workbench.recordAudio' })).toBeNull()
    }
  )

  it.each([
    ['NotAllowedError', 'recordAudioDenied'],
    ['NotReadableError', 'recordAudioFailed'],
  ])('reports %s without starting a recording', async (name, error) => {
    getUserMedia.mockRejectedValueOnce(new DOMException('Test failure', name))
    mount()
    fireEvent.click(button('recordAudio'))
    expect((await screen.findByRole('alert')).textContent).toBe(`workbench.${error}`)
    expect(FakeRecorder.instances).toHaveLength(0)
    expect(button('recordAudio').disabled).toBe(false)
  })

  it('does not request the microphone without MediaRecorder', () => {
    vi.stubGlobal('MediaRecorder', undefined)
    mount()
    fireEvent.click(button('recordAudio'))
    expect(screen.getByRole('alert').textContent).toBe('workbench.recordAudioUnsupported')
    expect(getUserMedia).not.toHaveBeenCalled()
  })

  it('requests permission once and releases a late stream after unmount', async () => {
    const permission = deferred<typeof stream>()
    getUserMedia.mockReturnValue(permission.promise)
    const { unmount } = mount()
    const mic = button('recordAudio')
    fireEvent.click(mic)
    fireEvent.click(mic)
    unmount()
    await act(async () => permission.resolve(stream))
    expect(getUserMedia).toHaveBeenCalledTimes(1)
    expect(FakeRecorder.instances).toHaveLength(0)
    expect(stopTrack).toHaveBeenCalledTimes(1)
  })

  it.each([
    'unmount',
    'draft change',
    'recorder error',
    'empty recording',
    'unmount after stop',
    'device disconnect',
  ])('releases tracks and discards data on %s', async (reason) => {
    const { unmount, props, rerender } = mount()
    const recorder = await startRecording()
    if (reason === 'unmount after stop' || reason === 'empty recording') {
      fireEvent.click(button('stopRecording'))
    }
    if (reason.startsWith('unmount')) unmount()
    if (reason === 'draft change') rerender(<ChatComposer {...props} draftKey="other-draft" />)
    if (reason === 'recorder error') {
      act(() => recorder.onerror?.())
      expect(screen.getByRole('alert').textContent).toBe('workbench.recordAudioFailed')
    }
    await act(async () => recorder.finish(reason === 'empty recording' ? '' : 'discard'))
    expect(stopTrack).toHaveBeenCalledTimes(1)
    expect(props.ensureThread).not.toHaveBeenCalled()
    expect(uploadChatMedia).not.toHaveBeenCalled()
  })
})

describe('composer submission', () => {
  it('blocks sending while recording or uploading, then sends the recording alone exactly once', async () => {
    const upload = deferred<UploadedChatMedia>()
    vi.mocked(uploadChatMedia).mockReturnValueOnce(upload.promise)
    const sending = deferred<void>()
    const send = vi.fn<Props['onSendMessage']>().mockReturnValue(sending.promise)
    const { input } = mount({ onSendMessage: send })
    fireEvent.change(input, { target: { value: 'caption' } })
    expect(button('send').disabled).toBe(false)
    const recorder = await startRecording()
    expect(screen.queryByRole('button', { name: 'workbench.send' })).toBeNull()
    fireEvent.keyDown(input, { key: 'Enter' })
    fireEvent.click(button('stopRecording'))
    expect(recorder.state).toBe('inactive')
    await act(async () => recorder.finish())
    expect(stopTrack).toHaveBeenCalledTimes(1)
    expect(uploadChatMedia).toHaveBeenCalledTimes(1)
    expect(uploadChatMedia).toHaveBeenCalledWith(
      'test-thread',
      expect.objectContaining({
        type: 'audio/webm',
        name: expect.stringMatching(/\.webm$/),
        size: 6,
      }),
      expect.any(AbortSignal)
    )
    expect(button('send').disabled).toBe(true)
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(send).not.toHaveBeenCalled()
    fireEvent.change(input, { target: { value: '' } })
    await act(async () => upload.resolve(audio))
    expect(button('send').disabled).toBe(false)
    fireEvent.click(button('send'))
    fireEvent.click(button('send'))
    expect(send).toHaveBeenCalledTimes(1)
    expect(send).toHaveBeenCalledWith('', [], expect.objectContaining({ media: [audio] }))
    await act(async () => {
      send.mock.calls[0][2]?.onAdmitted?.()
      sending.resolve()
    })
    expect(screen.queryByText(audio.filename)).toBeNull()
    expect(button('send').disabled).toBe(true)
  })

  it('keeps text and audio for retry when the turn was not admitted', async () => {
    // The chat hook handles transport failures and returns without invoking onAdmitted.
    const send = vi.fn<Props['onSendMessage']>().mockResolvedValue(undefined)
    const { input } = mount({ onSendMessage: send })
    const recorder = await startRecording()
    fireEvent.click(button('stopRecording'))
    await act(async () => recorder.finish())
    fireEvent.change(input, { target: { value: 'retry me' } })
    await act(async () => {
      fireEvent.click(button('send'))
    })
    expect(input.value).toBe('retry me')
    expect(screen.getByText(audio.filename)).toBeTruthy()
    expect(button('send').disabled).toBe(false)
    send.mockImplementationOnce(async (_, __, options) => options?.onAdmitted?.())
    await act(async () => {
      fireEvent.click(button('send'))
    })
    expect(send).toHaveBeenCalledTimes(2)
    expect(send).toHaveBeenLastCalledWith(
      'retry me',
      [],
      expect.objectContaining({ media: [audio] })
    )
    expect(uploadChatMedia).toHaveBeenCalledTimes(1)
    expect(input.value).toBe('')
    expect(screen.queryByText(audio.filename)).toBeNull()
  })

  it.each([
    ['enter', {}, true],
    ['enter', { shiftKey: true }, false],
    ['enter', { ctrlKey: true }, false],
    ['enter', { isComposing: true }, false],
    ['ctrl-enter', {}, false],
    ['ctrl-enter', { ctrlKey: true }, true],
    ['ctrl-enter', { metaKey: true }, true],
    ['ctrl-enter', { ctrlKey: true, isComposing: true }, false],
  ] as const)(
    'send preference %s with Enter %o: submits=%s',
    async (preference, modifiers, submits) => {
      const { input, props } = mount({ sendKeyPreference: preference })
      fireEvent.change(input, { target: { value: 'test' } })
      await act(async () => {
        const defaultAllowed = fireEvent.keyDown(input, { key: 'Enter', ...modifiers })
        expect(defaultAllowed).toBe(!submits)
      })
      expect(props.onSendMessage).toHaveBeenCalledTimes(submits ? 1 : 0)
    }
  )
})
