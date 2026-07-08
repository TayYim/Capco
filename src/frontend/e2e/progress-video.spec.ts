import { expect, test } from '@playwright/test'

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

const partialFinalIterationExperiment = {
  id: 'progress-video-exp',
  name: 'Progress Video Fixture',
  status: 'running',
  config: {
    name: 'Progress Video Fixture',
    route_id: '1',
    route_name: 'Route 1',
    route_file: 'default',
    search_method: 'random',
    agent: 'ba',
    num_iterations: 4,
    timeout_seconds: 30,
    headless: true,
    random_seed: 7,
    reward_function: 'collision',
  },
  progress: {
    current_iteration: 4,
    total_iterations: 4,
    scenarios_executed: 3,
    total_scenarios: 4,
    scenarios_this_iteration: 0,
    best_reward: null,
    collision_found: false,
    elapsed_time: null,
    estimated_remaining: null,
    recent_rewards: [],
    reward_history: [],
    search_method: 'random',
    population_size: null,
  },
  created_at: '2026-06-09T00:00:00',
  started_at: '2026-06-09T00:01:00',
  completed_at: null,
  error_message: null,
  output_directory: '/workspace/output/experiment_progress-video-exp',
}

test('progress and video states use completed work and current backend host', async ({ page }) => {
  const backendHttpRequests: string[] = []
  const unexpectedLocalhostRequests: string[] = []

  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.port === '8089') {
      backendHttpRequests.push(request.url())
    }
    if (url.hostname === 'localhost' && url.port === '8089') {
      unexpectedLocalhostRequests.push(request.url())
    }
  })

  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({ json: partialFinalIterationExperiment })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
      await route.fulfill({
        json: {
          available: false,
          status: 'running',
          filename: null,
          size: null,
          modified: null,
          mime_type: null,
          stream_url: null,
          message: 'Simulation video will appear when a compressed artifact is available.',
        },
      })
      return
    }

    if (url.pathname === '/api/scenarios/files') {
      await route.fulfill({ json: routeFiles })
      return
    }

    if (url.pathname === '/api/scenarios/default') {
      await route.fulfill({ json: routeFiles[0].routes })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.getByRole('heading', { name: 'Progress Video Fixture', level: 1 })).toBeVisible()
  await expect(page.getByText('3 / 4').first()).toBeVisible()
  await expect(page.getByText('75%')).toBeVisible()
  await expect(page.getByRole('progressbar', { name: 'Iterations progress' })).toHaveAttribute('aria-valuenow', '75')
  await expect(page.getByText('100%')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Simulation Video' })).toBeVisible()
  await expect(page.getByText('Simulation video will appear when a compressed artifact is available.')).toBeVisible()

  const pageHost = new URL(page.url()).hostname
  expect(unexpectedLocalhostRequests).toEqual([])
  expect(backendHttpRequests.every((url) => new URL(url).hostname === pageHost)).toBe(true)
})

test('running reward chart updates from progress websocket messages', async ({ page }) => {
  let experimentRequests = 0

  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.routeWebSocket('**/ws/progress/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'connection', status: 'connected' }))
    setTimeout(() => {
      websocket.send(JSON.stringify({
        type: 'progress',
        data: {
          ...partialFinalIterationExperiment.progress,
          current_iteration: 3,
          scenarios_executed: 3,
          best_reward: 0.1,
          recent_rewards: [0.3, 0.2, 0.1],
          reward_history: [
            { scenario_number: 1, iteration: 1, reward: 0.3 },
            { scenario_number: 2, iteration: 2, reward: 0.2 },
            { scenario_number: 3, iteration: 3, reward: 0.1 },
          ],
        },
      }))
    }, 100)
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      experimentRequests += 1
      await route.fulfill({ json: partialFinalIterationExperiment })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
      await route.fulfill({
        json: {
          available: false,
          status: 'running',
          filename: null,
          size: null,
          modified: null,
          mime_type: null,
          stream_url: null,
          message: 'Simulation video will appear when a compressed artifact is available.',
        },
      })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp/artifacts') {
      await route.fulfill({ json: [] })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.getByText('Waiting for reward data...')).toBeVisible()
  await expect(page.getByText('Best', { exact: true })).toBeVisible()
  await expect(page.getByText('0.100').first()).toBeVisible()
  await expect(page.getByText('3/4').first()).toBeVisible()

  await expect.poll(() => experimentRequests).toBeGreaterThan(1)
  await expect(page.getByText('0.100').first()).toBeVisible()
  await expect(page.getByText('3/4').first()).toBeVisible()
})

