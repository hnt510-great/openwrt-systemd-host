pipeline {
    agent any
    parameters {
        choice(name: 'GATE', choices: ['commit', 'artifact', 'vm'], description: '源码、已有产物或单独运行 VM')
        choice(name: 'VM_SUITE', choices: ['auto', 'smoke', 'network', 'systemd', 'virtualization', 'desktop', 'upgrade', 'installer', 'all'], description: '默认按改动选择 VM 测试')
        choice(name: 'PROFILE', choices: ['auto', 'router', 'router-dev', 'desktop'], description: '产物测试默认读取构建配置')
        booleanParam(name: 'APK_ONLY', defaultValue: false, description: '产物测试跳过磁盘镜像和 ISO')
    }
    stages {
        stage('Tests') {
            when { expression { params.GATE != 'vm' } }
            steps {
                sh '''
                    set -eu
                    rm -f logs/host-tests.xml
                    set -- --gate "$GATE" -j4 --junit logs/host-tests.xml
                    if [ "$GATE" = artifact ]; then
                        if [ "$PROFILE" != auto ]; then set -- "$@" --profile "$PROFILE"; fi
                        if [ "$APK_ONLY" = true ]; then set -- "$@" --apk-only; fi
                    fi
                    python3 -B scripts/tests/run-host-tests.py "$@"
                '''
            }
            post {
                always {
                    junit 'logs/host-tests.xml'
                }
            }
        }
        stage('VM tests') {
            when { expression { params.GATE == 'vm' || (params.GATE == 'artifact' && !params.APK_ONLY) } }
            steps {
                sh '''
                    set -eu
                    rm -f logs/vm-tests/summary.json logs/vm-tests/junit.xml logs/vm-tests/*.log
                    set -- --gate vm --suite "$VM_SUITE"
                    if [ "$PROFILE" != auto ]; then set -- "$@" --profile "$PROFILE"; fi
                    if [ "$VM_SUITE" = auto ] && [ -n "${GIT_PREVIOUS_SUCCESSFUL_COMMIT:-}" ]; then
                        set -- "$@" --base "$GIT_PREVIOUS_SUCCESSFUL_COMMIT"
                    fi
                    python3 -B scripts/tests/run-host-tests.py "$@"
                '''
            }
            post {
                always {
                    archiveArtifacts artifacts: 'logs/vm-tests/summary.json,logs/vm-tests/junit.xml,logs/vm-tests/*.log', allowEmptyArchive: true
                    junit 'logs/vm-tests/junit.xml'
                }
            }
        }
    }
}
