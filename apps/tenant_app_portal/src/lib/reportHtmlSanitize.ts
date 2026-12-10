import DOMPurify, { type Config } from 'dompurify'

/** Sanitize policy for agent-authored HTML reports (not arbitrary web pages). */
export const REPORT_HTML_SANITIZE_CONFIG: Config = {
  ALLOWED_TAGS: [
    'p',
    'br',
    'hr',
    'h1',
    'h2',
    'h3',
    'h4',
    'h5',
    'h6',
    'ul',
    'ol',
    'li',
    'dl',
    'dt',
    'dd',
    'table',
    'thead',
    'tbody',
    'tr',
    'th',
    'td',
    'div',
    'span',
    'section',
    'article',
    'header',
    'footer',
    'nav',
    'main',
    'a',
    'strong',
    'em',
    'b',
    'i',
    'u',
    'strike',
    'code',
    'pre',
    'blockquote',
    'img',
    'figure',
    'figcaption',
  ],
  ALLOWED_ATTR: ['href', 'src', 'alt', 'title', 'class', 'id'],
}

export function sanitizeReportHtml(content: string): string {
  return DOMPurify.sanitize(content, REPORT_HTML_SANITIZE_CONFIG)
}
