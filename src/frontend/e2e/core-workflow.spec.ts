import { expect, test } from '@playwright/test'

const systemInfo = {
  version: '1.0.0',
  python_version: '3.12',
  available_search_methods: [
    {
      name: 'random',
      label: 'Random Search',
      description: 'Random baseline',
      default_parameters: { iterations: 10 },
      parameter_ranges: { iterations: [1, 1000] },
      is_available: true,
      requires_library: null,
    },
    {
      name: 'de',
      label: 'Differential Evolution',
      description: 'Population global search',
      default_parameters: { de_pop_size: 20, de_mutation: 0.8, de_recombination: 0.7 },
      parameter_ranges: { de_pop_size: [4, 200] },
      is_available: true,
      requires_library: null,
    },
    {
      name: 'sa',
      label: 'Simulated Annealing',
      description: 'Cooling schedule search',
      default_parameters: { sa_initial_temperature: 5, sa_cooling_rate: 0.85, sa_step_scale: 0.2 },
      parameter_ranges: { sa_step_scale: [0.01, 1] },
      is_available: true,
      requires_library: null,
    },
    {
      name: 'bo',
      label: 'Bayesian Optimization',
      description: 'Surrogate-guided search',
      default_parameters: { bo_initial_samples: 3, bo_candidate_pool: 64, bo_exploration: 1 },
      parameter_ranges: { bo_candidate_pool: [4, 128] },
      is_available: true,
      requires_library: null,
    },
  ],
  available_reward_functions: [
    {
      name: 'collision',
      description: 'Binary collision detection',
      parameters: {},
      parameter_ranges: {},
      formula: '0 if collision_flag else 1',
      pseudocode: 'return collision result',
      variables: ['collision_flag'],
      is_default: false,
      is_active: true,
    },
    {
      name: 'weighted_multi',
      description: 'Weighted combination of TTC, distance, and velocity',
      parameters: { ttc_weight: 0.5, distance_weight: 0.3, velocity_weight: 0.2 },
      parameter_ranges: { ttc_weight: [0, 5], distance_weight: [0, 5], velocity_weight: [0, 5] },
      formula: 'ttc_weight*min_ttc + distance_weight*distance + velocity_weight/(ego_velocity + 1)',
      pseudocode: 'sum configured components',
      variables: ['min_ttc', 'distance', 'ego_velocity'],
      is_default: false,
      is_active: true,
    },
    {
      name: 'custom',
      description: 'User-defined arithmetic formula',
      parameters: { formula: 'min_ttc + distance * 0.1' },
      parameter_ranges: {},
      formula: 'user supplied expression',
      pseudocode: 'evaluate validated expression',
      variables: ['collision_flag', 'min_ttc', 'distance', 'ego_velocity'],
      is_default: false,
      is_active: true,
    },
  ],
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
    total_routes: 3,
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
      {
        route_id: '2',
        route_name: 'Downtown merge',
        route_file: 'default',
        town: 'Town05',
        scenario_count: 3,
        fuzzable_parameter_count: 12,
        primary_scenario_type: 'VehicleTurningRoute',
      },
      {
        route_id: '3',
        route_name: 'Empty calibration',
        route_file: 'default',
        town: 'Town04',
        scenario_count: 0,
        fuzzable_parameter_count: 0,
        primary_scenario_type: null,
      },
    ],
  },
]

const routes = routeFiles[0].routes

