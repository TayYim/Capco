import React, { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import type { FieldErrors, UseFormRegister } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import {
  CogIcon,
  WrenchIcon,
  ExclamationTriangleIcon,
  CheckCircleIcon,
  AdjustmentsHorizontalIcon,
  BeakerIcon,
  ChartBarIcon,
  MapIcon
} from '@heroicons/react/24/outline'
import { motion } from 'framer-motion'
import toast from 'react-hot-toast'
import { apiClient } from '../services/api'
import type { SystemConfiguration, ParameterRange, SystemInfo, SearchMethodConfig, RewardFunctionConfig, RouteFileInfo, RouteListItem } from '../types'
import clsx from 'clsx'

// Form validation schemas
const systemConfigSchema = z.object({
  carla_path: z.string().min(1, 'CARLA path is required'),
  default_timeout: z.number().min(30).max(3600),
  max_concurrent_experiments: z.number().min(1).max(10),
  default_iterations: z.number().min(10).max(10000),
  default_search_method: z.string().min(1),
  default_reward_function: z.string().min(1),
  log_level: z.enum(['DEBUG', 'INFO', 'WARNING', 'ERROR']),
  cleanup_after_days: z.number().min(1).max(365),
})

type SystemConfigFormData = z.infer<typeof systemConfigSchema>

const FALLBACK_SEARCH_METHODS: SearchMethodConfig[] = [
  { name: 'random', label: 'Random Search', description: 'Random baseline', default_parameters: {}, parameter_ranges: {}, is_available: true },
  { name: 'de', label: 'Differential Evolution', description: 'Population global search', default_parameters: { de_pop_size: 20, de_mutation: 0.8, de_recombination: 0.7 }, parameter_ranges: {}, is_available: true },
  { name: 'sa', label: 'Simulated Annealing', description: 'Cooling schedule search', default_parameters: { sa_initial_temperature: 5, sa_cooling_rate: 0.85, sa_step_scale: 0.2 }, parameter_ranges: {}, is_available: true },
  { name: 'bo', label: 'Bayesian Optimization', description: 'Surrogate-guided search', default_parameters: { bo_initial_samples: 3, bo_candidate_pool: 64, bo_exploration: 1 }, parameter_ranges: {}, is_available: true },
  { name: 'pso', label: 'Particle Swarm Optimization', description: 'Particle swarm search', default_parameters: { pso_pop_size: 20, pso_w: 0.9, pso_c1: 0.5, pso_c2: 0.3 }, parameter_ranges: {}, is_available: true },
  { name: 'ga', label: 'Genetic Algorithm', description: 'Population genetic search', default_parameters: { ga_pop_size: 30, ga_prob_mut: 0.1 }, parameter_ranges: {}, is_available: true },
]

const FALLBACK_REWARD_FUNCTIONS: RewardFunctionConfig[] = [
  { name: 'collision', description: 'Binary collision detection', parameters: {}, parameter_ranges: {}, variables: ['collision_flag'], is_default: false, is_active: true },
  { name: 'distance', description: 'Distance-based reward', parameters: {}, parameter_ranges: {}, variables: ['distance'], is_default: false, is_active: true },
  { name: 'safety_margin', description: 'Safety margin reward', parameters: {}, parameter_ranges: {}, variables: ['min_ttc', 'distance'], is_default: false, is_active: true },
  { name: 'ttc', description: 'Time-to-collision reward', parameters: {}, parameter_ranges: {}, variables: ['min_ttc'], is_default: true, is_active: true },
  { name: 'ttc_div_dist', description: 'TTC divided by distance', parameters: {}, parameter_ranges: {}, variables: ['min_ttc', 'distance'], is_default: false, is_active: true },
  { name: 'weighted_multi', description: 'Weighted multi-objective reward', parameters: {}, parameter_ranges: {}, variables: ['min_ttc', 'distance', 'ego_velocity'], is_default: false, is_active: true },
  { name: 'custom', description: 'User-defined formula', parameters: {}, parameter_ranges: {}, variables: ['collision_flag', 'min_ttc', 'distance', 'ego_velocity'], is_default: false, is_active: true },
]

export function ConfigurationPage() {
  const [activeTab, setActiveTab] = useState<'system' | 'algorithms' | 'rewards' | 'routes' | 'parameters'>('system')
  const queryClient = useQueryClient()

  // Fetch system configuration
  const { data: systemConfig, isLoading: configLoading } = useQuery({
    queryKey: ['system-config'],
    queryFn: () => apiClient.getSystemConfiguration(),
  })

  // Fetch configuration status
  const { data: configStatus } = useQuery({
    queryKey: ['config-status'],
    queryFn: () => apiClient.getConfigurationStatus(),
    refetchInterval: 30000,
  })

  const { data: systemInfo } = useQuery({
    queryKey: ['system-info'],
    queryFn: () => apiClient.getSystemInfo(),
    refetchInterval: 60000,
  })

  // Fetch parameter ranges
  const { data: parameterRanges, isLoading: paramsLoading } = useQuery({
    queryKey: ['parameter-ranges'],
    queryFn: () => apiClient.getParameterRanges(),
  })

  const { data: routeFiles, isLoading: routesLoading, isError: routesError } = useQuery({
    queryKey: ['route-files'],
    queryFn: () => apiClient.listRouteFiles(),
  })

  // System config form
  const {
    register: registerSystem,
    handleSubmit: handleSystemSubmit,
    formState: { errors: systemErrors, isSubmitting: systemSubmitting },
    reset: resetSystem
  } = useForm<SystemConfigFormData>({
    resolver: zodResolver(systemConfigSchema),
  })

  // Update system configuration when data loads
  React.useEffect(() => {
    if (systemConfig) {
      resetSystem({
        carla_path: systemConfig.carla_path,
        default_timeout: systemConfig.default_timeout,
        max_concurrent_experiments: systemConfig.max_concurrent_experiments,
        default_iterations: systemConfig.default_iterations,
        default_search_method: systemConfig.default_search_method as any,
        default_reward_function: systemConfig.default_reward_function as any,
        log_level: systemConfig.log_level as any,
        cleanup_after_days: systemConfig.cleanup_after_days,
      })
    }
  }, [systemConfig, resetSystem])

  // Update system config mutation
  const updateSystemMutation = useMutation({
    mutationFn: (data: Partial<SystemConfiguration>) =>
      apiClient.updateSystemConfiguration(data),
    onSuccess: () => {
      toast.success('System configuration updated successfully!')
      queryClient.invalidateQueries({ queryKey: ['system-config'] })
      queryClient.invalidateQueries({ queryKey: ['config-status'] })
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.detail || 'Failed to update configuration')
    }
  })

  const onSystemSubmit = (data: SystemConfigFormData) => {
    updateSystemMutation.mutate(data)
  }

  const tabs = [
    { id: 'system', name: 'System Settings', icon: CogIcon },
    { id: 'algorithms', name: 'Search Algorithms', icon: BeakerIcon },
    { id: 'rewards', name: 'Reward Functions', icon: ChartBarIcon },
    { id: 'routes', name: 'Routes', icon: MapIcon },
    { id: 'parameters', name: 'Parameter Ranges', icon: AdjustmentsHorizontalIcon },
  ]

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="max-w-6xl mx-auto space-y-6"
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="text-3xl font-bold text-gray-900 dark:text-white">
            Configuration
          </h1>
          <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
            System defaults, algorithm availability, reward definitions, and scenario parameter ranges.
          </p>
        </div>
        {systemInfo && (
          <div className="grid grid-cols-3 gap-3 text-sm">
            <MetricTile label="Uptime" value={`${Math.max(0, Math.round(systemInfo.uptime / 60))}m`} />
            <MetricTile label="Active" value={String(systemInfo.active_experiments)} />
            <MetricTile label="Python" value={systemInfo.python_version} />
          </div>
        )}
      </div>

      {/* Configuration Status */}
      {configStatus && (
        <div className={clsx(
          'rounded-lg border bg-white p-4 shadow-sm dark:bg-gray-800',
          configStatus.is_valid
            ? 'border-green-200 dark:border-green-800'
            : 'border-red-200 dark:border-red-800'
        )}>
          <div className="flex items-start justify-between gap-4">
            <div className="flex items-start gap-3">
              {configStatus.is_valid ? (
                <CheckCircleIcon className="h-5 w-5 text-green-400" />
              ) : (
                <ExclamationTriangleIcon className="h-5 w-5 text-red-400" />
              )}
              <div>
                <h3 className="text-sm font-semibold text-gray-900 dark:text-white">
                  {configStatus.is_valid ? 'Configuration ready' : 'Configuration needs attention'}
                </h3>
                {(configStatus.errors.length > 0 || configStatus.warnings.length > 0) && (
                  <div className="mt-2 grid gap-1 text-sm">
                    {configStatus.errors.map((error, index) => (
                      <div key={index} className="text-red-700 dark:text-red-400">
                        {error}
                      </div>
                    ))}
                    {configStatus.warnings.map((warning, index) => (
                      <div key={index} className="text-yellow-700 dark:text-yellow-400">
                        {warning}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <StatusPill label="CARLA" status={configStatus.carla_available} />
              <StatusPill label="Apollo" status={configStatus.apollo_available} />
              <StatusPill label="Ranges" status={configStatus.parameter_ranges_loaded} />
              <StatusPill label="Output" status={configStatus.output_directory_writable} />
            </div>
          </div>
        </div>
      )}

      {/* Tab Navigation */}
      <div className="border-b border-gray-200 dark:border-gray-700">
        <nav className="-mb-px flex space-x-8">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as any)}
              className={clsx(
                'group inline-flex items-center py-2 px-1 border-b-2 font-medium text-sm',
                activeTab === tab.id
                  ? 'border-indigo-500 text-indigo-600 dark:text-indigo-400'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300 dark:text-gray-400 dark:hover:text-gray-300'
              )}
            >
              <tab.icon
                className={clsx(
                  'mr-2 h-5 w-5',
                  activeTab === tab.id
                    ? 'text-indigo-500 dark:text-indigo-400'
                    : 'text-gray-400 group-hover:text-gray-500'
                )}
              />
              {tab.name}
            </button>
          ))}
        </nav>
      </div>

      {/* Tab Content */}
      {activeTab === 'system' && (
        <SystemConfigurationTab
          configLoading={configLoading}
          register={registerSystem}
          errors={systemErrors}
          onSubmit={handleSystemSubmit(onSystemSubmit)}
          isSubmitting={systemSubmitting || updateSystemMutation.isPending}
          systemInfo={systemInfo}
        />
      )}

      {activeTab === 'algorithms' && (
        <SearchAlgorithmsTab systemInfo={systemInfo} />
      )}

      {activeTab === 'rewards' && (
        <RewardFunctionsTab systemInfo={systemInfo} />
      )}

      {activeTab === 'routes' && (
        <RouteSituationTab routeFiles={routeFiles} routesLoading={routesLoading} routesError={routesError} />
      )}

      {activeTab === 'parameters' && (
        <ParameterRangesTab
          parameterRanges={parameterRanges}
          paramsLoading={paramsLoading}
        />
      )}
    </motion.div>
  )
}

