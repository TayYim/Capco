import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import path from 'node:path'

const runLiveApollo = process.env.CAPCO_RUN_LIVE_APOLLO_E2E === '1'
const routeFile = process.env.CAPCO_LIVE_APOLLO_ROUTE_FILE || 'capco_route1_short_no_scenarios'
const routeId = process.env.CAPCO_LIVE_APOLLO_ROUTE_ID || '1'
const timeoutSeconds = Number(process.env.CAPCO_LIVE_APOLLO_SCENARIO_TIMEOUT || '700')
const pollIntervalMs = Number(process.env.CAPCO_LIVE_APOLLO_POLL_INTERVAL_MS || '15000')
const maxWaitMs = Number(process.env.CAPCO_LIVE_APOLLO_MAX_WAIT_MS || '960000')

function backendFromFrontend(frontendBaseUrl: string): string {
  const url = new URL(frontendBaseUrl)
  url.port = process.env.CAPCO_E2E_BACKEND_PORT || '8089'
  return url.origin
}

test.describe('live Apollo web smoke', () => {
  test.skip(!runLiveApollo, 'Set CAPCO_RUN_LIVE_APOLLO_E2E=1 to run the live Apollo/CARLA smoke')
  test.setTimeout(maxWaitMs + 120_000)

  test('creates and completes an Apollo route-only experiment through the webpage', async ({
    page,
    request,
    baseURL,
  }) => {
    expect(baseURL, 'E2E_BASE_URL must point at the running frontend').toBeTruthy()
    const frontend = baseURL!
    const backend = backendFromFrontend(frontend)
    const experimentName = `Apollo Web Smoke ${Date.now()}`
    const backendRequests: string[] = []
    const localhostBackendRequests: string[] = []

    page.on('request', (pageRequest) => {
      const url = new URL(pageRequest.url())
      if (url.port === '8089') {
        backendRequests.push(pageRequest.url())
      }
      if (url.hostname === 'localhost' && url.port === '8089') {
        localhostBackendRequests.push(pageRequest.url())
      }
    })

    await page.goto('/')
    await page.getByRole('link', { name: /New Experiment/ }).first().click()
    await expect(page.getByRole('heading', { name: 'New Experiment' })).toBeVisible()

    await page.locator('input[name="name"]').fill(experimentName)
    await page.locator('select[name="route_file"]').selectOption(routeFile)
    await expect
      .poll(
        async () =>
          page
            .locator('select[name="route_id"] option')
            .evaluateAll((options) => options.map((option) => (option as HTMLOptionElement).value)),
        { timeout: 30_000 }
      )
      .toContain(routeId)
    await page.locator('select[name="route_id"]').selectOption(routeId)
    await page.locator('select[name="search_method"]').selectOption('random')
    await page.locator('select[name="agent"]').selectOption('apollo')
    await page.locator('input[name="num_iterations"]').fill('1')
    await page.locator('input[name="timeout_seconds"]').fill(String(timeoutSeconds))
    await page.locator('input[name="random_seed"]').fill('42')
    await page.locator('select[name="reward_function"]').selectOption('ttc')

    const headless = page.locator('input[name="headless"]')
    if (!(await headless.isChecked())) {
      await headless.check()
    }

    const createResponsePromise = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === '/api/experiments' &&
        response.request().method() === 'POST' &&
        response.status() === 201
    )
    await page.getByRole('button', { name: 'Create Experiment' }).click()
    const created = await (await createResponsePromise).json()

    expect(created.config.agent).toBe('apollo')
    expect(created.config.route_file).toBe(routeFile)
    expect(created.config.route_id).toBe(routeId)
    expect(created.config.search_method).toBe('random')

    await page.waitForURL(/\/experiment\/[^/]+$/)
    const experimentId = new URL(page.url()).pathname.split('/').pop()
    expect(experimentId).toBeTruthy()

    const startResponsePromise = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === `/api/experiments/${experimentId}/start` &&
        response.request().method() === 'POST' &&
        response.ok()
    )
    await page.getByRole('button', { name: 'Start' }).click()
    await startResponsePromise

    const deadline = Date.now() + maxWaitMs
    let status: any = null
    while (Date.now() < deadline) {
      const statusResponse = await request.get(`${backend}/api/experiments/${experimentId}`)
      expect(statusResponse.ok()).toBe(true)
      status = await statusResponse.json()
      if (['completed', 'failed', 'stopped'].includes(status.status)) {
        break
      }
      await page.waitForTimeout(pollIntervalMs)
    }

    expect(status?.status).toBe('completed')
    expect(status.error_message).toBeNull()
    expect(status.config.agent).toBe('apollo')
    expect(status.config.route_file).toBe(routeFile)
    expect(status.progress.current_iteration).toBe(1)
    expect(status.progress.total_iterations).toBe(1)
    expect(status.progress.best_reward).toBe(1000)
    expect(status.output_directory).toContain(`fuzzing_${routeFile}_${routeId}_random_`)

    const outputDir = status.output_directory as string
    const bestSolution = JSON.parse(await readFile(path.join(outputDir, 'best_solution.json'), 'utf8'))
    expect(bestSolution.best_reward).toBe(1000)
    expect(bestSolution.best_parameters).toEqual({})
    expect(bestSolution.collision_found).toBe(false)

    const experimentResults = await readFile(path.join(outputDir, 'experiment_results.csv'), 'utf8')
    expect(experimentResults).toContain('leaderboard_success')
    expect(experimentResults).toContain('Perfect')
    expect(experimentResults).toContain('True')

    await page.goto(`/experiment/${experimentId}`)
    await expect(page.locator('span').filter({ hasText: /^Completed$/ }).first()).toBeVisible()
    expect(backendRequests.length).toBeGreaterThan(0)
    expect(localhostBackendRequests).toEqual([])
  })
})
