// 只把真正完成的部署作业当作成功基准；工作流本身可能因所有部署步骤跳过而成功。
async function findLastDeployment(github, owner, repo) {
  const runs = await github.rest.actions.listWorkflowRuns({
    owner, repo, workflow_id: 'deploy.yml', status: 'success', branch: 'main', per_page: 100,
  })
  let latestSha = ''
  let latestTime = -1
  let ambiguous = false
  for (const run of runs.data.workflow_runs) {
    const jobs = await github.rest.actions.listJobsForWorkflowRun({
      owner, repo, run_id: run.id, filter: 'latest', per_page: 100,
    })
    for (const job of jobs.data.jobs) {
      const match = /^Deploy ([0-9a-f]{40})$/.exec(job.name || '')
      const completed = Date.parse(job.completed_at)
      if (match && job.status === 'completed' && job.conclusion === 'success' && Number.isFinite(completed)
          && completed > latestTime) {
        latestSha = match[1]
        latestTime = completed
        ambiguous = false
      } else if (match && job.status === 'completed' && job.conclusion === 'success'
                 && Number.isFinite(completed) && completed === latestTime && latestSha !== match[1]) {
        ambiguous = true
      }
    }
  }
  // 旧工作流没有记录实际目标，或近期没有完成的部署：保守全量构建。
  return ambiguous ? '' : latestSha
}

module.exports = { findLastDeployment }