test('near-complete progress stays below 100 percent until all planned scenarios finish', async ({ page }) => {
  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({
        json: {
          ...partialFinalIterationExperiment,
          progress: {
            ...partialFinalIterationExperiment.progress,
            current_iteration: 200,
            total_iterations: 200,
            scenarios_executed: 199,
            total_scenarios: 200,
          },
        },
      })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
      await route.fulfill({
        json: {
          available: false,
          status: 'running',
          filename: null,
          size: null,
          modified: null,
          mime_type: null,
          stream_url: null,
          message: 'Simulation video will appear when a compressed artifact is available.',
        },
      })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.getByText('199 / 200').first()).toBeVisible()
  await expect(page.getByText('99%')).toBeVisible()
  await expect(page.getByRole('progressbar', { name: 'Iterations progress' })).toHaveAttribute('aria-valuenow', '99')
  await expect(page.getByText('100%')).toHaveCount(0)
})

test('PSO progress labels completed populations from scenario work', async ({ page }) => {
  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({
        json: {
          ...partialFinalIterationExperiment,
          config: {
            ...partialFinalIterationExperiment.config,
            search_method: 'pso',
            num_iterations: 2,
            pso_pop_size: 4,
          },
          progress: {
            ...partialFinalIterationExperiment.progress,
            search_method: 'pso',
            current_iteration: 2,
            total_iterations: 2,
            scenarios_executed: 4,
            total_scenarios: 8,
            scenarios_this_iteration: 0,
            population_size: 4,
          },
        },
      })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
      await route.fulfill({
        json: {
          available: false,
          status: 'running',
          filename: null,
          size: null,
          modified: null,
          mime_type: null,
          stream_url: null,
          message: 'Simulation video will appear when a compressed artifact is available.',
        },
      })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.getByText('4 / 8').first()).toBeVisible()
  await expect(page.getByText('50%')).toBeVisible()
  await expect(page.getByText('Completed iterations 1/2')).toBeVisible()
  await expect(page.getByText('1 / 2 completed')).toBeVisible()
  await expect(page.getByText('Completed iterations 2/2')).toHaveCount(0)
})