const completedExperimentList = [
  {
    id: 'hist-exp-1',
    name: 'History Duration With Server Field',
    status: 'completed',
    route_id: '1',
    route_name: 'Route 1',
    route_file: 'default',
    search_method: 'de',
    agent: 'ba',
    created_at: '2026-06-09T00:00:00',
    started_at: '2026-06-09T00:01:00',
    completed_at: '2026-06-09T00:03:05',
    duration_seconds: 125,
    server_time: '2026-06-09T00:03:05',
    planned_iterations: 2,
    completed_iterations: 2,
    planned_scenarios: 40,
    completed_scenarios: 40,
    best_reward: 0.42,
    collision_found: false,
  },
  {
    id: 'hist-exp-2',
    name: 'History Duration From Timestamps',
    status: 'completed',
    route_id: '1',
    route_name: 'Route 1',
    route_file: 'default',
    search_method: 'sa',
    agent: 'ba',
    created_at: '2026-06-09T00:00:00',
    started_at: '2026-06-09T00:04:00',
    completed_at: '2026-06-09T00:07:00',
    duration_seconds: null,
    server_time: '2026-06-09T00:07:00',
    planned_iterations: 3,
    completed_iterations: 3,
    planned_scenarios: 3,
    completed_scenarios: 3,
    best_reward: 0.35,
    collision_found: true,
  },
]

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
  let startResponses = 0
  let releaseStart: () => void
  const startGate = new Promise<void>((resolve) => {
    releaseStart = resolve
  })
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
      await startGate
      createdExperiment = {
        ...createdExperiment,
        status: 'created',
        started_at: '2026-06-09T00:01:00',
      }
      await route.fulfill({ json: createdExperiment })
      startResponses += 1
      return
    }

    if (url.pathname === '/api/experiments/e2e-exp-1/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/e2e-exp-1/artifacts') {
      await route.fulfill({ status: 404, json: { detail: 'Not Found' } })
      return
    }

    if (url.pathname === '/api/results/video/e2e-exp-1') {
      await route.fulfill({
        json: {
          available: false,
          status: 'missing',
          filename: null,
          size: null,
          modified: null,
          mime_type: null,
          stream_url: null,
          message: 'No browser-playable simulation video artifact is available for this experiment.',
        },
      })
      return
    }

    if (url.pathname === '/api/results/files/e2e-exp-1') {
      await route.fulfill({ json: [] })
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
  await expect(page.getByRole('link', { name: /Experiment Details/ })).toHaveAttribute('aria-current', 'page')
  await expect(page.getByRole('link', { name: /New Experiment/ }).first()).not.toHaveClass(/bg-indigo-100/)
  await expect(page.getByRole('button', { name: /Show full configuration/ })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Experiment Configuration' })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Simulation Video' })).toBeVisible()
  await expect(page.getByText('No browser-playable simulation video artifact is available for this experiment.')).toBeVisible()
  await page.getByRole('button', { name: 'Start' }).click()
  await expect(page.getByRole('button', { name: 'Waiting to launch...' })).toBeDisabled()
  releaseStart()
  await expect.poll(() => startResponses).toBe(1)
  await expect(page.getByRole('button', { name: 'Waiting to launch...' })).toBeDisabled()
  createdExperiment = {
    ...createdExperiment,
    status: 'running',
  }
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

