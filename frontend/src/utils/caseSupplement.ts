/** 补生成只拼接用户勾选的片段，Unicode 码点计数与后台裁剪一致。 */
export const SUPPLEMENT_SOURCE_LIMIT = 20_000
export const SUPPLEMENT_MAX_CASES = 12

/** 保持源片段中的业务空白与大小写；选择框之间只增加段落分隔符。 */
export function supplementSource(parts: string[]) {
  const text = [...new Set(parts.map(part => part.trim()).filter(Boolean))].join('\n\n')
  const length = Array.from(text).length
  return { text, length, valid: length > 0 && length <= SUPPLEMENT_SOURCE_LIMIT }
}
