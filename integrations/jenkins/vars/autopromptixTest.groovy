/**
 * Tests the prompts of AI functions in a Jenkins pipeline. See ../README.md.
 *
 *   autopromptixTest targets: ['my_app.py'], failUnder: 0.8
 *
 * Settings: targets (required), function, failUnder, improve, concurrency, maxTokens, maxCost,
 * reportDir ('autopromptix-report'), python ('python3'), unstable (true: a missed
 * target makes the build unstable, not failed).
 */
def call(Map settings) {
    if (!settings.targets) {
        error 'autopromptixTest needs targets, for example: targets: ["my_app.py"]'
    }
    String reportDir = settings.reportDir ?: 'autopromptix-report'
    List<String> command = [settings.python ?: 'python3', '-m', 'autopromptix', 'test']
    command.addAll(settings.targets)
    if (settings.function) {
        command << "--function=${settings.function}".toString()
    }
    if (settings.failUnder != null) {
        command << "--fail-under=${settings.failUnder}".toString()
    }
    if (settings.concurrency) {
        command << "--concurrency=${settings.concurrency}".toString()
    }
    if (settings.maxTokens) {
        command << "--max-tokens=${settings.maxTokens}".toString()
    }
    if (settings.maxCost) {
        command << "--max-cost=${settings.maxCost}".toString()
    }
    if (settings.improve) {
        command << '--improve'
    }
    for (ending in ['html', 'xml', 'json']) {
        command << "--report=${reportDir}/report.${ending}".toString()
    }

    int status = sh(label: 'AutoPromptix', script: quote(command), returnStatus: true)

    // Shows every test case in Jenkins. This also marks the build unstable if one failed.
    junit testResults: "${reportDir}/report.xml", allowEmptyResults: true
    archiveArtifacts artifacts: "${reportDir}/*", allowEmptyArchive: true

    if (status == 1 && settings.unstable) {
        unstable 'A function missed its target score'
    } else if (status != 0) {
        error([1: 'A function missed its target score', 3: 'A budget ended the prompt tests early']
            .get(status, 'The prompt tests could not run'))
    }
}

/** One shell command. Quotes keep the shell from reading anything in the values. */
@NonCPS
private static String quote(List<String> words) {
    return words.collect { "'" + it.toString().replace("'", "'\\''") + "'" }.join(' ')
}
