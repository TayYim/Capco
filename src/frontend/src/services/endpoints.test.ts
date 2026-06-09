import { describe, expect, it } from 'vitest'
import { getApiBaseUrl, getWebSocketBaseUrl } from './endpoints'

describe('endpoint resolution', () => {
  it('prefers an explicit Vite API base URL', () => {
    const location = new URL('http://100.107.200.30:3000/experiment')

    expect(getApiBaseUrl('http://10.0.0.5:8089', location)).toBe('http://10.0.0.5:8089')
  })

  it('targets the current browser host on backend port 8089 by default', () => {
    const location = new URL('http://100.107.200.30:3000/experiment')

    expect(getApiBaseUrl(undefined, location)).toBe('http://100.107.200.30:8089')
    expect(getWebSocketBaseUrl(undefined, location)).toBe('ws://100.107.200.30:8089')
  })

  it('uses secure protocols when the page is loaded over https', () => {
    const location = new URL('https://capco.example.test/experiment')

    expect(getApiBaseUrl(undefined, location)).toBe('https://capco.example.test:8089')
    expect(getWebSocketBaseUrl(undefined, location)).toBe('wss://capco.example.test:8089')
  })
})
