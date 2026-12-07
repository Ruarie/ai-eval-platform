/** 工作区名称上限，与 `POST /api/workspaces` 的 `name` max_length 一致。 */
export const WORKSPACE_NAME_MAX = 60

/** 去掉首尾空白后是否超过工作区名称上限。maxlength 挡不住粘贴赋值。 */
export function isWorkspaceNameTooLong(name: string): boolean {
  return name.trim().length > WORKSPACE_NAME_MAX
}
