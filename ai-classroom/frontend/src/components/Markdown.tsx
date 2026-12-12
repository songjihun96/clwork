import { memo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Check, Copy } from 'lucide-react'

// AI 답변 표시. HTML 원문은 그리지 않는다(react-markdown 기본값: raw HTML 무시) → XSS 방지.
function CodeBlock({ lang, code }: { lang: string; code: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
    } catch {
      const ta = document.createElement('textarea')
      ta.value = code
      document.body.appendChild(ta)
      ta.select()
      document.execCommand('copy')
      ta.remove()
    }
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1500)
  }
  return (
    <div className="code-block">
      <div className="code-head">
        <span>{lang || 'code'}</span>
        <button className="btn btn-ghost btn-sm" onClick={copy} aria-label="코드 복사">
          {copied ? <Check size={13} /> : <Copy size={13} />} {copied ? '복사됨' : '복사'}
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  )
}

function safeUrl(url: string) {
  return /^(https?:|mailto:)/i.test(url) ? url : ''
}

export const Markdown = memo(function Markdown({ text }: { text: string }) {
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={safeUrl}
        components={{
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          ),
          pre: ({ children }) => <>{children}</>,
          code: ({ className, children }) => {
            const m = /language-(\w+)/.exec(className || '')
            const code = String(children ?? '')
            if (m || code.includes('\n')) return <CodeBlock lang={m?.[1] || ''} code={code.replace(/\n$/, '')} />
            return <code>{children}</code>
          },
          img: () => null,
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
})
