/**
 * Test-only fakes for the microphone: navigator.mediaDevices.getUserMedia, MediaRecorder and
 * window.isSecureContext. jsdom has none of these. Call `uninstallFakeMedia()` in afterEach.
 */
import { vi, type Mock } from 'vitest'

export interface FakeTrack {
  kind: 'audio'
  stop: Mock<() => void>
}

export interface FakeMediaOptions {
  /** getUserMedia rejects with a DOMException of this name (e.g. 'NotAllowedError'). */
  getUserMediaError?: string
  /** Types MediaRecorder.isTypeSupported accepts (default: webm/opus only). */
  supportedTypes?: string[]
  /** Size of the recorded audio blob in bytes (default 2048; 0 = nothing recorded). */
  blobSize?: number
  /** Fire `onstop` on a later tick, as browsers do (default true). */
  asyncStop?: boolean
}

export class FakeMediaRecorder {
  static supportedTypes: string[] = ['audio/webm;codecs=opus']
  static instances: FakeMediaRecorder[] = []
  static blobSize = 2048
  static asyncStop = true

  static isTypeSupported(type: string): boolean {
    return FakeMediaRecorder.supportedTypes.includes(type)
  }

  readonly stream: MediaStream
  readonly mimeType: string
  state: 'inactive' | 'recording' | 'paused' = 'inactive'
  ondataavailable: ((event: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null
  onerror: (() => void) | null = null

  constructor(stream: MediaStream, options?: { mimeType?: string }) {
    this.stream = stream
    this.mimeType = options?.mimeType ?? ''
    FakeMediaRecorder.instances.push(this)
  }

  start() {
    this.state = 'recording'
  }

  stop() {
    if (this.state === 'inactive') return
    this.state = 'inactive'
    const finish = () => {
      const size = FakeMediaRecorder.blobSize
      this.ondataavailable?.({
        data: new Blob(size > 0 ? [new Uint8Array(size)] : [], {
          type: this.mimeType || 'audio/webm',
        }),
      })
      this.onstop?.()
    }
    if (FakeMediaRecorder.asyncStop) setTimeout(finish, 0)
    else finish()
  }
}

export function setSecureContext(value: boolean) {
  Object.defineProperty(window, 'isSecureContext', { value, configurable: true, writable: true })
}

export function installFakeMedia(options: FakeMediaOptions = {}) {
  setSecureContext(true)
  FakeMediaRecorder.instances = []
  FakeMediaRecorder.supportedTypes = options.supportedTypes ?? ['audio/webm;codecs=opus']
  FakeMediaRecorder.blobSize = options.blobSize ?? 2048
  FakeMediaRecorder.asyncStop = options.asyncStop ?? true
  const tracks: FakeTrack[] = []
  const getUserMedia = vi.fn(async (_constraints: MediaStreamConstraints) => {
    if (options.getUserMediaError) {
      throw new DOMException('Microphone error', options.getUserMediaError)
    }
    const track: FakeTrack = { kind: 'audio', stop: vi.fn() }
    tracks.push(track)
    return { getTracks: () => [track] } as unknown as MediaStream
  })
  Object.defineProperty(navigator, 'mediaDevices', {
    value: { getUserMedia },
    configurable: true,
    writable: true,
  })
  vi.stubGlobal('MediaRecorder', FakeMediaRecorder)
  return { getUserMedia, tracks, recorders: FakeMediaRecorder.instances }
}

export function uninstallFakeMedia() {
  vi.unstubAllGlobals()
  Reflect.deleteProperty(navigator, 'mediaDevices')
  Reflect.deleteProperty(window, 'isSecureContext')
}
