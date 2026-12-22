// Controller init hook. The review can finish before or after archiveArtifacts.
import groovy.json.JsonSlurper
import hudson.FilePath
import hudson.Launcher
import hudson.model.ParametersAction
import hudson.model.StreamBuildListener
import jenkins.model.Jenkins
import jenkins.util.Timer
import java.util.concurrent.TimeUnit
import java.util.logging.Logger

def log = Logger.getLogger('openwrt-review')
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
    describe("${verdict} · ${count} 条意见${seconds} · 仅供参考")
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
    } catch (Exception e) {
        log.warning("Cannot refresh Gemini reviews: ${e}")
    }
} as Runnable, 5, 10, TimeUnit.SECONDS))
