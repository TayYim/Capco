import { describe, expect, it } from 'vitest'
import { formatProgressPercentage, getPollingInterval, getPrimaryProgress, getSecondaryProgress } from './progressUtils'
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

  it('does not show complete random progress until the scenario has finished', () => {
    const progress = getPrimaryProgress(experiment({
      progress: {
        current_iteration: 4,
        total_iterations: 4,
        scenarios_executed: 3,
        total_scenarios: 4,
        scenarios_this_iteration: 0,
        collision_found: false,
        recent_rewards: [],
        reward_history: [],
        search_method: 'random',
      },
    }))

    expect(progress).toMatchObject({
      current: 3,
      total: 4,
      percentage: 75,
      label: 'Iterations',
      subtitle: '3 scenarios executed',
    })
    expect(formatProgressPercentage(progress.percentage)).toBe('75%')
  })

  it('does not round near-complete progress up to 100 percent', () => {
    const progress = getPrimaryProgress(experiment({
      progress: {
        current_iteration: 200,
        total_iterations: 200,
        scenarios_executed: 199,
        total_scenarios: 200,
        scenarios_this_iteration: 0,
        collision_found: false,
        recent_rewards: [],
        reward_history: [],
        search_method: 'random',
      },
    }))

    expect(progress.percentage).toBe(99.5)
    expect(formatProgressPercentage(progress.percentage)).toBe('99%')
  })

  it('uses completed scenario work for PSO progress instead of the started optimization iteration', () => {
    const progress = getPrimaryProgress(experiment({
      config: {
        ...experiment().config,
        search_method: 'pso',
        num_iterations: 2,
        pso_pop_size: 4,
      },
      progress: {
        current_iteration: 2,
        total_iterations: 2,
        scenarios_executed: 4,
        total_scenarios: 8,
        scenarios_this_iteration: 0,
        collision_found: false,
        recent_rewards: [],
        reward_history: [],
        search_method: 'pso',
        population_size: 4,
      },
    }))

    expect(progress).toMatchObject({
      current: 4,
      total: 8,
      percentage: 50,
      label: 'Scenarios',
      subtitle: 'Completed iterations 1/2',
    })
    expect(formatProgressPercentage(progress.percentage)).toBe('50%')
  })

  it('labels partial PSO populations as completed iterations without hiding scenario progress', () => {
    const psoExperiment = experiment({
      config: {
        ...experiment().config,
        search_method: 'pso',
        num_iterations: 2,
        pso_pop_size: 4,
      },
      progress: {
        current_iteration: 0,
        total_iterations: 2,
        scenarios_executed: 2,
        total_scenarios: 8,
        scenarios_this_iteration: 2,
        collision_found: false,
        recent_rewards: [],
        reward_history: [],
        search_method: 'pso',
        population_size: 4,
      },
    })

    expect(getPrimaryProgress(psoExperiment)).toMatchObject({
      current: 2,
      total: 8,
      percentage: 25,
      subtitle: 'Completed iterations 0/2',
    })
    expect(getSecondaryProgress(psoExperiment)).toMatchObject({
      optimization_progress: '0 / 2 completed',
      current_iteration_progress: '2 / 4 scenarios in current population',
    })
  })

  it('uses completed scenario work for GA progress and clamps over-counts', () => {
    const progress = getPrimaryProgress(experiment({
      config: {
        ...experiment().config,
        search_method: 'ga',
        num_iterations: 2,
        ga_pop_size: 3,
      },
      progress: {
        current_iteration: 2,
        total_iterations: 2,
        scenarios_executed: 7,
        total_scenarios: 6,
        scenarios_this_iteration: 3,
        collision_found: false,
        recent_rewards: [],
        reward_history: [],
        search_method: 'ga',
        population_size: 3,
      },
    }))

    expect(progress).toMatchObject({
      current: 6,
      total: 6,
      percentage: 100,
      label: 'Scenarios',
      subtitle: 'Completed iterations 2/2',
    })
    expect(formatProgressPercentage(progress.percentage)).toBe('100%')
  })

  it('keeps completed early experiments below 100 when planned work did not finish', () => {
    const progress = getPrimaryProgress(experiment({
      status: 'completed',
      progress: {
        current_iteration: 4,
        total_iterations: 4,
        scenarios_executed: 1,
        total_scenarios: 4,
        scenarios_this_iteration: 1,
        collision_found: true,
        recent_rewards: [0],
        reward_history: [],
        search_method: 'random',
      },
    }))

    expect(progress).toMatchObject({
      current: 1,
      total: 4,
      percentage: 25,
    })
    expect(formatProgressPercentage(progress.percentage)).toBe('25%')
  })

  it('polls running experiments faster than completed experiments', () => {
    expect(getPollingInterval(experiment({ status: 'running' }))).toBe(2000)
    expect(getPollingInterval(experiment({ status: 'completed' }))).toBe(10000)
  })
})