test('non-random three-iteration progress keeps data, progress, logs, and video visible', async ({ page }) => {
  await page.setViewportSize({ width: 1800, height: 1100 })

  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({
        json: {
          ...partialFinalIterationExperiment,
          name: 'Non-Random Progress Fixture',
          status: 'completed',
          config: {
            ...partialFinalIterationExperiment.config,
            name: 'Non-Random Progress Fixture',
            search_method: 'sa',
            num_iterations: 3,
          },
          progress: {
            ...partialFinalIterationExperiment.progress,
            search_method: 'sa',
            current_iteration: 3,
            total_iterations: 3,
            scenarios_executed: 3,
            total_scenarios: 3,
            scenarios_this_iteration: 0,
            best_reward: 0.1,
            reward_history: [
              { scenario_number: 1, iteration: 1, reward: 0.3 },
              { scenario_number: 2, iteration: 2, reward: 0.2 },
              { scenario_number: 3, iteration: 3, reward: 0.1 },
            ],
          },
          completed_at: '2026-06-09T00:03:00',
        },
      })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({
        json: {
          logs: [
            { level: 'INFO', message: '[Progress] Total iterations: 3', timestamp: '2026-06-09T00:00:00' },
            { level: 'PROGRESS', message: 'iteration 3/3 complete', timestamp: '2026-06-09T00:03:00' },
          ],
        },
      })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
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

    if (url.pathname === '/api/results/video/progress-video-exp/artifacts') {
      await route.fulfill({ status: 404, json: { detail: 'Not Found' } })
      return
    }

    if (url.pathname === '/api/results/files/progress-video-exp') {
      await route.fulfill({ json: [] })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.getByRole('heading', { name: 'Non-Random Progress Fixture', level: 1 })).toBeVisible()
  await expect(page.getByText('3 / 3').first()).toBeVisible()
  await expect(page.getByText('100%')).toBeVisible()
  await expect(page.getByRole('progressbar', { name: 'Scenarios progress' })).toHaveAttribute('aria-valuenow', '100')
  await expect(page.getByText('Completed iterations 3/3')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Experiment Data' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Experiment Logs' })).toBeVisible()
  await expect(page.getByText('iteration 3/3 complete')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Simulation Video' })).toBeVisible()
  await expect(page.getByText('No browser-playable simulation video artifact is available for this experiment.')).toBeVisible()

  const logsBox = await page.getByRole('heading', { name: 'Experiment Logs' }).boundingBox()
  const videoBox = await page.getByRole('heading', { name: 'Simulation Video' }).boundingBox()
  expect(logsBox).not.toBeNull()
  expect(videoBox).not.toBeNull()
  expect(videoBox!.y).toBeGreaterThan(logsBox!.y)
  expect(Math.abs(videoBox!.x - logsBox!.x)).toBeLessThan(40)
})

test('missing video metadata route waits while experiment is running', async ({ page }) => {
  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({ json: partialFinalIterationExperiment })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
      await route.fulfill({ status: 404, json: { detail: 'Not Found' } })
      return
    }

    if (url.pathname === '/api/results/files/progress-video-exp') {
      await route.fulfill({ json: [] })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.getByText('Waiting for the experiment to produce a simulation video.')).toBeVisible()
  await expect(page.getByText('Unable to load simulation video metadata.')).toHaveCount(0)
})

test('missing video metadata route falls back to completed video artifact files', async ({ page }) => {
  const downloadRequests: string[] = []

  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({
        json: {
          ...partialFinalIterationExperiment,
          status: 'failed',
          progress: {
            ...partialFinalIterationExperiment.progress,
            scenarios_executed: 2,
            total_scenarios: 2,
          },
          completed_at: '2026-06-09T00:02:00',
          error_message: 'Experiment subprocess failed with return code 1',
        },
      })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
      await route.fulfill({ status: 404, json: { detail: 'Not Found' } })
      return
    }

    if (url.pathname === '/api/results/files/progress-video-exp') {
      await route.fulfill({
        json: [
          {
            name: 'simulation.mp4',
            size: 9097412,
            modified: '2026-06-09T00:02:00',
            type: 'video/mp4',
          },
        ],
      })
      return
    }

    if (url.pathname === '/api/results/download/progress-video-exp/simulation.mp4') {
      downloadRequests.push(route.request().url())
      await route.fulfill({
        status: 200,
        headers: {
          'Content-Type': 'video/mp4',
          'Content-Length': '1',
        },
        body: Buffer.from([0]),
      })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.getByText('Unable to load simulation video metadata.')).toHaveCount(0)
  const video = page.locator('video[aria-label="Simulation video"]')
  await expect(video).toBeVisible()

  const src = await video.getAttribute('src')
  expect(src).toBeTruthy()
  const parsed = new URL(src!)
  const pageUrl = new URL(page.url())
  expect(parsed.hostname).toBe(pageUrl.hostname)
  expect(parsed.port).toBe('8089')
  expect(parsed.pathname).toBe('/api/results/download/progress-video-exp/simulation.mp4')

  await video.evaluate((element: HTMLVideoElement) => element.load())
  await expect.poll(() => downloadRequests.length).toBeGreaterThan(0)
})

