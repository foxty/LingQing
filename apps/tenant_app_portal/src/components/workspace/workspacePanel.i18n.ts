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
      truncated: 'partial list',
      publish: 'Publish',
      publishSuccess: 'Report published',
      publishFailed: 'Could not publish report',
      publishHtmlOnly: 'Only HTML files can be published as reports.',
      openReport: 'Open published report',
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
      truncated: '列表不完整',
      publish: '发布',
      publishSuccess: '报告已发布',
      publishFailed: '无法发布报告',
      publishHtmlOnly: '仅可将 HTML 文件发布为报告。',
      openReport: '打开已发布报告',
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