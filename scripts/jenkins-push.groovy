import hudson.model.*
import hudson.BulkChange
import jenkins.model.Jenkins
import jenkins.util.Timer
import java.util.concurrent.TimeUnit
import org.jenkinsci.plugins.workflow.job.WorkflowJob
import org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition

def j = Jenkins.get()
def job = j.getItem('openwrt-ci') ?: j.createProject(WorkflowJob, 'openwrt-ci')
def update = new BulkChange(job)
try {
    job.definition = new CpsFlowDefinition(new File('/opt/jenkins/openwrt/Jenkinsfile.ci').text, true)
    job.concurrentBuild = false
    // Earlier startup scripts appended a property on each restart.
    job.getAllProperties().findAll { it instanceof ParametersDefinitionProperty }.each {
        job.removeProperty(it)
    }
    job.addProperty(new ParametersDefinitionProperty(
        new StringParameterDefinition('CI_REF', 'refs/heads/ci/openwrt_native_build'),
        new StringParameterDefinition('CI_SHA', '')))
    update.commit()
} finally {
    update.abort()
}

def repo = new File(j.rootDir, 'gated.git')
def ref = 'refs/heads/ci/openwrt_native_build'
Timer.get().scheduleWithFixedDelay({
    try {
        if (job.isInQueue() || job.isBuilding() || j.isQuietingDown()) return
        def proc = new ProcessBuilder('git','ls-remote','origin',ref).directory(repo).start()
        if (!proc.waitFor(15, TimeUnit.SECONDS)) { proc.destroyForcibly(); return }
        def head = proc.inputStream.text.tokenize()
        if (proc.exitValue() || !head) return
        def last = job.lastBuild?.getAction(ParametersAction)?.getParameter('CI_SHA')?.value
        if (head[0] != last) {
            job.scheduleBuild2(0, new CauseAction(new hudson.triggers.SCMTrigger.SCMTriggerCause("Gitea ci/openwrt_native_build")),
                new ParametersAction(new StringParameterValue('CI_REF',ref), new StringParameterValue('CI_SHA',head[0])))
        }
    } catch(Exception e) {
        java.util.logging.Logger.getLogger('openwrt-ci').warning(e.toString())
    }
} as Runnable, 5, 30, TimeUnit.SECONDS)