test('creates default-route experiments with multiple methods, rewards, and iterations', async ({ page }) => {
  const submittedConfigs: Record<string, unknown>[] = []
  let experimentCounter = 0
  let currentExperiment = experimentStatus({})

  await page.routeWebSocket('**/ws/console/**', (websocket) => {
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
      submittedConfigs.push(body.config)
      experimentCounter += 1
      currentExperiment = {
        ...experimentStatus(body.config),
        id: `e2e-exp-${experimentCounter}`,
      }
      await route.fulfill({ status: 201, json: currentExperiment })
      return
    }

    if (url.pathname.startsWith('/api/experiments/e2e-exp-')) {
      await route.fulfill({ json: currentExperiment })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  async function createExperiment({
    name,
    method,
    reward,
    iterations,
    customFormula,
  }: {
    name: string
    method: string
    reward: string
    iterations: string
    customFormula?: string
  }) {
    await page.goto('/experiment')
    await page.locator('input[name="name"]').fill(name)
    await page.locator('select[name="route_file"]').selectOption('default')
    await page.locator('select[name="route_id"]').selectOption('1')
    await page.locator('select[name="search_method"]').selectOption(method)
    await page.locator('select[name="reward_function"]').selectOption(reward)
    await page.locator('select[name="agent"]').selectOption('ba')
    await page.locator('input[name="num_iterations"]').fill(iterations)
    await page.locator('input[name="timeout_seconds"]').fill('30')
    await page.locator('input[name="headless"]').check()
    if (customFormula) {
      await page.locator('textarea[name="custom_reward_formula"]').fill(customFormula)
    }
    await page.getByRole('button', { name: 'Create Experiment' }).click()
    await expect(page).toHaveURL(/\/experiment\/e2e-exp-\d+$/)
  }

  await createExperiment({
    name: 'E2E DE Weighted',
    method: 'de',
    reward: 'weighted_multi',
    iterations: '3',
  })
  await createExperiment({
    name: 'E2E SA Custom',
    method: 'sa',
    reward: 'custom',
    iterations: '3',
    customFormula: 'min_ttc + distance * 0.1 - collision_flag * 10',
  })
  await createExperiment({
    name: 'E2E BO Collision',
    method: 'bo',
    reward: 'collision',
    iterations: '3',
  })

  expect(submittedConfigs).toHaveLength(3)
  expect(submittedConfigs[0]).toMatchObject({
    route_file: 'default',
    route_id: '1',
    search_method: 'de',
    reward_function: 'weighted_multi',
    num_iterations: 3,
  })
  expect(submittedConfigs[0].reward_config).toEqual({
    ttc_weight: 0.5,
    distance_weight: 0.3,
    velocity_weight: 0.2,
  })
  expect(submittedConfigs[1]).toMatchObject({
    route_file: 'default',
    route_id: '1',
    search_method: 'sa',
    reward_function: 'custom',
    num_iterations: 3,
    custom_reward_formula: 'min_ttc + distance * 0.1 - collision_flag * 10',
  })
  expect(submittedConfigs[2]).toMatchObject({
    route_file: 'default',
    route_id: '1',
    search_method: 'bo',
    reward_function: 'collision',
    num_iterations: 3,
  })
  expect(submittedConfigs.every((config) => config.search_method !== 'random')).toBe(true)
})

test('configuration redesign exposes fallback search and reward catalogs', async ({ page }) => {
  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/config') {
      await route.fulfill({
        json: {
          carla_path: '/opt/carla',
          default_timeout: 60,
          restart_gap: 25,
          max_concurrent_experiments: 2,
          default_iterations: 25,
          default_search_method: 'pso',
          default_reward_function: 'ttc',
          output_directory: '/workspace/output',
          max_file_size: 104857600,
          cleanup_after_days: 30,
          enable_headless: true,
          log_level: 'INFO',
          enable_authentication: false,
          session_timeout: 3600,
        },
      })
      return
    }

    if (url.pathname === '/api/config/status') {
      await route.fulfill({ json: systemInfo.system_status })
      return
    }

    if (url.pathname === '/api/config/info') {
      await route.fulfill({
        json: {
          ...systemInfo,
          available_search_methods: [],
          available_reward_functions: [],
        },
      })
      return
    }

    if (url.pathname === '/api/config/parameters') {
      await route.fulfill({
        json: [
          {
            parameter_name: 'speed',
            min_value: 0,
            max_value: 20,
            default_value: 10,
            description: 'Vehicle speed',
            unit: 'm/s',
            scenario_type: 'default',
          },
        ],
      })
      return
    }

    if (url.pathname === '/api/scenarios/files') {
      await route.fulfill({ json: routeFiles })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/configuration')

  await expect(page.getByRole('heading', { name: 'System Configuration' })).toBeVisible()
  await expect(page.locator('select[name="default_search_method"]')).toContainText('Particle Swarm Optimization')
  await expect(page.locator('select[name="default_reward_function"]')).toContainText('Safety Margin')

  await page.getByRole('button', { name: 'Search Algorithms' }).click()
  await expect(page.getByText('Differential Evolution')).toBeVisible()
  await expect(page.getByText('Genetic Algorithm')).toBeVisible()

  await page.getByRole('button', { name: 'Reward Functions' }).click()
  await expect(page.getByRole('heading', { name: 'Weighted Multi' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Custom' })).toBeVisible()

  await page.getByRole('button', { name: 'Routes' }).click()
  await expect(page.getByRole('heading', { name: 'Route Situation' })).toBeVisible()
  const downtownRoute = page.getByRole('article').filter({ hasText: 'Downtown merge' })
  await expect(downtownRoute).toBeVisible()
  await expect(downtownRoute.getByText('3 scenarios')).toBeVisible()
  await expect(downtownRoute.getByText('12 fuzzable parameters')).toBeVisible()
  await expect(downtownRoute.getByText('Fuzzing inputs')).toBeVisible()
  await expect(page.getByText('No scenarios')).toBeVisible()
})

test('dashboard and history show uptime plus experiment execution duration without server time', async ({ page }) => {
  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/config/info') {
      await route.fulfill({
        json: {
          ...systemInfo,
          uptime: 3661,
        },
      })
      return
    }

    if (url.pathname === '/api/experiments') {
      await route.fulfill({ json: completedExperimentList })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/')
  await expect(page.getByText('1h 1m', { exact: true })).toBeVisible()
  await expect(page.getByText('Run 2m 5s', { exact: true })).toBeVisible()

  await page.goto('/history')
  await expect(page.getByText('History Duration With Server Field')).toBeVisible()
  await expect(page.getByText('2m 5s')).toBeVisible()
  await expect(page.getByText('History Duration From Timestamps')).toBeVisible()
  await expect(page.getByText('3m 0s')).toBeVisible()
  await expect(page.getByRole('columnheader', { name: 'Server Time' })).toHaveCount(0)
  await expect(page.getByRole('columnheader', { name: 'Created' })).toBeVisible()
})
