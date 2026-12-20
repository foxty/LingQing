import i18n from '@/i18n/config'

const resources = {
  en: {
    workspacePanel: {
      title: 'Workspace',
      collapse: 'Collapse workspace',
      refresh: 'Refresh',
      searchPlaceholder: 'Filter files e.g. *.html',
      root: 'Home',
      emptyDir: 'This folder is empty.',
      emptySearch: 'No files match this search.',
      searchResults: 'Search results',
      selectFile: 'Select a file to preview.',
      previewUnavailable: 'Preview is not available for this file type.',
      previewLoadFailed: 'Could not load file preview.',
      previewTruncated:
        'Showing the first {{size}} only. Use agent tools or download for the full file.',
      previewTooLarge: 'This file is too large to preview here (max {{size}}).',
      truncated: 'partial list',
      publish: 'Publish',
      publishSuccess: 'Report published',
      publishFailed: 'Could not publish report',
      publishHtmlOnly: 'Only HTML files can be published as reports.',
      openReport: 'Open published report in new tab',
      refreshReport: 'Refresh published assets',
      refreshSuccess: 'Report updated ({{count}} assets)',
      refreshFailed: 'Could not refresh report',
      download: 'Download file',
      downloadFailed: 'Could not download file',
      alreadyPublished: 'This file is already published as a report.',
    },
  },
  zh: {
    workspacePanel: {
      title: '工作区',
      collapse: '收起工作区',
      refresh: '刷新',
      searchPlaceholder: '筛选文件，如 *.html',
      root: '根目录',
      emptyDir: '此文件夹为空。',
      emptySearch: '没有匹配的文件。',
      searchResults: '搜索结果',
      selectFile: '选择文件以预览。',
      previewUnavailable: '此文件类型无法预览。',
      previewLoadFailed: '无法加载文件预览。',
      previewTruncated: '仅显示前 {{size}}。完整内容请通过智能体工具或下载查看。',
      previewTooLarge: '文件过大，无法在此预览（上限 {{size}}）。',
      truncated: '列表不完整',
      publish: '发布',
      publishSuccess: '报告已发布',
      publishFailed: '无法发布报告',
      publishHtmlOnly: '仅可将 HTML 文件发布为报告。',
      openReport: '在新标签页打开报告',
      refreshReport: '刷新已发布静态资源',
      refreshSuccess: '报告已更新（{{count}} 个资源）',
      refreshFailed: '无法刷新报告',
      download: '下载文件',
      downloadFailed: '无法下载文件',
      alreadyPublished: '该文件已发布为报告。',
    },
  },
} as const

export function registerWorkspacePanelI18n() {
  for (const [lng, bundle] of Object.entries(resources)) {
    i18n.addResourceBundle(lng, 'translation', bundle, true, true)
  }
}

registerWorkspacePanelI18n()