function MetricTile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border border-gray-200 bg-white px-3 py-2 text-right shadow-sm dark:border-gray-700 dark:bg-gray-800">
      <div className="text-xs text-gray-500 dark:text-gray-400">{label}</div>
      <div className="font-semibold text-gray-900 dark:text-white">{value}</div>
    </div>
  )
}

function StatusPill({ label, status }: { label: string; status: boolean }) {
  return (
    <div className={clsx(
      'rounded-md px-2 py-1 text-center font-medium',
      status
        ? 'bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300'
        : 'bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300'
    )}>
      {label}
    </div>
  )
}

function SearchAlgorithmsTab({ systemInfo }: { systemInfo?: SystemInfo }) {
  const methods = systemInfo?.available_search_methods?.length ? systemInfo.available_search_methods : FALLBACK_SEARCH_METHODS
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      {methods.map((method) => (
        <div key={method.name} className="rounded-lg border border-gray-200 bg-white p-5 shadow-sm dark:border-gray-700 dark:bg-gray-800">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h3 className="text-base font-semibold text-gray-900 dark:text-white">
                {method.label || method.name.toUpperCase()}
              </h3>
              <p className="mt-1 text-sm text-gray-600 dark:text-gray-300">{method.description}</p>
            </div>
            <span className={clsx(
              'rounded-md px-2 py-1 text-xs font-medium',
              method.is_available
                ? 'bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300'
                : 'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300'
            )}>
              {method.is_available ? 'Available' : method.requires_library || 'Unavailable'}
            </span>
          </div>
          <div className="mt-4 grid grid-cols-1 gap-2">
            {Object.entries(method.default_parameters).map(([key, value]) => (
              <div key={key} className="flex items-center justify-between rounded-md bg-gray-50 px-3 py-2 text-sm dark:bg-gray-700/50">
                <span className="font-mono text-gray-700 dark:text-gray-200">{key}</span>
                <span className="text-gray-500 dark:text-gray-300">{String(value)}</span>
              </div>
            ))}
            {Object.keys(method.default_parameters).length === 0 && (
              <div className="rounded-md bg-gray-50 px-3 py-2 text-sm text-gray-500 dark:bg-gray-700/50 dark:text-gray-300">
                No configurable defaults exposed.
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  )
}

function RewardFunctionsTab({ systemInfo }: { systemInfo?: SystemInfo }) {
  const rewards = systemInfo?.available_reward_functions?.length ? systemInfo.available_reward_functions : FALLBACK_REWARD_FUNCTIONS
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      {rewards.map((reward) => (
        <div key={reward.name} className="rounded-lg border border-gray-200 bg-white p-5 shadow-sm dark:border-gray-700 dark:bg-gray-800">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h3 className="text-base font-semibold text-gray-900 dark:text-white">
                {reward.name.replace(/_/g, ' ').replace(/\b\w/g, (char) => char.toUpperCase())}
              </h3>
              <p className="mt-1 text-sm text-gray-600 dark:text-gray-300">{reward.description}</p>
            </div>
            {reward.is_default && (
              <span className="rounded-md bg-indigo-100 px-2 py-1 text-xs font-medium text-indigo-700 dark:bg-indigo-900/40 dark:text-indigo-300">
                Default
              </span>
            )}
          </div>
          {reward.formula && (
            <code className="mt-4 block rounded-md bg-gray-50 px-3 py-2 text-xs text-gray-800 dark:bg-gray-700 dark:text-gray-100">
              {reward.formula}
            </code>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            {reward.variables.map((variable) => (
              <span key={variable} className="rounded-md bg-gray-100 px-2 py-1 font-mono text-xs text-gray-700 dark:bg-gray-700 dark:text-gray-200">
                {variable}
              </span>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

function pluralize(count: number, singular: string, plural = `${singular}s`) {
  return `${count} ${count === 1 ? singular : plural}`
}

function routeSituation(route: RouteListItem) {
  if (route.scenario_count <= 0) {
    return {
      label: 'No scenarios',
      description: 'Route geometry is available, but there are no scenario triggers to fuzz.',
      className: 'bg-gray-100 text-gray-700 dark:bg-gray-700 dark:text-gray-200',
      score: 20,
    }
  }
  if (route.fuzzable_parameter_count <= 0) {
    return {
      label: 'Scenario only',
      description: 'Scenarios are present, but no fuzzable parameters were detected.',
      className: 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/40 dark:text-yellow-200',
      score: 55,
    }
  }
  return {
    label: 'Fuzzing inputs',
    description: 'Scenarios and fuzzable parameters are available; runtime readiness still depends on the active system state.',
    className: 'bg-green-100 text-green-800 dark:bg-green-900/40 dark:text-green-200',
    score: 100,
  }
}

function RouteSituationTab({
  routeFiles,
  routesLoading,
  routesError,
}: {
  routeFiles?: RouteFileInfo[]
  routesLoading: boolean
  routesError: boolean
}) {
  const allRoutes = React.useMemo(
    () => routeFiles?.flatMap((file) => file.routes.map((route) => ({ ...route, source_file: file.filename }))) || [],
    [routeFiles],
  )
  const towns = React.useMemo(
    () => new Set(allRoutes.map((route) => route.town).filter(Boolean)).size,
    [allRoutes],
  )
  const scenarioRoutes = allRoutes.filter((route) => route.scenario_count > 0)
  const fuzzableRoutes = allRoutes.filter((route) => route.fuzzable_parameter_count > 0)

  if (routesLoading) {
    return (
      <div className="rounded-lg bg-white p-6 shadow dark:bg-gray-800">
        <div className="animate-pulse space-y-4">
          <div className="h-6 w-48 rounded bg-gray-200 dark:bg-gray-700" />
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {[...Array(6)].map((_, index) => (
              <div key={index} className="h-40 rounded bg-gray-200 dark:bg-gray-700" />
            ))}
          </div>
        </div>
      </div>
    )
  }

  if (routesError) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-6 text-sm text-red-700 shadow-sm dark:border-red-800 dark:bg-red-900/20 dark:text-red-300">
        Route metadata could not be loaded. Check the scenario API before using this view for route selection.
      </div>
    )
  }

  if (!routeFiles || routeFiles.length === 0 || allRoutes.length === 0) {
    return (
      <div className="rounded-lg bg-white p-12 text-center shadow dark:bg-gray-800">
        <MapIcon className="mx-auto h-12 w-12 text-gray-400" />
        <h3 className="mt-2 text-sm font-medium text-gray-900 dark:text-white">No routes found</h3>
        <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
          Route files will appear here after the scenario data directory is available.
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h3 className="text-xl font-semibold text-gray-900 dark:text-white">Route Situation</h3>
          <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
            Visual coverage of route files, towns, scenario load, and fuzzing surface.
          </p>
        </div>
        <div className="grid grid-cols-2 gap-3 text-sm md:grid-cols-4">
          <MetricTile label="Files" value={String(routeFiles.length)} />
          <MetricTile label="Routes" value={String(allRoutes.length)} />
          <MetricTile label="Fuzzable" value={String(fuzzableRoutes.length)} />
          <MetricTile label="Towns" value={String(towns)} />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <RouteCoverageTile
          label="Scenario coverage"
          value={`${scenarioRoutes.length}/${allRoutes.length}`}
          percentage={allRoutes.length ? Math.round((scenarioRoutes.length / allRoutes.length) * 100) : 0}
        />
        <RouteCoverageTile
          label="Fuzzing surface"
          value={`${fuzzableRoutes.length}/${allRoutes.length}`}
          percentage={allRoutes.length ? Math.round((fuzzableRoutes.length / allRoutes.length) * 100) : 0}
        />
        <RouteCoverageTile
          label="Route-only"
          value={String(allRoutes.length - scenarioRoutes.length)}
          percentage={allRoutes.length ? Math.round(((allRoutes.length - scenarioRoutes.length) / allRoutes.length) * 100) : 0}
          inverse
        />
      </div>

      {routeFiles.map((file) => (
        <section key={file.filename} className="space-y-3">
          <div className="flex min-w-0 flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
            <h4 className="text-base font-semibold text-gray-900 dark:text-white">{file.filename}</h4>
            <p className="min-w-0 break-all text-sm text-gray-500 dark:text-gray-400">
              {pluralize(file.total_routes, 'route')} from {file.file_path}
            </p>
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 xl:grid-cols-3">
            {file.routes.map((route) => (
              <RouteSituationCard key={`${file.filename}-${route.route_id}`} route={route} />
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}

function RouteCoverageTile({
  label,
  value,
  percentage,
  inverse = false,
}: {
  label: string
  value: string
  percentage: number
  inverse?: boolean
}) {
  const barClass = inverse ? 'bg-yellow-500' : 'bg-indigo-600'
  return (
    <div className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm dark:border-gray-700 dark:bg-gray-800">
      <div className="flex items-center justify-between">
        <div>
          <div className="text-xs font-medium uppercase text-gray-500 dark:text-gray-400">{label}</div>
          <div className="mt-1 text-lg font-semibold text-gray-900 dark:text-white">{value}</div>
        </div>
        <div className="text-sm font-medium text-gray-500 dark:text-gray-300">{percentage}%</div>
      </div>
      <div className="mt-3 h-2 rounded-full bg-gray-200 dark:bg-gray-700">
        <div className={`h-2 rounded-full ${barClass}`} style={{ width: `${percentage}%` }} />
      </div>
    </div>
  )
}

function RouteSituationCard({ route }: { route: RouteListItem }) {
  const situation = routeSituation(route)
  const scenarioLoad = Math.min(100, route.scenario_count * 25)
  const fuzzingSurface = Math.min(100, route.fuzzable_parameter_count * 8)

  return (
    <article className="rounded-lg border border-gray-200 bg-white p-5 shadow-sm dark:border-gray-700 dark:bg-gray-800">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h5 className="truncate text-base font-semibold text-gray-900 dark:text-white" title={route.route_name || route.route_id}>
            {route.route_name || `Route ${route.route_id}`}
          </h5>
          <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
            Route {route.route_id} {route.town ? `in ${route.town}` : ''}
          </p>
        </div>
        <span className={clsx('shrink-0 rounded-md px-2 py-1 text-xs font-medium', situation.className)}>
          {situation.label}
        </span>
      </div>

      <div className="mt-4 rounded-lg border border-gray-200 bg-gray-50 p-4 dark:border-gray-700 dark:bg-gray-900/30">
        <RouteMetricBar label="Scenario load" value={route.scenario_count} maxLabel="4+" percentage={scenarioLoad} color="bg-blue-500" />
        <RouteMetricBar label="Fuzzing surface" value={route.fuzzable_parameter_count} maxLabel="12+" percentage={fuzzingSurface} color="bg-green-500" />
        <RouteMetricBar label="Input coverage" value={situation.score} maxLabel="100" percentage={situation.score} color="bg-indigo-500" suffix="%" />
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 text-sm">
        <div>
          <div className="text-xs font-medium uppercase text-gray-500 dark:text-gray-400">Scenario load</div>
          <div className="mt-1 font-semibold text-gray-900 dark:text-white">{pluralize(route.scenario_count, 'scenario')}</div>
          <div className="mt-2 h-1.5 rounded-full bg-gray-200 dark:bg-gray-700">
            <div className="h-1.5 rounded-full bg-blue-500" style={{ width: `${scenarioLoad}%` }} />
          </div>
        </div>
        <div>
          <div className="text-xs font-medium uppercase text-gray-500 dark:text-gray-400">Fuzzing surface</div>
          <div className="mt-1 font-semibold text-gray-900 dark:text-white">
            {pluralize(route.fuzzable_parameter_count, 'fuzzable parameter')}
          </div>
          <div className="mt-2 h-1.5 rounded-full bg-gray-200 dark:bg-gray-700">
            <div className="h-1.5 rounded-full bg-green-500" style={{ width: `${fuzzingSurface}%` }} />
          </div>
        </div>
      </div>

      <p className="mt-4 text-sm text-gray-500 dark:text-gray-400">{situation.description}</p>
      {route.primary_scenario_type && (
        <div className="mt-3 inline-flex rounded-md bg-gray-100 px-2 py-1 font-mono text-xs text-gray-700 dark:bg-gray-700 dark:text-gray-200">
          {route.primary_scenario_type}
        </div>
      )}
    </article>
  )
}

function RouteMetricBar({
  label,
  value,
  maxLabel,
  percentage,
  color,
  suffix = '',
}: {
  label: string
  value: number
  maxLabel: string
  percentage: number
  color: string
  suffix?: string
}) {
  return (
    <div className="mb-3 last:mb-0">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-gray-600 dark:text-gray-300">{label}</span>
        <span className="text-gray-500 dark:text-gray-400">
          {value}{suffix} / {maxLabel}
        </span>
      </div>
      <div className="mt-1 h-1.5 rounded-full bg-gray-200 dark:bg-gray-700">
        <div className={`h-1.5 rounded-full ${color}`} style={{ width: `${percentage}%` }} />
      </div>
    </div>
  )
}

interface SystemConfigurationTabProps {
  configLoading: boolean
  register: UseFormRegister<SystemConfigFormData>
  errors: FieldErrors<SystemConfigFormData>
  onSubmit: React.FormEventHandler<HTMLFormElement>
  isSubmitting: boolean
  systemInfo?: SystemInfo
}

function SystemConfigurationTab({
  configLoading,
  register,
  errors,
  onSubmit,
  isSubmitting,
  systemInfo
}: SystemConfigurationTabProps) {
  const searchMethods: SearchMethodConfig[] = systemInfo?.available_search_methods?.length
    ? systemInfo.available_search_methods
    : FALLBACK_SEARCH_METHODS
  const rewardFunctions: RewardFunctionConfig[] = systemInfo?.available_reward_functions?.length
    ? systemInfo.available_reward_functions
    : FALLBACK_REWARD_FUNCTIONS

  if (configLoading) {
    return (
      <div className="bg-white dark:bg-gray-800 shadow rounded-lg p-6">
        <div className="animate-pulse space-y-4">
          {[...Array(8)].map((_, i) => (
            <div key={i} className="space-y-2">
              <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-1/4"></div>
              <div className="h-10 bg-gray-200 dark:bg-gray-700 rounded"></div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="bg-white dark:bg-gray-800 shadow rounded-lg">
      <div className="px-4 py-5 sm:p-6">
        <h3 className="text-lg leading-6 font-medium text-gray-900 dark:text-white mb-4">
          System Configuration
        </h3>

        <form onSubmit={onSubmit} className="space-y-6">
          {/* CARLA Configuration */}
          <div className="grid grid-cols-1 gap-6">
            <div>
              <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                CARLA Installation Path
              </label>
              <input
                type="text"
                {...register('carla_path')}
                className="mt-1 block w-full border-gray-300 dark:border-gray-600 rounded-md shadow-sm focus:ring-indigo-500 focus:border-indigo-500 dark:bg-gray-700 dark:text-white"
                placeholder="/path/to/CARLA_0.9.13"
              />
              {errors.carla_path && (
                <p className="mt-1 text-sm text-red-600">{errors.carla_path.message}</p>
              )}
            </div>
          </div>

          {/* Experiment Defaults */}
          <div className="border-t border-gray-200 dark:border-gray-700 pt-6">
            <h4 className="text-base font-medium text-gray-900 dark:text-white mb-4">
              Experiment Defaults
            </h4>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                  Default Timeout (seconds)
                </label>
                <input
                  type="number"
                  {...register('default_timeout', { valueAsNumber: true })}
                  className="mt-1 block w-full border-gray-300 dark:border-gray-600 rounded-md shadow-sm focus:ring-indigo-500 focus:border-indigo-500 dark:bg-gray-700 dark:text-white"
                />
                {errors.default_timeout && (
                  <p className="mt-1 text-sm text-red-600">{errors.default_timeout.message}</p>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                  Default Iterations
                </label>
                <input
                  type="number"
                  {...register('default_iterations', { valueAsNumber: true })}
                  className="mt-1 block w-full border-gray-300 dark:border-gray-600 rounded-md shadow-sm focus:ring-indigo-500 focus:border-indigo-500 dark:bg-gray-700 dark:text-white"
                />
                {errors.default_iterations && (
                  <p className="mt-1 text-sm text-red-600">{errors.default_iterations.message}</p>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                  Max Concurrent Experiments
                </label>
                <input
                  type="number"
                  {...register('max_concurrent_experiments', { valueAsNumber: true })}
                  className="mt-1 block w-full border-gray-300 dark:border-gray-600 rounded-md shadow-sm focus:ring-indigo-500 focus:border-indigo-500 dark:bg-gray-700 dark:text-white"
                />
                {errors.max_concurrent_experiments && (
                  <p className="mt-1 text-sm text-red-600">{errors.max_concurrent_experiments.message}</p>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                  Default Search Method
                </label>
                <select
                  {...register('default_search_method')}
                  className="mt-1 block w-full border-gray-300 dark:border-gray-600 rounded-md shadow-sm focus:ring-indigo-500 focus:border-indigo-500 dark:bg-gray-700 dark:text-white"
                >
                  {searchMethods.map((method) => (
                    <option key={method.name} value={method.name} disabled={!method.is_available}>
                      {method.label || method.name.toUpperCase()}{method.is_available ? '' : ` (${method.requires_library || 'unavailable'})`}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                  Default Reward Function
                </label>
                <select
                  {...register('default_reward_function')}
                  className="mt-1 block w-full border-gray-300 dark:border-gray-600 rounded-md shadow-sm focus:ring-indigo-500 focus:border-indigo-500 dark:bg-gray-700 dark:text-white"
                >
                  {rewardFunctions.map((reward) => (
                    <option key={reward.name} value={reward.name} disabled={!reward.is_active}>
                      {reward.name.replace(/_/g, ' ').replace(/\b\w/g, (char: string) => char.toUpperCase())}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {/* System Settings */}
          <div className="border-t border-gray-200 dark:border-gray-700 pt-6">
            <h4 className="text-base font-medium text-gray-900 dark:text-white mb-4">
              System Settings
            </h4>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                  Log Level
                </label>
                <select
                  {...register('log_level')}
                  className="mt-1 block w-full border-gray-300 dark:border-gray-600 rounded-md shadow-sm focus:ring-indigo-500 focus:border-indigo-500 dark:bg-gray-700 dark:text-white"
                >
                  <option value="DEBUG">Debug</option>
                  <option value="INFO">Info</option>
                  <option value="WARNING">Warning</option>
                  <option value="ERROR">Error</option>
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                  Cleanup After (days)
                </label>
                <input
                  type="number"
                  {...register('cleanup_after_days', { valueAsNumber: true })}
                  className="mt-1 block w-full border-gray-300 dark:border-gray-600 rounded-md shadow-sm focus:ring-indigo-500 focus:border-indigo-500 dark:bg-gray-700 dark:text-white"
                />
                {errors.cleanup_after_days && (
                  <p className="mt-1 text-sm text-red-600">{errors.cleanup_after_days.message}</p>
                )}
              </div>
            </div>
          </div>

          {/* Save Button */}
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={isSubmitting}
              className="inline-flex justify-center py-2 px-4 border border-transparent shadow-sm text-sm font-medium rounded-md text-white bg-indigo-600 hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 disabled:opacity-50"
            >
              {isSubmitting ? 'Saving...' : 'Save Configuration'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function ParameterRangesTab({
  parameterRanges,
  paramsLoading
}: {
  parameterRanges?: ParameterRange[]
  paramsLoading: boolean
}) {
  const [selectedScenarioType, setSelectedScenarioType] = useState<string>('')

  // Get unique scenario types
  const scenarioTypes = React.useMemo(() => {
    if (!parameterRanges) return []
    const types = new Set(parameterRanges.map(p => p.scenario_type).filter(Boolean))
    return Array.from(types)
  }, [parameterRanges])

  // Filter parameters by scenario type
  const filteredParameters = React.useMemo(() => {
    if (!parameterRanges) return []
    if (!selectedScenarioType) return parameterRanges
    return parameterRanges.filter(p => p.scenario_type === selectedScenarioType)
  }, [parameterRanges, selectedScenarioType])

  if (paramsLoading) {
    return (
      <div className="bg-white dark:bg-gray-800 shadow rounded-lg p-6">
        <div className="animate-pulse space-y-4">
          {[...Array(6)].map((_, i) => (
            <div key={i} className="flex items-center space-x-4">
              <div className="h-12 w-12 bg-gray-200 dark:bg-gray-700 rounded"></div>
              <div className="flex-1 space-y-2">
                <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-3/4"></div>
                <div className="h-3 bg-gray-200 dark:bg-gray-700 rounded w-1/2"></div>
              </div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Filters */}
      <div className="bg-white dark:bg-gray-800 shadow rounded-lg p-6">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-lg leading-6 font-medium text-gray-900 dark:text-white">
            Parameter Ranges
          </h3>
          <div className="flex items-center space-x-4">
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
              Scenario Type:
            </label>
            <select
              value={selectedScenarioType}
              onChange={(e) => setSelectedScenarioType(e.target.value)}
              className="border-gray-300 dark:border-gray-600 rounded-md shadow-sm focus:ring-indigo-500 focus:border-indigo-500 dark:bg-gray-700 dark:text-white"
            >
              <option value="">All types</option>
              {scenarioTypes.map((type) => (
                <option key={type} value={type}>
                  {type}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="text-sm text-gray-500 dark:text-gray-400">
          Showing {filteredParameters.length} of {parameterRanges?.length || 0} parameters
        </div>
      </div>

      {/* Parameters Grid */}
      {filteredParameters && filteredParameters.length > 0 ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {filteredParameters.map((param, index) => (
            <ParameterCard key={index} parameter={param} />
          ))}
        </div>
      ) : (
        <div className="bg-white dark:bg-gray-800 shadow rounded-lg p-12 text-center">
          <WrenchIcon className="mx-auto h-12 w-12 text-gray-400" />
          <h3 className="mt-2 text-sm font-medium text-gray-900 dark:text-white">
            No parameters found
          </h3>
          <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
            {selectedScenarioType
              ? 'No parameters found for the selected scenario type.'
              : 'No parameter ranges have been loaded yet.'
            }
          </p>
        </div>
      )}
    </div>
  )
}

function ParameterCard({ parameter }: { parameter: ParameterRange }) {
  return (
    <div className="bg-white dark:bg-gray-800 shadow rounded-lg p-6">
      <div className="flex items-start justify-between">
        <div className="flex-1">
          <h4 className="text-lg font-medium text-gray-900 dark:text-white">
            {parameter.parameter_name}
          </h4>
          {parameter.scenario_type && (
            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-indigo-100 text-indigo-800 dark:bg-indigo-900 dark:text-indigo-400 mt-1">
              {parameter.scenario_type}
            </span>
          )}
        </div>
        <AdjustmentsHorizontalIcon className="h-5 w-5 text-gray-400" />
      </div>

      <div className="mt-4 space-y-2">
        <div className="flex justify-between text-sm">
          <span className="text-gray-500 dark:text-gray-400">Range:</span>
          <span className="text-gray-900 dark:text-white">
            {parameter.min_value} - {parameter.max_value}
            {parameter.unit && ` ${parameter.unit}`}
          </span>
        </div>

        {parameter.default_value !== undefined && (
          <div className="flex justify-between text-sm">
            <span className="text-gray-500 dark:text-gray-400">Default:</span>
            <span className="text-gray-900 dark:text-white">
              {parameter.default_value}
              {parameter.unit && ` ${parameter.unit}`}
            </span>
          </div>
        )}
      </div>

      {parameter.description && (
        <div className="mt-4 text-sm text-gray-500 dark:text-gray-400">
          {parameter.description}
        </div>
      )}
    </div>
  )
}
