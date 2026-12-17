pipeline {
    agent any
    parameters {
        choice(name: 'GATE', choices: ['commit', 'artifact'], description: '源码测试或已有产物测试')
        choice(name: 'PROFILE', choices: ['auto', 'router', 'router-dev', 'desktop'], description: '产物测试默认读取构建配置')
        booleanParam(name: 'APK_ONLY', defaultValue: false, description: '产物测试跳过磁盘镜像和 ISO')
    }
    stages {
        stage('Tests') {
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
    }
}
