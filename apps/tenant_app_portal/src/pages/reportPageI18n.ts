import i18n from '@/i18n/config'

const en = {
  report: {
    contentCopied: 'Content copied to clipboard',
    copyFailed: 'Failed to copy content',
    notFound: 'Report not found',
    author: 'By {{name}}',
    sourceSession: 'Source session',
    openSession: 'Open session',
    share: 'Share',
    copy: 'Copy',
    present: 'Present',
    fullscreen: 'Fullscreen',
    exitPresent: 'Exit presentation',
    fullscreenFailed: 'Fullscreen is not available in this browser',
    loadFailed: 'Could not load this report',
    loadFailedHint:
      'It may have been deleted, or you do not have access. Return to the report list.',
    backToReports: 'Back to reports',
  },
}

const zh = {
  report: {
    contentCopied: '内容已复制到剪贴板',
    copyFailed: '复制内容失败',
    notFound: '未找到报告',
    author: '作者：{{name}}',
    sourceSession: '来源会话',
    openSession: '打开会话',
    share: '分享',
    copy: '复制',
    present: '演示',
    fullscreen: '全屏',
    exitPresent: '退出演示',
    fullscreenFailed: '当前浏览器不支持全屏',
    loadFailed: '无法加载此报告',
    loadFailedHint: '报告可能已删除，或你没有访问权限。请返回报告列表。',
    backToReports: '返回报告列表',
  },
}

i18n.addResourceBundle('en', 'translation', en, true, true)
i18n.addResourceBundle('zh', 'translation', zh, true, true)
