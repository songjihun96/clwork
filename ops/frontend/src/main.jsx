import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import './styles.css'

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {})
  })
  // 알림을 눌렀을 때 이미 열린 앱이 그 화면으로 가게
  navigator.serviceWorker.addEventListener('message', (e) => {
    if (e.data && e.data.type === 'open' && e.data.url) {
      history.pushState({}, '', e.data.url)
      window.dispatchEvent(new Event('ops-nav'))
    }
  })
}

createRoot(document.getElementById('root')).render(<App />)
