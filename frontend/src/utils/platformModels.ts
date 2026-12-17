import type { Profile } from '../api/types'

type PlatformModelProfile = Pick<
  Profile,
  'visibility' | 'is_builtin' | 'has_api_key' | 'base_url' | 'model'
>

/** 判断一个平台公共模型是否具备实际调用所需的三项配置。 */
function isUsablePlatformProfile(profile: PlatformModelProfile): boolean {
  return profile.visibility !== 'personal'
    && Boolean(profile.has_api_key)
    && Boolean(profile.base_url?.trim())
    && Boolean(profile.model?.trim())
}

/** 是否存在由服务器环境变量配置的可用内置模型。 */
export function hasConfiguredBuiltinModel(profiles: readonly PlatformModelProfile[]): boolean {
  return profiles.some(profile => Boolean(profile.is_builtin) && isUsablePlatformProfile(profile))
}

/**
 * 生成平台公共模型的准确说明。
 *
 * 旧平台模型仍可保留，但不能让页面同时出现“共有 1 个公共模型”和“尚未配置内置模型”
 * 而无解释；说明必须区分新的服务器内置模型与已保留的可用公共模型。
 */
export function platformModelNotice(profiles: readonly PlatformModelProfile[]): string {
  if (hasConfiguredBuiltinModel(profiles)) {
    return '平台内置模型由服务器环境变量配置并只读展示；更换请修改 PLATFORM_MODEL_BASE_URL、PLATFORM_MODEL_API_KEY、PLATFORM_MODEL_ID。'
  }
  const retainedCount = profiles.filter(profile => (
    !profile.is_builtin && isUsablePlatformProfile(profile)
  )).length
  if (retainedCount > 0) {
    return `当前未配置新的服务器内置模型；已保留 ${retainedCount} 个可用的平台公共模型，可继续使用。如需启用新的内置模型，请在服务器设置 PLATFORM_MODEL_BASE_URL、PLATFORM_MODEL_API_KEY、PLATFORM_MODEL_ID 后重启 API / Worker。`
  }
  return '平台内置模型尚未配置，请联系管理员在服务器设置 PLATFORM_MODEL_BASE_URL、PLATFORM_MODEL_API_KEY、PLATFORM_MODEL_ID。'
}
