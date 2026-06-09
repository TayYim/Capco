import { describe, expect, it } from 'vitest'
import { getPollingInterval, getPrimaryProgress } from './progressUtils'
import type { ExperimentData } from '../types'

function experiment(overrides: Partial<ExperimentData> = {}): ExperimentData {
  return {
    id: 'exp-1',
    name: 'Short BA Smoke',
    status: 'running',
    config: {
      name: 'Short BA Smoke',
      route_id: '1',
      route_file: 'default',
      search_method: 'random',
      agent: 'ba',
      num_iterations: 4,
      timeout_seconds: 300,
      headless: true,
      random_seed: 7,
      reward_function: 'collision',
    },
    created_at: '2026-06-09T00:00:00Z',
    progress: {
      current_iteration: 2,
      total_iterations: 4,
      scenarios_executed: 2,
      total_scenarios: 4,
      scenarios_this_iteration: 1,
      collision_found: false,
      recent_rewards: [],
      reward_history: [],
      search_method: 'random',
    },
    ...overrides,
  }
}

describe('progressUtils', () => {
  it('uses iteration progress for random experiments', () => {
    expect(getPrimaryProgress(experiment())).toMatchObject({
      current: 2,
      total: 4,
      percentage: 50,
      label: 'Iterations',
      subtitle: '2 scenarios executed',
    })
  })

  it('polls running experiments faster than completed experiments', () => {
    expect(getPollingInterval(experiment({ status: 'running' }))).toBe(2000)
    expect(getPollingInterval(experiment({ status: 'completed' }))).toBe(10000)
  })
})
