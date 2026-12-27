import darkredPin from '../assets/images/darkred.png'
import darkredSquare from '../assets/images/darkredSquare.png'
import face1 from '../assets/images/1.png'
import face2 from '../assets/images/2.png'
import face3 from '../assets/images/3.png'
import face4 from '../assets/images/4.png'
import face5 from '../assets/images/5.png'
import face6 from '../assets/images/6.png'
import face7 from '../assets/images/7.png'
import greenPin from '../assets/images/green.png'
import greenSquare from '../assets/images/greenSquare.png'
import greyPin from '../assets/images/grey.png'
import orangePin from '../assets/images/orange.png'
import orangeSquare from '../assets/images/orangeSquare.png'
import purplePin from '../assets/images/purple.png'
import purpleSquare from '../assets/images/purpleSquare.png'
import redPin from '../assets/images/red.png'
import redSquare from '../assets/images/redSquare.png'
import yellowPin from '../assets/images/yellow.png'
import yellowSquare from '../assets/images/yellowSquare.png'

import type { TranslationTree } from '../i18n/translations'

export type AqiBandKey =
  | 'unknown'
  | 'good'
  | 'moderate'
  | 'sensitive'
  | 'unhealthy'
  | 'veryUnhealthy'
  | 'hazardous'
  | 'beyond'

export type AqiBand = {
  key: AqiBandKey
  min: number | null
  max: number | null
  rangeText: string
  color: string
  textColor: string
  softBg: string
  pinIcon: string
  faceIcon: string
  squareIcon: string | null
}

export const AQI_BANDS: readonly AqiBand[] = [
  {
    key: 'good',
    min: 0,
    max: 50,
    rangeText: '0 – 50',
    color: '#0f9d63',
    textColor: '#ffffff',
    softBg: 'rgba(15, 157, 99, 0.16)',
    pinIcon: greenPin,
    faceIcon: face1,
    squareIcon: greenSquare,
  },
  {
    key: 'moderate',
    min: 51,
    max: 100,
    rangeText: '51 – 100',
    color: '#ffd700',
    textColor: '#1a1d20',
    softBg: 'rgba(255, 215, 0, 0.24)',
    pinIcon: yellowPin,
    faceIcon: face2,
    squareIcon: yellowSquare,
  },
  {
    key: 'sensitive',
    min: 101,
    max: 150,
    rangeText: '101 – 150',
    color: '#ff8c00',
    textColor: '#ffffff',
    softBg: 'rgba(255, 140, 0, 0.18)',
    pinIcon: orangePin,
    faceIcon: face3,
    squareIcon: orangeSquare,
  },
  {
    key: 'unhealthy',
    min: 151,
    max: 200,
    rangeText: '151 – 200',
    color: '#e52521',
    textColor: '#ffffff',
    softBg: 'rgba(229, 37, 33, 0.16)',
    pinIcon: redPin,
    faceIcon: face4,
    squareIcon: redSquare,
  },
  {
    key: 'veryUnhealthy',
    min: 201,
    max: 300,
    rangeText: '201 – 300',
    color: '#8f3f97',
    textColor: '#ffffff',
    softBg: 'rgba(143, 63, 151, 0.18)',
    pinIcon: purplePin,
    faceIcon: face5,
    squareIcon: purpleSquare,
  },
  {
    key: 'hazardous',
    min: 301,
    max: 500,
    rangeText: '301+',
    color: '#7e0023',
    textColor: '#ffffff',
    softBg: 'rgba(126, 0, 35, 0.18)',
    pinIcon: darkredPin,
    faceIcon: face6,
    squareIcon: darkredSquare,
  },
] as const

export const UNKNOWN_AQI_BAND: AqiBand = {
  key: 'unknown',
  min: null,
  max: null,
  rangeText: '—',
  color: '#8f8f8f',
  textColor: '#ffffff',
  softBg: 'rgba(143, 143, 143, 0.18)',
  pinIcon: greyPin,
  faceIcon: face7,
  squareIcon: null,
}

export const BEYOND_AQI_BAND: AqiBand = {
  key: 'beyond',
  min: 501,
  max: null,
  rangeText: '> 500',
  color: '#7e0023',
  textColor: '#ffffff',
  softBg: 'rgba(126, 0, 35, 0.22)',
  pinIcon: darkredPin,
  faceIcon: face6,
  squareIcon: darkredSquare,
}

export function getAqiBand(rawValue: number | string | null | undefined): AqiBand {
  if (rawValue === null || rawValue === undefined || rawValue === '') {
    return UNKNOWN_AQI_BAND
  }
  const value = typeof rawValue === 'number' ? rawValue : Number(rawValue)
  if (!Number.isFinite(value) || value < 0) {
    return UNKNOWN_AQI_BAND
  }
  if (value <= 50) return AQI_BANDS[0]
  if (value <= 100) return AQI_BANDS[1]
  if (value <= 150) return AQI_BANDS[2]
  if (value <= 200) return AQI_BANDS[3]
  if (value <= 300) return AQI_BANDS[4]
  if (value <= 500) return AQI_BANDS[5]
  return BEYOND_AQI_BAND
}

export function getAqiLabel(band: AqiBand, t: TranslationTree): string {
  return t.aqi[band.key]
}

export type SoundBandKey = 'suitable' | 'sensitive' | 'annoying' | 'hazardous' | 'unknown'

export type SoundBand = {
  key: SoundBandKey
  color: string
  textColor: string
}

export function getSoundBand(
  rawValue: number | string | null | undefined,
  isNighttime = false,
): SoundBand {
  if (rawValue === null || rawValue === undefined || rawValue === '') {
    return { key: 'unknown', color: '#8f8f8f', textColor: '#ffffff' }
  }
  const v = typeof rawValue === 'number' ? rawValue : Number(rawValue)
  if (!Number.isFinite(v) || v <= 0) {
    return { key: 'unknown', color: '#8f8f8f', textColor: '#ffffff' }
  }
  const [t1, t2, t3] = isNighttime ? [50, 55, 60] : [60, 65, 70]
  if (v <= t1) return { key: 'suitable', color: '#0f9d63', textColor: '#ffffff' }
  if (v <= t2) return { key: 'sensitive', color: '#ffd700', textColor: '#1a1d20' }
  if (v <= t3) return { key: 'annoying', color: '#ff8c00', textColor: '#ffffff' }
  return { key: 'hazardous', color: '#e52521', textColor: '#ffffff' }
}