test('unavailable video metadata still falls back to completed video artifact files', async ({ page }) => {
  const downloadRequests: string[] = []

  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({
        json: {
          ...partialFinalIterationExperiment,
          status: 'completed',
          progress: {
            ...partialFinalIterationExperiment.progress,
            scenarios_executed: 2,
            total_scenarios: 2,
          },
          completed_at: '2026-06-09T00:02:00',
        },
      })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp/artifacts') {
      await route.fulfill({ json: [] })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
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

    if (url.pathname === '/api/results/files/progress-video-exp') {
      await route.fulfill({
        json: [
          {
            name: 'simulation.mp4',
            size: 9097412,
            modified: '2026-06-09T00:02:00',
            type: 'video/mp4',
          },
        ],
      })
      return
    }

    if (url.pathname === '/api/results/download/progress-video-exp/simulation.mp4') {
      downloadRequests.push(route.request().url())
      await route.fulfill({
        status: 200,
        headers: {
          'Content-Type': 'video/mp4',
          'Content-Length': '1',
        },
        body: Buffer.from([0]),
      })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.getByText('No browser-playable simulation video artifact is available for this experiment.')).toHaveCount(0)
  const video = page.locator('video[aria-label="Simulation video"]')
  await expect(video).toBeVisible()

  await video.evaluate((element: HTMLVideoElement) => element.load())
  await expect.poll(() => downloadRequests.length).toBeGreaterThan(0)
})

test('unavailable video metadata ignores nested per-run basenames in generic file fallback', async ({ page }) => {
  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({
        json: {
          ...partialFinalIterationExperiment,
          status: 'completed',
          completed_at: '2026-06-09T00:02:00',
        },
      })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp/artifacts') {
      await route.fulfill({ json: [] })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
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

    if (url.pathname === '/api/results/files/progress-video-exp') {
      await route.fulfill({
        json: [
          {
            name: 'run_0001.mp4',
            size: 1000,
            modified: '2026-06-09T00:02:00',
            type: 'video/mp4',
          },
        ],
      })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.locator('video[aria-label="Simulation video"]')).toHaveCount(0)
  await expect(page.getByText('No browser-playable simulation video artifact is available for this experiment.')).toBeVisible()
})

