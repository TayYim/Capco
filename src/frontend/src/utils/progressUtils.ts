import type { ExperimentData } from '../types'

export interface PrimaryProgress {
  current: number
  total: number
  percentage: number
  label: string
  subtitle: string
}

export interface SecondaryProgress {
  optimization_progress: string
  current_iteration_progress: string
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max)
}

function getPopulationSize(experiment: ExperimentData): number {
  const { progress, config } = experiment

  if (!progress || config.search_method === 'random') {
    return 1
  }

  return progress.population_size || config.pso_pop_size || config.ga_pop_size || 0
}

function getCompletedOptimizationIterations(experiment: ExperimentData, completedScenarioWork: number): number {
  const { progress } = experiment

  if (!progress) {
    return 0
  }

  const totalIterations = progress.total_iterations || 0
  const populationSize = getPopulationSize(experiment)
  if (!populationSize) {
    return clamp(progress.current_iteration || 0, 0, totalIterations)
  }

  return clamp(Math.floor(completedScenarioWork / populationSize), 0, totalIterations)
}

/**
 * Get the primary progress display based on search method
 */
export function getPrimaryProgress(experiment: ExperimentData): PrimaryProgress {
  const { progress, config } = experiment
  
  if (!progress) {
    return {
      current: 0,
      total: 100,
      percentage: 0,
      label: 'Progress',
      subtitle: 'No progress data available'
    }
  }

  const totalScenarioWork = progress.total_scenarios || progress.total_iterations
  const completedScenarioWork = clamp(progress.scenarios_executed || 0, 0, totalScenarioWork)
  const percentage = totalScenarioWork > 0
    ? (completedScenarioWork / totalScenarioWork) * 100
    : 0
  
  if (config.search_method === 'random') {
    // For random, one completed scenario equals one completed iteration.
    return {
      current: completedScenarioWork,
      total: totalScenarioWork,
      percentage,
      label: 'Iterations',
      subtitle: `${completedScenarioWork} scenarios executed`
    }
  } else {
    // For PSO/GA: show scenarios (actual work done)
    const completedIterations = getCompletedOptimizationIterations(experiment, completedScenarioWork)
    return {
      current: completedScenarioWork,
      total: totalScenarioWork,
      percentage,
      label: 'Scenarios',
      subtitle: `Completed iterations ${completedIterations}/${progress.total_iterations}`
    }
  }
}

/**
 * Get secondary progress information for PSO/GA methods
 */
export function getSecondaryProgress(experiment: ExperimentData): SecondaryProgress | null {
  const { progress, config } = experiment
  
  if (!progress || config.search_method === 'random') {
    return null
  }

  const totalScenarioWork = progress.total_scenarios || progress.total_iterations
  const completedScenarioWork = clamp(progress.scenarios_executed || 0, 0, totalScenarioWork)
  const completedIterations = getCompletedOptimizationIterations(experiment, completedScenarioWork)
  
  return {
    optimization_progress: `${completedIterations} / ${progress.total_iterations} completed`,
    current_iteration_progress: `${progress.scenarios_this_iteration} / ${progress.population_size || 0} scenarios in current population`
  }
}

/**
 * Format progress percentage for display
 */
export function formatProgressPercentage(percentage: number): string {
  return `${getProgressPercentageValue(percentage)}%`
}

/**
 * Get the integer percentage value used for visible text and ARIA.
 */
export function getProgressPercentageValue(percentage: number): number {
  return Math.floor(clamp(percentage, 0, 100))
}

/**
 * Check if progress should show fast polling (running experiments)
 */
export function shouldUseFastPolling(experiment: ExperimentData): boolean {
  return experiment.status === 'running'
}

/**
 * Get polling interval based on experiment status
 */
export function getPollingInterval(experiment: ExperimentData): number {
  if (experiment.status === 'running') {
    return 2000 // 2 seconds for running experiments
  }
  return 10000 // 10 seconds for other statuses
}
