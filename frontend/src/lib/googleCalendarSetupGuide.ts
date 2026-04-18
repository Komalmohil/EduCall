/**
 * Opens Google Calendar setup steps in a Document Picture-in-Picture window when supported
 * (Chrome 116+ / Edge), otherwise invokes onFallback (e.g. open a modal).
 * @see https://developer.chrome.com/docs/web-platform/document-picture-in-picture
 */

const PIP_STYLE = `
  * { box-sizing: border-box; }
  body { margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    font-size: 13px; line-height: 1.55; color: #0f172a; background: linear-gradient(180deg, #f0fdf4 0%, #f8fafc 40%); }
  .wrap { padding: 18px 20px 28px; max-height: 100vh; overflow-y: auto; }
  h1 { font-size: 16px; font-weight: 700; margin: 0 0 4px; color: #14532d; letter-spacing: -0.02em; }
  .sub { font-size: 12px; color: #64748b; margin-bottom: 16px; }
  ol { margin: 0; padding-left: 20px; }
  li { margin-bottom: 12px; }
  li strong { color: #166534; }
  a { color: #15803d; font-weight: 500; }
  a:hover { text-decoration: underline; }
  code { background: #dcfce7; color: #14532d; padding: 2px 6px; border-radius: 6px; font-size: 11px; }
  .tip { margin-top: 18px; padding: 12px 14px; background: #fff; border: 1px solid #bbf7d0; border-radius: 10px; font-size: 12px; color: #365314; }
`

const PIP_BODY = `
  <div class="wrap">
    <h1>Google Calendar setup</h1>
    <p class="sub">Keep this window open while you work in Google Cloud & Calendar.</p>
    <ol>
      <li>Open <a href="https://console.cloud.google.com/" target="_blank" rel="noopener">Google Cloud Console</a> and select or create a project.</li>
      <li>Enable <strong>Google Calendar API</strong>: APIs &amp; Services(in the left sidebar) → Library → search &quot;Google Calendar API&quot; → Enable.</li>
      <li>Create a <strong>service account</strong>: IAM &amp; Admin(in the left sidebar) → Service Accounts → Create. Calendar access comes from sharing, not broad roles.</li>
      <li>Open the service account → <strong>Keys</strong> → Add key → <strong>JSON</strong>. Download — that file is what you upload in Settings.</li>
      <li>In <a href="https://calendar.google.com/" target="_blank" rel="noopener">Google Calendar</a>, open your calendar → Settings → <strong>Share with specific people</strong> → add the <code>client_email</code> from the JSON with <strong>Make changes to events</strong>.</li>
      <li>Set <strong>Calendar ID</strong> in Settings (often the owner Gmail, or from calendar settings). Use <code>primary</code> only for the service account’s own calendar.</li>
      <li>Or skip upload and set <code>GOOGLE_CALENDAR_CREDENTIALS_FILE</code> and <code>GOOGLE_CALENDAR_ID</code> in backend <code>.env</code>.</li>
    </ol>
    <p class="tip">Tip: After uploading JSON, click <strong>Save calendar ID</strong> if you changed it.</p>
  </div>
`

type DocumentPictureInPictureType = {
  requestWindow: (options?: { width?: number; height?: number }) => Promise<Window>
}

export function documentPictureInPictureSupported(): boolean {
  if (typeof window === 'undefined') return false
  return Boolean((window as unknown as { documentPictureInPicture?: DocumentPictureInPictureType }).documentPictureInPicture?.requestWindow)
}

export async function openGoogleCalendarSetupGuide(onFallback: () => void): Promise<void> {
  if (typeof window === 'undefined') {
    onFallback()
    return
  }
  const pip = (window as unknown as { documentPictureInPicture?: DocumentPictureInPictureType }).documentPictureInPicture
  if (!pip?.requestWindow) {
    onFallback()
    return
  }
  try {
    const pipWindow = await pip.requestWindow({ width: 440, height: 720 })
    const doc = pipWindow.document
    doc.open()
    doc.write(
      `<!DOCTYPE html><html><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><title>Calendar setup</title><style>${PIP_STYLE}</style></head><body>${PIP_BODY}</body></html>`
    )
    doc.close()
  } catch {
    onFallback()
  }
}