test('unavailable video metadata keeps legacy message when file listing fails', async ({ page }) => {
  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({
        json: {
          ...partialFinalIterationExperiment,
          status: 'completed',
          completed_at: '2026-06-09T00:02:00',
        },
      })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp/artifacts') {
      await route.fulfill({ json: [] })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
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

    if (url.pathname === '/api/results/files/progress-video-exp') {
      await route.fulfill({ status: 500, json: { detail: 'file listing failed' } })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  await expect(page.getByText('Unable to load simulation video metadata.')).toHaveCount(0)
  await expect(page.locator('video[aria-label="Simulation video"]')).toHaveCount(0)
  await expect(page.getByText('No browser-playable simulation video artifact is available for this experiment.')).toBeVisible()
})

test('ready video uses a stream URL on the current backend host', async ({ page }) => {
  const streamRequests: string[] = []

  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({
        json: {
          ...partialFinalIterationExperiment,
          status: 'completed',
          progress: {
            ...partialFinalIterationExperiment.progress,
            scenarios_executed: 4,
          },
          completed_at: '2026-06-09T00:02:00',
        },
      })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp') {
      await route.fulfill({
        json: {
          available: true,
          status: 'ready',
          filename: 'simulation.mp4',
          size: 10,
          modified: '2026-06-09T00:02:00',
          mime_type: 'video/mp4',
          stream_url: 'http://localhost:8089/api/results/video/progress-video-exp/stream',
          message: null,
        },
      })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp/stream') {
      streamRequests.push(route.request().url())
      await route.fulfill({
        status: 206,
        headers: {
          'Content-Type': 'video/mp4',
          'Accept-Ranges': 'bytes',
          'Content-Range': 'bytes 0-0/1',
          'Content-Length': '1',
        },
        body: Buffer.from([0]),
      })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  const video = page.locator('video[aria-label="Simulation video"]')
  await expect(video).toBeVisible()

  const src = await video.getAttribute('src')
  expect(src).toBeTruthy()
  const parsed = new URL(src!)
  const pageUrl = new URL(page.url())
  expect(parsed.hostname).toBe(pageUrl.hostname)
  expect(parsed.port).toBe('8089')
  expect(parsed.pathname).toBe('/api/results/video/progress-video-exp/stream')

  await video.evaluate((element: HTMLVideoElement) => element.load())
  await expect.poll(() => streamRequests.length).toBeGreaterThan(0)
  expect(streamRequests.every((url) => new URL(url).hostname === pageUrl.hostname)).toBe(true)
})

test('per-run video artifacts can be selected independently', async ({ page }) => {
  const streamRequests: string[] = []

  await page.routeWebSocket('**/ws/console/progress-video-exp', (websocket) => {
    websocket.send(JSON.stringify({ type: 'log', message: 'Progress fixture connected' }))
  })

  await page.route('**:8089/**', async (route) => {
    const url = new URL(route.request().url())

    if (url.pathname === '/api/experiments/progress-video-exp') {
      await route.fulfill({
        json: {
          ...partialFinalIterationExperiment,
          status: 'completed',
          progress: {
            ...partialFinalIterationExperiment.progress,
            scenarios_executed: 4,
            total_scenarios: 4,
          },
          completed_at: '2026-06-09T00:02:00',
        },
      })
      return
    }

    if (url.pathname === '/api/experiments/progress-video-exp/logs') {
      await route.fulfill({ json: { logs: [] } })
      return
    }

    if (url.pathname === '/api/results/video/progress-video-exp/artifacts') {
      await route.fulfill({
        json: [
          {
            available: true,
            status: 'ready',
            artifact_id: 'run_0001',
            label: 'Run 1',
            iteration: null,
            run_number: 1,
            filename: 'run_0001.mp4',
            size: 10,
            modified: '2026-06-09T00:01:00',
            mime_type: 'video/mp4',
            stream_url: '/api/results/video/progress-video-exp/artifacts/run_0001/stream',
            message: null,
          },
          {
            available: true,
            status: 'ready',
            artifact_id: 'run_0002',
            label: 'Run 2',
            iteration: null,
            run_number: 2,
            filename: 'run_0002.mp4',
            size: 10,
            modified: '2026-06-09T00:02:00',
            mime_type: 'video/mp4',
            stream_url: '/api/results/video/progress-video-exp/artifacts/run_0002/stream',
            message: null,
          },
        ],
      })
      return
    }

    if (url.pathname.endsWith('/stream')) {
      streamRequests.push(route.request().url())
      await route.fulfill({
        status: 206,
        headers: {
          'Content-Type': 'video/mp4',
          'Accept-Ranges': 'bytes',
          'Content-Range': 'bytes 0-0/1',
          'Content-Length': '1',
        },
        body: Buffer.from([0]),
      })
      return
    }

    await route.fulfill({ status: 404, json: { detail: `Unhandled E2E route: ${url.pathname}` } })
  })

  await page.goto('/experiment/progress-video-exp')

  const selector = page.getByLabel('Select simulation video')
  await expect(selector).toBeVisible()
  await expect(selector).toHaveValue('run_0001')

  await selector.selectOption('run_0002')

  const video = page.locator('video[aria-label="Simulation video"]')
  await expect(video).toBeVisible()
  const src = await video.getAttribute('src')
  expect(src).toContain('/api/results/video/progress-video-exp/artifacts/run_0002/stream')

  await video.evaluate((element: HTMLVideoElement) => element.load())
  await expect.poll(() => streamRequests.some((url) => url.includes('run_0002'))).toBe(true)
})
