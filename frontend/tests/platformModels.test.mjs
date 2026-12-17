import assert from 'node:assert/strict'
import test from 'node:test'
import {
  hasConfiguredBuiltinModel,
  platformModelNotice,
} from '../src/utils/platformModels.ts'

const base = {
  visibility: 'platform',
  is_builtin: false,
  has_api_key: true,
  base_url: 'https://api.example.com/v1',
  model: 'example-chat',
}

test('平台模型说明：已配置新的服务器内置模型时只说明环境变量来源', () => {
  const profiles = [{ ...base, is_builtin: true }]
  assert.equal(hasConfiguredBuiltinModel(profiles), true)
  assert.match(platformModelNotice(profiles), /平台内置模型由服务器环境变量配置/)
})

test('平台模型说明：保留旧公共模型时明确数量，不再声称没有可用模型', () => {
  const profiles = [
    { ...base },
    { ...base, id: 'unusable', has_api_key: false },
    { ...base, visibility: 'personal', base_url: '' },
  ]
  assert.equal(hasConfiguredBuiltinModel(profiles), false)
  const notice = platformModelNotice(profiles)
  assert.match(notice, /已保留 1 个可用的平台公共模型/)
  assert.doesNotMatch(notice, /平台内置模型尚未配置/)
})

test('平台模型说明：没有可用公共模型时才提示尚未配置', () => {
  assert.equal(hasConfiguredBuiltinModel([]), false)
  assert.match(platformModelNotice([]), /平台内置模型尚未配置/)
})
