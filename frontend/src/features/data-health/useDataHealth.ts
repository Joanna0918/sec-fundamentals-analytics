import { useCallback, useEffect, useMemo, useState } from 'react'

import { apiClient, type DataHealthApi } from '../../api/client'
import type {
  Company,
  DataQuality,
  MetricMetadata,
  Publication,
} from '../../api/contracts'
import {
  buildCoverageMatrix,
  qualityTotals,
} from '../../lib/presentation'

type LoadState = 'loading' | 'ready' | 'error'

function message(error: unknown): string {
  return error instanceof Error ? error.message : 'The analytics request failed.'
}

export function useDataHealth(api: DataHealthApi = apiClient) {
  const [state, setState] = useState<LoadState>('loading')
  const [companies, setCompanies] = useState<Company[]>([])
  const [metadata, setMetadata] = useState<MetricMetadata[]>([])
  const [quality, setQuality] = useState<DataQuality[]>([])
  const [publication, setPublication] = useState<Publication | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setState('loading')
    setError(null)
    Promise.all([
      api.companies(controller.signal),
      api.metricMetadata(controller.signal),
      api.dataHealth(controller.signal),
      api.health(controller.signal),
    ])
      .then(([companyResponse, metadataResponse, healthResponse, publicationResponse]) => {
        setCompanies(companyResponse.data)
        setMetadata(metadataResponse.data)
        setQuality(healthResponse.data.quality)
        setPublication(publicationResponse.data.publication)
        setState('ready')
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === 'AbortError') return
        setError(message(reason))
        setState('error')
      })
    return () => controller.abort()
  }, [api, version])

  const matrix = useMemo(
    () => buildCoverageMatrix(companies, metadata, quality),
    [companies, metadata, quality],
  )
  const totals = useMemo(() => qualityTotals(matrix), [matrix])

  return {
    state,
    companies,
    metadata,
    quality,
    publication,
    matrix,
    totals,
    error,
    retry: useCallback(() => setVersion((current) => current + 1), []),
  }
}
