node {
    try {
        deleteDir()
        stage('VM 自动化测试') {
            sh 'python3 -B /opt/jenkins/openwrt/scripts/jenkins-release.py vm'
        }
        stage('正式发布') {
            sh 'python3 -B /opt/jenkins/openwrt/scripts/jenkins-release.py publish'
        }
    } finally {
        archiveArtifacts artifacts: 'logs/**', allowEmptyArchive: true
        junit testResults: 'logs/**/*.xml', allowEmptyResults: true
    }
}
