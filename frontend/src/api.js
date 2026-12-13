// One helper for every backend call. Pass a body to send a POST.
export async function callApi(path, body) {
  const response = await fetch(path, body && {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    // FastAPI puts our own messages in `detail` as a string. Validation errors are a list.
    const message = typeof data?.detail === 'string' ? data.detail : null
    throw new Error(message ?? 'Something went wrong. Is the backend running?')
  }
  return data
}
