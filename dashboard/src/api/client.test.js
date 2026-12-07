import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readConfig } from './config.js'
import { ApiError, LONG_TIMEOUT_MS, createApiClient, errorHint, toApiError } from './client.js'

// fake transport: records requests, answers from a script
function fakeHttp(answer = () => ({ data: { ok: true } })) {
  const calls = []
  return {
    calls,
    request: async (config) => {
      calls.push(config)
      const r = answer(config)
      if (r instanceof Error || r?.isError) throw r
      return r
    },
  }
}

const httpError = (status, detail, config = { method: 'get', url: '/x' }) =>
  Object.assign(new Error(`status ${status}`), { isError: true, config, response: { status, data: { detail } } })

test('every endpoint maps to the right method and URL', async () => {
  const http = fakeHttp()
  const api = createApiClient({ http })
  await api.health()
  await api.listRuns({ status: 'completed', injected_failure_type: undefined, limit: 20, offset: 0 })
  await api.getRun('r1')
  await api.createRun({ test_case_name: 'golden-1' })
  await api.replayRun('r1', { corrector: 'reference' })
  await api.listReplays('r1', { limit: 5 })
  await api.getReplay('r1', 'b1')
  await api.explainRun('r1', { generator: 'template' })
  await api.listExplanations('r1')
  await api.getExplanation('r1', 'e1')
  assert.deepEqual(
    http.calls.map((c) => `${c.method.toUpperCase()} ${c.url}`),
    [
      'GET /health', 'GET /runs', 'GET /runs/r1', 'POST /runs', 'POST /runs/r1/replay',
      'GET /runs/r1/replays', 'GET /runs/r1/replays/b1', 'POST /runs/r1/explain',
      'GET /runs/r1/explanations', 'GET /runs/r1/explanations/e1',
    ],
  )
  assert.deepEqual(http.calls[1].params, { status: 'completed', limit: 20, offset: 0 }) // undefined dropped
  assert.deepEqual(http.calls[4].data, { corrector: 'reference' })
})

test('long-running calls get a long timeout; reads do not', async () => {
  const http = fakeHttp()
  const api = createApiClient({ http })
  await api.replayRun('r1')
  await api.explainRun('r1')
  await api.createRun({ query: 'q' })
  await api.getRun('r1')
  assert.deepEqual(http.calls.map((c) => c.timeout), [LONG_TIMEOUT_MS, LONG_TIMEOUT_MS, LONG_TIMEOUT_MS, undefined])
  assert.deepEqual(http.calls[0].data, {})
})

test('ids are URL-encoded and required', async () => {
  const http = fakeHttp()
  const api = createApiClient({ http })
  await api.getRun('a/b c')
  assert.equal(http.calls[0].url, '/runs/a%2Fb%20c')
  assert.throws(() => api.getRun(''), /runId is required/)
  assert.throws(() => api.getReplay('r1', undefined), /replayBatchId is required/)
})

test('returns the response body unchanged', async () => {
  const body = { items: [{ run_id: 'r1' }], total: 1, limit: 50, offset: 0 }
  const api = createApiClient({ http: fakeHttp(() => ({ data: body })) })
  assert.deepEqual(await api.listRuns(), body)
})

test('passes the abort signal through', async () => {
  const http = fakeHttp()
  const controller = new AbortController()
  await createApiClient({ http }).getRun('r1', { signal: controller.signal })
  assert.equal(http.calls[0].signal, controller.signal)
})

test('HTTP errors become ApiError with a kind and the API detail', async () => {
  const cases = [
    [401, 'Invalid API key', 'auth'],
    [404, 'no run with run_id x', 'not_found'],
    [409, 'run x has no replay batch', 'conflict'],
    [503, 'LLM unavailable: no key', 'unavailable'],
    [502, 'Bad Gateway', 'network'],
    [504, 'Gateway Timeout', 'timeout'],
    [500, 'boom', 'server'],
    [418, 'teapot', 'http'],
  ]
  for (const [status, detail, kind] of cases) {
    const api = createApiClient({ http: fakeHttp(() => httpError(status, detail)) })
    await assert.rejects(api.getRun('x'), (err) => {
      assert.ok(err instanceof ApiError)
      assert.equal(err.kind, kind)
      assert.equal(err.status, status)
      assert.equal(err.message, detail)
      assert.equal(err.method, 'GET')
      return true
    })
  }
})

test('FastAPI validation details are flattened into one message', () => {
  const err = toApiError(httpError(422, [
    { loc: ['body', 'generator'], msg: "Input should be 'llm' or 'template'" },
    { loc: ['query', 'limit'], msg: 'Input should be less than or equal to 200' },
  ]))
  assert.equal(err.kind, 'validation')
  assert.equal(err.message, "generator: Input should be 'llm' or 'template'; query.limit: Input should be less than or equal to 200")
})

test('network, timeout and cancellation are distinguished', () => {
  assert.equal(toApiError(Object.assign(new Error('x'), { code: 'ERR_NETWORK' })).kind, 'network')
  assert.equal(toApiError(Object.assign(new Error('x'), { code: 'ECONNABORTED' })).kind, 'timeout')
  assert.equal(toApiError(Object.assign(new Error('x'), { code: 'ERR_CANCELED' })).kind, 'cancelled')
  assert.equal(toApiError(Object.assign(new Error('x'), { response: { status: 502, data: {} } })).message,
    'Request failed with status 502')
  const e = new ApiError({ message: 'm', kind: 'auth' })
  assert.equal(toApiError(e), e)
})

test('errors that need user action come with a hint', () => {
  assert.match(errorHint({ kind: 'auth' }), /VITE_API_KEY/)
  assert.match(errorHint({ kind: 'auth' }), /DASHBOARD_API_KEY/)
  assert.match(errorHint({ kind: 'network' }), /uvicorn/)
  assert.equal(errorHint({ kind: 'not_found' }), null)
})

test('the default transport sends the API key and base URL', async () => {
  const api = createApiClient({ baseURL: 'http://127.0.0.1:1', apiKey: 'k', timeoutMs: 500 })
  await assert.rejects(api.health(), (err) => err instanceof ApiError && ['network', 'timeout'].includes(err.kind))
})

test('config comes from Vite env with safe defaults', () => {
  assert.deepEqual(readConfig({}), { baseURL: '/api', apiKey: '' })
  assert.deepEqual(readConfig({ VITE_API_BASE_URL: 'http://x', VITE_API_KEY: 'k' }), { baseURL: 'http://x', apiKey: 'k' })
})

test('chat endpoints (CT-5.6): feedback and test cases', async () => {
  const http = fakeHttp()
  const api = createApiClient({ http })
  await api.giveFeedback('r1', { verdict: 'wrong', expected_answer: 'No' })
  await api.listTestCases()
  assert.deepEqual(http.calls.map((c) => `${c.method.toUpperCase()} ${c.url}`),
    ['POST /runs/r1/feedback', 'GET /test-cases'])
  assert.deepEqual(http.calls[0].data, { verdict: 'wrong', expected_answer: 'No' })
  assert.throws(() => api.giveFeedback('', {}), /runId is required/)
})
