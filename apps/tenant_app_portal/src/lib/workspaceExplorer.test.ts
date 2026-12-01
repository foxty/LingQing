import { describe, expect, it } from 'vitest'
import { defaultWorkspaceReportTitle, joinWorkspacePath } from './workspaceExplorer'

describe('defaultWorkspaceReportTitle', () => {
  it('strips html extension and normalizes separators', () => {
    expect(defaultWorkspaceReportTitle('threads/sales-deck/index.html')).toBe('index')
    expect(defaultWorkspaceReportTitle('q4_sales-deck.html')).toBe('q4 sales deck')
  })

  it('falls back when basename is empty', () => {
    expect(defaultWorkspaceReportTitle('')).toBe('Report')
  })
})

describe('joinWorkspacePath', () => {
  it('joins prefix and segment', () => {
    expect(joinWorkspacePath('threads', 'sales-deck')).toBe('threads/sales-deck')
    expect(joinWorkspacePath('', 'notes.md')).toBe('notes.md')
  })
})
