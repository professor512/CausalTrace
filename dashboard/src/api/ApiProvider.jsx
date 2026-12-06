import { useMemo } from 'react'
import { createApiClient } from './client.js'
import { readConfig } from './config.js'
import { ApiContext } from './context.js'

// Supplies one API client to the app. Pass `client` to inject a fake (tests,
// storybook-style previews); otherwise it is built from the Vite env.
export default function ApiProvider({ client, children }) {
  const value = useMemo(() => client ?? createApiClient(readConfig()), [client])
  return <ApiContext.Provider value={value}>{children}</ApiContext.Provider>
}
