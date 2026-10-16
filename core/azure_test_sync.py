import os
import base64
import subprocess
import requests
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv
from config.settings import settings

# Load environment variables if a .env file is present
load_dotenv()


class AzureDevOpsTestSync:
    """
    Reusable client to synchronize JUnit XML test execution results and Test Plans
    with Azure DevOps Test Management REST API (v7.1).
    """

    def __init__(
        self,
        organization: Optional[str] = None,
        project: Optional[str] = None,
        personal_access_token: Optional[str] = None
    ):
        self.organization = (
            organization
            or os.getenv("ADO_ORG")
            or os.getenv("AZURE_DEVOPS_ORG")
            or settings.AZURE_DEVOPS_ORG
        )
        self.project = (
            project
            or os.getenv("ADO_PROJECT")
            or os.getenv("AZURE_DEVOPS_PROJECT")
            or settings.AZURE_DEVOPS_PROJECT
        )
        self.pat = (
            personal_access_token
            or os.getenv("ADO_PAT")
            or os.getenv("AZURE_DEVOPS_PAT")
            or settings.AZURE_DEVOPS_PAT
            or self._resolve_git_credential_pat()
        )
        self.api_version = "7.1"

        if not all([self.organization, self.project, self.pat]):
            raise ValueError(
                "Azure DevOps credentials (ORG, PROJECT, PAT) are missing. Check your environment variables."
            )

        self.base_testplan_url = f"https://dev.azure.com/{self.organization}/{self.project}/_apis/testplan"
        self.base_test_url = f"https://dev.azure.com/{self.organization}/{self.project}/_apis/test"

    @staticmethod
    def _resolve_git_credential_pat() -> Optional[str]:
        """Fallback to retrieve PAT from local Git Credential Manager if ADO_PAT / AZURE_DEVOPS_PAT is not set."""
        try:
            proc = subprocess.run(
                ["git", "credential", "fill"],
                input="protocol=https\nhost=govidev.visualstudio.com\n\n",
                capture_output=True,
                text=True,
                timeout=5,
            )
            for line in proc.stdout.splitlines():
                if line.startswith("password="):
                    return line.split("=", 1)[1].strip()
        except Exception:
            pass
        return None

    def _get_headers(self) -> Dict[str, str]:
        """Generates HTTP Basic Authentication headers using the PAT (API v7.1)."""
        encoded_pat = base64.b64encode(f":{self.pat}".encode("ascii")).decode("ascii")
        return {
            "Content-Type": "application/json",
            "Authorization": f"Basic {encoded_pat}"
        }

    def _handle_response(self, response: requests.Response) -> Dict[str, Any]:
        """Validates HTTP status codes and handles error payloads."""
        if response.status_code in [200, 201]:
            return response.json() if response.content else {"status": "success"}
        else:
            raise RuntimeError(f"Azure DevOps API Error [{response.status_code}]: {response.text}")

    def create_test_plan(self, name: str, area_path: str, iteration: str) -> Dict[str, Any]:
        """Creates a new Test Plan. Endpoint: POST /_apis/testplan/plans"""
        url = f"{self.base_testplan_url}/plans"
        params = {"api-version": self.api_version}
        payload = {"name": name, "areaPath": area_path, "iteration": iteration}
        response = requests.post(url, headers=self._get_headers(), params=params, json=payload)
        return self._handle_response(response)

    def publish_test_run(
        self,
        name: str,
        plan_id: Optional[int],
        results: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Publishes automated test runs and results. Endpoint: POST /_apis/test/runs"""
        url = f"{self.base_test_url}/runs"
        params = {"api-version": self.api_version}
        payload: Dict[str, Any] = {
            "name": name,
            "automated": True,
            "isAutomated": True,
            "results": results
        }
        if plan_id:
            payload["planId"] = plan_id
            payload["plan"] = {"id": str(plan_id)}

        response = requests.post(url, headers=self._get_headers(), params=params, json=payload)
        # Fallback if the specified Test Plan ID does not exist in the target project
        if response.status_code not in [200, 201] and plan_id:
            payload.pop("planId", None)
            payload.pop("plan", None)
            response = requests.post(url, headers=self._get_headers(), params=params, json=payload)

        run_data = self._handle_response(response)
        run_id = run_data.get("id")

        # Attach test case results and mark run Completed if Azure DevOps created an empty run container
        if run_id and results and run_data.get("totalTests", 0) == 0:
            results_url = f"{self.base_test_url}/runs/{run_id}/results"
            requests.post(results_url, headers=self._get_headers(), params=params, json=results)
            requests.patch(
                f"{self.base_test_url}/runs/{run_id}",
                headers=self._get_headers(),
                params=params,
                json={"state": "Completed"}
            )

        return run_data

    def parse_and_upload_junit_xml(
        self,
        xml_file_path: str,
        run_name: str,
        plan_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Parses a JUnit XML file and maps it to Azure DevOps test results schema."""
        if not os.path.exists(xml_file_path):
            raise FileNotFoundError(f"JUnit XML report not found at: {xml_file_path}")

        tree = ET.parse(xml_file_path)
        root = tree.getroot()

        results = []
        test_suites = root.findall('.//testsuite') if root.tag != 'testsuite' else [root]

        for suite in test_suites:
            for case in suite.findall('testcase'):
                test_name = case.get('name', 'UnknownTest')
                class_name = case.get('classname', '')
                time_seconds = float(case.get('time', '0'))
                duration_ms = max(int(time_seconds * 1000), 1)

                outcome = "Passed"
                error_message = None
                stack_trace = None

                failure = case.find('failure')
                error = case.find('error')
                skipped = case.find('skipped')

                if failure is not None:
                    outcome = "Failed"
                    error_message = failure.get('message', 'Assertion Failure')
                    stack_trace = failure.text
                elif error is not None:
                    outcome = "Failed"
                    error_message = error.get('message', 'Execution Error')
                    stack_trace = error.text
                elif skipped is not None:
                    outcome = "NotExecuted"

                result_entry = {
                    "testCaseTitle": test_name,
                    "automatedTestName": f"{class_name}.{test_name}" if class_name else test_name,
                    "automatedTestStorage": "playwrightFrameworkPythonAzureDevops",
                    "automatedTestType": "Playwright Pytest",
                    "outcome": outcome,
                    "durationInMs": duration_ms,
                    "state": "Completed"
                }

                if error_message:
                    result_entry["errorMessage"] = error_message
                if stack_trace:
                    result_entry["stackTrace"] = stack_trace

                results.append(result_entry)

        print(f"-> Parsed {len(results)} test results from {xml_file_path}. Uploading to Azure DevOps...")
        return self.publish_test_run(name=run_name, plan_id=plan_id, results=results)


def run_and_sync_tests(
    test_plan_id: Optional[int] = None,
    xml_output_path: str = "output/artifacts/junit/test-results.xml",
    run_name: str = "Automated CI Pipeline Run",
    pytest_args: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Executes local pytest tests and automatically synchronizes results with Azure DevOps Test Plan.
    """
    os.makedirs(os.path.dirname(xml_output_path) or ".", exist_ok=True)
    cmd = ["pytest", f"--junitxml={xml_output_path}"]
    if pytest_args:
        cmd.extend(pytest_args)

    print("-> Executing local tests and generating JUnit XML report...")
    subprocess.run(cmd, check=False)

    print("-> Initializing Azure DevOps Test Sync client (API v7.1)...")
    client = AzureDevOpsTestSync()

    print(f"-> Uploading results to Azure DevOps Test Plan ID: {test_plan_id}...")
    response = client.parse_and_upload_junit_xml(
        xml_file_path=xml_output_path,
        run_name=run_name,
        plan_id=test_plan_id
    )
    print(f"-> Successfully synchronized! Azure DevOps Test Run ID: {response.get('id')}")
    return response


if __name__ == "__main__":
    PLAN_ID = int(os.getenv("ADO_TEST_PLAN_ID", str(settings.ADO_TEST_PLAN_ID)))
    run_and_sync_tests(test_plan_id=PLAN_ID)
