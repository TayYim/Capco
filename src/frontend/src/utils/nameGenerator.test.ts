import { describe, expect, it } from 'vitest'
import { validateExperimentName } from './nameGenerator'

describe('validateExperimentName', () => {
  it('accepts compact descriptive experiment names', () => {
    expect(validateExperimentName('Short BA Smoke')).toEqual({ isValid: true })
  })

  it('rejects empty and unsafe experiment names', () => {
    expect(validateExperimentName('')).toEqual({
      isValid: false,
      error: 'Name cannot be empty',
    })
    expect(validateExperimentName('bad/name')).toEqual({
      isValid: false,
      error: 'Name cannot contain these characters: < > : " / \\ | ? *',
    })
  })
})
