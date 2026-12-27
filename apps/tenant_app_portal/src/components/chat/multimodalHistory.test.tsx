import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import type { MediaContentPart, Message } from '@/types'
import {
  buildMessageContentParts,
  findAdmittedHumanMessage,
  getMessageContentParts,
} from '@/lib/messageContentParts'
import HumanMessage from './HumanMessage'
import HumanMessageContentParts from './HumanMessageContentParts'
import { toolCallLabel } from './workbenchChatI18n'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }))
vi.mock('@/i18n/config', () => ({ default: { addResourceBundle: vi.fn() } }))
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: null }) }))
vi.mock('@/hooks/useCurrentUserProfile', () => ({
  usePreferredTimezone: () => 'UTC',
  usePreferredDateTimeFormat: () => undefined,
}))

const audio: MediaContentPart = {
  type: 'audio',
  media_id: '98bbaec9-c4ca-43ae-9764-bb168565a37d',
  filename: 'test-sample.wav',
  mime_type: 'audio/wav',
  status: 'ready',
}

describe('media tool labels', () => {
  it.each([
    ['parse_image', {}, 'workbench.describeImage'],
    ['parse_image', { mode: 'ocr' }, 'workbench.readImageText'],
    ['parse_audio', {}, 'workbench.transcribeAudio'],
    ['test_other_tool', {}, 'test_other_tool'],
  ] as const)('labels %s with %o', (name, args, expected) => {
    expect(toolCallLabel({ name, args }, (key) => key)).toBe(expected)
  })
})

describe('human message content parts', () => {
  it('renders rich history in order, including transcripts and failed imports', () => {
    const message: Message = {
      role: 'human',
      content: 'Legacy display',
      content_parts: [
        { type: 'text', text: 'Authored text' },
        { ...audio, transcript: 'Synthetic transcript' },
        {
          type: 'file',
          status: 'failed',
          filename: 'test-unavailable.pdf',
          mime_type: 'application/pdf',
        },
      ],
    }
    const html = renderToStaticMarkup(
      <HumanMessageContentParts
        parts={getMessageContentParts(message) ?? []}
        threadId="test-thread"
      />
    )
    expect(html).not.toContain('Legacy display')
    expect(html).toMatch(
      /test-sample\.wav.*test-unavailable\.pdf.*Synthetic transcript.*Authored text/
    )
    expect(html).toContain('workbench.mediaUnavailable')
  })

  it('reconciles an attachment-only draft by server ID even when history updates the parts', () => {
    const optimistic: Message = {
      role: 'human',
      content: '',
      content_parts: buildMessageContentParts('', [], [audio]),
    }
    const admitted: Message = {
      ...optimistic,
      message_id: 'test-new',
      content: '[Audio: test-sample.wav]',
      content_parts: [{ ...audio, transcript: 'Synthetic transcript' }],
    }
    const another: Message = { ...optimistic, message_id: 'test-other' }
    expect(findAdmittedHumanMessage([admitted, another], optimistic, new Set(), 'test-new')).toBe(
      admitted
    )
    expect(findAdmittedHumanMessage([another, admitted], optimistic, new Set(['test-other']))).toBe(
      admitted
    )
  })

  it('reads metadata-only parts and leaves old messages on the plain-text path', () => {
    const text: Message = { role: 'human', content: 'Legacy message' }
    expect(getMessageContentParts(text)).toBeUndefined()
    expect(
      getMessageContentParts({ ...text, message_metadata: { content_parts: [audio] } })
    ).toEqual([audio])
  })

  it('renders legacy artifact chips and reconciles a new artifact-only turn', () => {
    const artifact = { artifact_id: 17, artifact_type: 'report', title: 'Test summary' }
    const legacy: Message = {
      role: 'human',
      content: '',
      message_id: 'test-legacy',
      message_metadata: { context_resources: [artifact] },
    }
    const markup = renderToStaticMarkup(<HumanMessage message={legacy} />)
    expect(markup).toContain(artifact.title)
    const optimistic: Message = {
      role: 'human',
      content: '',
      content_parts: buildMessageContentParts('', [artifact], []),
    }
    const admitted = { ...legacy, message_id: 'test-admitted' }
    const knownIds = new Set(['test-legacy'])
    expect(findAdmittedHumanMessage([legacy], optimistic, knownIds)).toBeUndefined()
    expect(findAdmittedHumanMessage([legacy, admitted], optimistic, knownIds)).toBe(admitted)
  })
})
