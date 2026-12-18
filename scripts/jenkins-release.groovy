import hudson.BulkChange
import hudson.model.ParametersDefinitionProperty
import hudson.model.StringParameterDefinition
import jenkins.model.Jenkins
import org.jenkinsci.plugins.workflow.job.WorkflowJob
import org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition

// Job configuration only. Account provisioning is local to the controller.
def pipeline = new File('/opt/jenkins/openwrt/Jenkinsfile').text
def j = Jenkins.get()
def job = j.getItem('openwrt-release') ?: j.createProject(WorkflowJob, 'openwrt-release')
def update = new BulkChange(job)
try {
    job.definition = new CpsFlowDefinition(pipeline, true)
    job.concurrentBuild = false
    // Remove all legacy copies, including those hidden by the property map.
    job.getAllProperties().findAll { it instanceof ParametersDefinitionProperty }.each {
        job.removeProperty(it)
    }
    job.addProperty(new ParametersDefinitionProperty(
        new StringParameterDefinition('CANDIDATE', '', '候选目录名')))
    update.commit()
} finally {
    update.abort()
}
