// Controller init hook. The review can finish before or after archiveArtifacts.
import groovy.json.JsonSlurper
import hudson.BulkChange
import hudson.FilePath
import hudson.Launcher
import hudson.model.BooleanParameterDefinition
import hudson.model.ChoiceParameterDefinition
import hudson.model.ParametersAction
import hudson.model.ParametersDefinitionProperty
import hudson.model.StreamBuildListener
import hudson.model.TextParameterDefinition
import jenkins.model.Jenkins
import jenkins.util.Timer
import java.util.concurrent.TimeUnit
import java.util.logging.Logger
import org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition
import org.jenkinsci.plugins.workflow.job.WorkflowJob

def log = Logger.getLogger('openwrt-review')
// This job only saves review preferences. Keep them off the source and release jobs.
def controller = Jenkins.get()
def settingsJob = controller.getItem('openwrt-review-settings') ?:
        controller.createProject(WorkflowJob, 'openwrt-review-settings')
def savedBuild = -1
def refreshSettings = {
    def number = settingsJob.lastSuccessfulBuild?.number ?: 0
    if (number == savedBuild) return
    def proc = new ProcessBuilder('/usr/bin/python3', '-I', '-B',
            '/opt/jenkins/openwrt/scripts/jenkins_review.py', '--show-settings').start()
    def options = new JsonSlurper().parse(proc.inputStream, 'UTF-8')
    if (proc.waitFor() != 0) throw new IOException('Cannot load Gemini review settings')
    def choices = [options.effort] + (options.efforts - options.effort)
    def update = new BulkChange(settingsJob)
    try {
        settingsJob.description = "Gemini Neon 当前推理等级为 ${options.effort}。" +
            '点击“带参数构建”（Build with Parameters）编辑并保存设置。仅影响新入队的审查，不触发源码构建、合入或发布。'
        settingsJob.concurrentBuild = false
        // Pass literal text through a file. Never interpolate the prompt into shell commands.
        settingsJob.definition = new CpsFlowDefinition('''node {
    stage('保存 Gemini 审查设置') {
        try {
            writeFile file: 'prompt.txt', text: params.GEMINI_PROMPT, encoding: 'UTF-8'
            sh '/usr/bin/python3 -I -B /opt/jenkins/openwrt/scripts/jenkins_review.py --save-settings < prompt.txt'
        } finally {
            deleteDir()
        }
    }
}''', true)
        settingsJob.getAllProperties().findAll { it instanceof ParametersDefinitionProperty }.each {
            settingsJob.removeProperty(it)
        }
        settingsJob.addProperty(new ParametersDefinitionProperty(
            new ChoiceParameterDefinition('GEMINI_EFFORT', choices as String[], 'Gemini Neon 推理等级，默认 high。'),
            new TextParameterDefinition('GEMINI_PROMPT', options.prompt,
                '审查提示词，最多 32 KiB。提交身份、只读要求和输出格式由系统补充。参数会保留在构建历史中，请勿填写密钥。'),
            new BooleanParameterDefinition('RESET_DEFAULTS', false, '忽略上面的输入，恢复默认提示词和 high 推理等级。')))
        update.commit()
        savedBuild = number
    } finally {
        update.abort()
    }
}

def prefix = 'Gemini 审查 · '
def labels = [approve: '建议合入', request_changes: '建议修改', incomplete: '未完成']
def publish = { run ->
    def manager = run.artifactManager
    def archive = manager.root()
    def summary = archive.child('logs/summary.json')
    if (!summary.isFile() || archive.child('logs/review.json').isFile()) return true
    def ci = summary.open().withCloseable { new JsonSlurper().parse(it, 'UTF-8') }
    def sha = run.getAction(ParametersAction)?.getParameter('CI_SHA')?.value
    if (!ci.review || !(sha ==~ /[a-f0-9]{40}/) || ci.commit != sha ||
            ci.build_number != run.number) return true

    def describe = { message ->
        // Replace only our line. Keep any user-written description.
        def lines = (run.description ?: '').readLines().findAll { !it.startsWith(prefix) }
        def text = ([prefix + message] + lines).join('\n')
        if (text != run.description) run.setDescription(text)
    }
    if (!ci.review.queued) {
        describe(ci.review.skipped == 'docs-only' ? '已跳过（仅文档变更）' : '未入队')
        return true
    }
    def dir = new File('/var/lib/openwrt-ci/checks', sha)
    def file = new File(dir, 'review.json')
    def ticket = new File(Jenkins.get().rootDir, "openwrt-reviews/${run.number}-${sha}.json")
    // The worker removes the ticket after both files have been published.
    if (ticket.isFile()) {
        describe('等待审查结果')
        return false
    }
    def review = file.isFile() ? new JsonSlurper().parse(file, 'UTF-8') : null
    if (review?.build_number != run.number || review.commit != sha || review.base != ci.review.base) {
        describe('未完成 · 无匹配报告')
        return true
    }
    def verdict = labels[review.verdict] ?: '未完成'
    def seconds = review.seconds instanceof Number ? " · ${review.seconds} 秒" : ''
    def count = review.findings instanceof List ? review.findings.size() : 0
    def listener = new StreamBuildListener(System.out)
    manager.archive(new FilePath(dir), new Launcher.LocalLauncher(listener), listener,
                    ['logs/review.md': 'review.md', 'logs/review.json': 'review.json'])
    def effort = review.effort ? " · ${review.effort}" : ''
    describe("${verdict}${effort} · ${count} 条意见${seconds} · 仅供参考")
    return true
}

// On restart recover unfinished reviews. Afterwards revisit only queued builds.
def pending = new LinkedHashSet<Integer>()
def seen = 0
def refresh = {
    def job = Jenkins.get().getItem('openwrt-ci')
    if (!job) return
    def latest = job.lastCompletedBuild
    for (def run = latest; run && run.number > seen; run = run.previousBuild) {
        pending.add(run.number)
    }
    seen = latest?.number ?: 0
    pending.removeAll { number ->
        try {
            def run = job.getBuildByNumber(number)
            return !run || publish(run)
        } catch (Exception e) {
            log.warning("Cannot attach Gemini review to #${number}: ${e}")
            return false
        }
    }
}

def context = Jenkins.get().servletContext
def key = 'openwrt.review.timer'
context.getAttribute(key)?.cancel(false)
context.setAttribute(key, Timer.get().scheduleWithFixedDelay({
    try {
        refresh()
        refreshSettings()
    } catch (Exception e) {
        log.warning("Cannot refresh Gemini reviews: ${e}")
    }
} as Runnable, 5, 10, TimeUnit.SECONDS))
