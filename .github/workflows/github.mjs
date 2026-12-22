export function convertPreCNameFlavorsMatrix(matrixData) {
    const matrix = JSON.parse(matrixData);
    let convertedMatrix = [];

    for (const flavor of matrix.include) {
        if ("cname" in flavor) {
            return matrixData;
        }

        convertedMatrix.push({ "cname": flavor["flavor"], "arch": flavor["arch"] });
    }

    return JSON.stringify({ "include": convertedMatrix });
}

export async function dispatchRetryWorkflow(core, githubActions, context, refName, retries = 1) {
    if (context.runAttempt >= retries) {
        core.setFailed("Workflow run failed permanently");
        return false;
    }

    if (refName == "") {
        core.setFailed("Workflow run retry requested refName is invalid");
        return false;
    }

    githubActions.createWorkflowDispatch({
        owner: context.repo.owner,
        repo: context.repo.repo,
        workflow_id: "github_rerun_workflow.yml",
        ref: refName,
        inputs: {
            run_id: String(context.runId),
            retries: String(retries)
        }
    });

    return true;
}

export function excludeFlavorsMatrix(matrixA, matrixB) {
    matrixA = flattenFlavorsMatrixByArch(matrixA);
    matrixB = flattenFlavorsMatrixByArch(matrixB);
    let resultMatrix = [];

    for (const arch in matrixA) {
        for (const cname of matrixA[arch]) {
            if (!matrixB.hasOwnProperty(arch) || !matrixB[arch].includes(cname)) {
                resultMatrix.push({ "arch": arch, "cname": cname });
            }
        }
    }

    return { "include": resultMatrix };
}

export function flattenFlavorsMatrixByArch(matrix) {
    let matrixByArch = {};

    for (const flavor of matrix.include) {
        if (!(flavor["arch"] in matrixByArch)) {
            matrixByArch[flavor["arch"]] = [];
        }

        matrixByArch[flavor["arch"]].push(flavor["cname"]);
    }

    return matrixByArch;
}

export function getGHCRRepositoryFromTarget(target) {
    let repository = "";

    switch(target) {
        case "release":
            repository = "ghcr.io/gardenlinux/gardenlinux";
            break;
        case "nightly":
            repository = "ghcr.io/gardenlinux/nightly";
            break;
    }

    return repository;
}

export function getGitHubSigningEnvironmentFromTarget(target) {
    let environment = "";

    switch(target) {
        case "release":
            environment = "oidc_aws_kms_release";
            break;
        case "nightly":
            environment = "oidc_aws_kms_nightly";
            break;
    }

    return environment;
}

export function getTestEnvironmentsEnabled(commaSeparatedTestsRequested) {
    const knownTests = ["chroot", "cloud", "oci", "qemu", "bare"];
    const testsRequested = commaSeparatedTestsRequested.split(",");
    let tests = [];

    for (const test of knownTests) {
        if (testsRequested.includes(test)) {
            tests.push(test);
        }
    }

    return tests;
}

export function getOCITargetedContainerMatrix(initialMatrix) {
    let targetedMatrix = [
        {
            "artifact_name": "container",
            "cname": "container",
            "subpath": ""
        },
        {
            "artifact_name": "container-pythonDev",
            "cname": "container-pythonDev",
            "subpath": "/container-python-dev"
        },
        {
            "artifact_name": "container-sslfips",
            "cname": "container-sslfips",
            "subpath": "/fips"
        }
    ];

    for (const flavor of initialMatrix.include) {
        if (flavor["arch"] != "amd64") {
            continue;
        }

        targetedMatrix.push({
            "artifact_name": flavor["cname"],
            "cname": flavor["cname"],
            "subpath": "/" + flavor["cname"]
        });
    }

    return { "include": targetedMatrix };
}

export function getOCITargetedIndexMatrix(initialMatrix) {
    let targetedMatrix = [];

    for (const container of getOCITargetedContainerMatrix(initialMatrix).include) {
        if (container["subpath"] in targetedMatrix) {
            continue;
        }

        targetedMatrix.push({ "subpath": container["subpath"] });
    }

    return { "include": targetedMatrix };
}

export function intersectFlavorsMatrix(matrixA, matrixB) {
    matrixA = flattenFlavorsMatrixByArch(matrixA);
    matrixB = flattenFlavorsMatrixByArch(matrixB);
    let intersectMatrix = [];

    for (const arch in matrixA) {
        if (!matrixB.hasOwnProperty(arch)) {
            continue;
        }

        for (const cname of matrixA[arch]) {
            if (matrixB[arch].includes(cname)) {
                intersectMatrix.push({ "arch": arch, "cname": cname });
            }
        }
    }

    return { "include": intersectMatrix };
}

export function isMatrixEmpty(matrix) {
    return (!Object.keys(matrix).includes('include') || matrix['include'].length < 1);
}

export async function retryWorkflow(core, githubActions, context, runID, retries) {
    if (isNaN(retries)) {
        core.setFailed("Workflow run retry requested retries are invalid");
        return false;
    }

    const workflowRun = await githubActions.getWorkflowRun({
        owner: context.repo.owner,
        repo: context.repo.repo,
        run_id: runID,
        exclude_pull_requests: true
    });

    if (workflowRun.data.run_attempt >= retries) {
        core.setFailed("Workflow run failed permanently");
        return false;
    }

    await githubActions.reRunWorkflowFailedJobs({
        owner: context.repo.owner,
        repo: context.repo.repo,
        run_id: runID
    });

    return true;
}
