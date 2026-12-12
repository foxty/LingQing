import { describe, expect, it } from 'vitest'
import { isChromelessReportView, pickReportViewMode } from './reportViewMode'

describe('pickReportViewMode', () => {
  it('prefers embed over present when both match', () => {
    expect(pickReportViewMode({ embed: true, present: true })).toBe('embed')
  })

  it('returns library when neither embed nor present', () => {
    expect(pickReportViewMode({ embed: false, present: false })).toBe('library')
  })
})

describe('isChromelessReportView', () => {
  it('is true for embed and present', () => {
    expect(isChromelessReportView('embed')).toBe(true)
    expect(isChromelessReportView('present')).toBe(true)
    expect(isChromelessReportView('library')).toBe(false)
  })
})
