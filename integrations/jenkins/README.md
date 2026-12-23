# Jenkins

The step `autopromptixTest` tests your AI functions, shows every test case in Jenkins, and keeps the
reports. It needs the plugins Pipeline and JUnit.

## Set up

1. In **Manage Jenkins → System → Global Trusted Pipeline Libraries**, add a library:
   - Name: `autopromptix`
   - Default version: the tag or branch you want to use
   - Retrieval: Modern SCM, Git, `https://github.com/dogfoot-brothers/autopromptix`
   - Library Path: `integrations/jenkins/`
2. Store your API key as a credential of the kind *Secret text*.

## Use

```groovy
@Library('autopromptix') _

pipeline {
    agent any
    environment {
        OPENAI_API_KEY = credentials('openai-api-key')
    }
    stages {
        stage('Prompt tests') {
            steps {
                sh 'python3 -m venv venv'
                sh 'venv/bin/pip install "autopromptix[openai] @ git+https://github.com/dogfoot-brothers/autopromptix"'
                autopromptixTest targets: ['my_app.py'], failUnder: 0.8, python: 'venv/bin/python'
            }
        }
    }
}
```

| Setting | Meaning | Default |
|---|---|---|
| `targets` | Python files or modules | required |
| `function` | Only this function | all |
| `failUnder` | Target score, 0 to 1 | the decorator's |
| `concurrency` | Test cases at the same time | 1 |
| `maxTokens`, `maxCost` | Stop when the tests used this many tokens or US dollars | no limit |
| `improve` | Also search for better prompts | `false` |
| `unstable` | A missed target makes the build unstable, not failed | `false` |
| `reportDir` | Folder for the reports | `autopromptix-report` |
| `python` | Python that has AutoPromptix | `python3` |

[Jenkinsfile.example](Jenkinsfile.example) does the same without the library.
