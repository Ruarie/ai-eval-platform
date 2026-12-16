import { defineStore } from 'pinia'
import { readStorage, writeStorage } from '../utils/storage.ts'

export type TestObjectMode = 'llm' | 'rag'

export const useModeStore = defineStore('mode', {
  state: () => ({
    mode: (readStorage('local', 'ae_mode') === 'rag' ? 'rag' : 'llm') as TestObjectMode,
  }),
  actions: {
    setMode(mode: TestObjectMode) {
      this.mode = mode
      writeStorage('local', 'ae_mode', mode)
    },
    toggle() {
      this.setMode(this.mode === 'llm' ? 'rag' : 'llm')
    },
  },
})
