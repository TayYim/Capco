import { expect, test } from '@playwright/test'

const systemInfo = {
  version: '1.0.0',
  python_version: '3.12',
  available_search_methods: [],
  available_reward_functions: [],
  system_status: {
    is_valid: true,
    carla_available: true,
    apollo_available: true,
    parameter_ranges_loaded: true,
    output_directory_writable: true,
    errors: [],
    warnings: [],
  },
  uptime: 60,
  active_experiments: 0,
}

const routeFiles = [
  {
    filename: 'default',
    total_routes: 1,
    file_path: '/workspace/dependencies/leaderboard/data/default.xml',
    routes: [
      {
        route_id: '1',
        route_name: 'Route 1',
        route_file: 'default',
        town: 'Town04',
        scenario_count: 1,
        fuzzable_parameter_count: 4,
        primary_scenario_type: 'BackgroundActivity',
      },
    ],
  },
]

const routes = routeFiles[0].routes

function experimentStatus(config: Record<string, unknown>) {
  return {
    id: 'e2e-exp-1',
    name: config.name,
    status: 'created',
    config,
    progress: {
      current_iteration: 0,
      total_iterations: config.num_iterations,
      scenarios_executed: 0,
      total_scenarios: config.num_iterations,
      scenarios_this_iteration: 0,
      best_reward: null,
      collision_found: false,
      elapsed_time: null,
      estimated_remaining: null,
      recent_rewards: [],
      reward_history: [],
      search_method: config.search_method,
      population_size: null,
    },
    created_at: '2026-06-09T00:00:00',
    started_at: null,
    completed_at: null,
    error_message: null,
    output_directory: '/workspace/output/experiment_e2e-exp-1',
  }
}

test('creates a BA experiment through the webpage without localhost backend calls', async ({ page }) => {
  const unexpectedLocalhostRequests: string[] = []
  const backendHttpRequests: string[] = []
  const backendWebSocketUrls: string[] = []
  const consoleConnections: string[] = []
  let startRequests = 0
  let createdExperiment = experimentStatus({
    name: 'E2E BA Workflow',
    route_id: '1',
    route_name: 'Route 1',
    route_file: 'default',
    search_method: 'random',
    agent: 'ba',
    num_iterations: 1,
    timeout_seconds: 30,
    headless: true,
    random_seed: 7,
    reward_function: 'collision',
  })

  page.on('request', (request) => {
    const url = request.url()
    const parsedUrl = new URL(url)
    if (parsedUrl.port === '8089') {
      backendHttpRequests.push(url)
    }
    if (parsedUrl.hostname === 'localhost' && parsedUrl.port === '8089') {
      unexpectedLocalhostRequests.push(url)
    }
  })
  await page.routeWebSocket('**/ws/console/e2e-exp-1', (websocket) => {
    backendWebSocketUrls.push(websocket.url())
    consoleConnections.push('connected')
    websocket.send(JSON.stringify({ type: 'log', message: 'E2E console connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())

    if (url.pathname === '/health') {
      await route.fulfill({ json: { status: 'healthy', version: '1.0.0' } })
      return
    }

    if (url.pathname === '/api/config/info') {
      await route.fulfill({ json: systemInfo })
      return
    }

    if (url.pathname === '/api/experiments' && request.method() === 'GET') {
      await route.fulfill({ json: [] })
      return
    }

    if (url.pathname === '/api/scenarios/files') {
      await route.fulfill({ json: routeFiles })
      return
    }

    if (url.pathname === '/api/scenarios/default') {
      await route.fulfill({ json: routes })
      return
    }

    if (url.pathname === '/api/experiments' && request.method() === 'POST') {
      const body = request.postDataJSON()
      createdExperiment = experimentStatus(body.config)
      await route.fulfill({ status: 201, json: createdExperiment })
      return
    }

    if (url.pathname === '/api/experiments/e2e-exp-1') {
      await route.fulfill({ json: createdExperiment })
      return
    }

    if (url.pathname === '/api/experiments/e2e-exp-1/start' && request.method() === 'POST') {
      startRequests += 1
      createdExperiment = {
        ...createdExperiment,
        status: 'running',
        started_at: '2026-06-09T00:01:00',
      }
      await route.fulfill({ json: createdExperiment })
      return
    }

    if (url.pathname === '/api/experiments/e2e-exp-1/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  await expect(page.getByText('Online')).toBeVisible()

  await page.getByRole('link', { name: /New Experiment/ }).first().click()
  await expect(page.getByRole('heading', { name: 'New Experiment' })).toBeVisible()

  await page.locator('input[name="name"]').fill('E2E BA Workflow')
  await page.locator('select[name="route_file"]').selectOption('default')
  await page.locator('select[name="route_id"]').selectOption('1')
  await page.locator('select[name="agent"]').selectOption('ba')
  await page.locator('input[name="num_iterations"]').fill('1')
  await page.locator('input[name="timeout_seconds"]').fill('30')
  await page.locator('input[name="headless"]').check()

  await page.getByRole('button', { name: 'Create Experiment' }).click()

  await expect(page).toHaveURL(/\/experiment\/e2e-exp-1$/)
  await expect(page.locator('h1', { hasText: 'E2E BA Workflow' })).toBeVisible()
  await page.getByRole('button', { name: 'Start' }).click()
  await expect(page.getByRole('button', { name: 'Stop' })).toBeVisible()
  await expect.poll(() => backendWebSocketUrls.length).toBeGreaterThan(0)
  await expect.poll(() => consoleConnections.length).toBeGreaterThan(0)

  const pageHost = new URL(page.url()).hostname
  expect(startRequests).toBe(1)
  expect(unexpectedLocalhostRequests).toEqual([])
  expect(backendHttpRequests.every((url) => new URL(url).hostname === pageHost)).toBe(true)
  expect(backendWebSocketUrls.every((url) => {
    const parsedUrl = new URL(url)
    return parsedUrl.hostname === pageHost
      && parsedUrl.port === '8089'
      && parsedUrl.pathname === '/ws/console/e2e-exp-1'
  })).toBe(true)
})
