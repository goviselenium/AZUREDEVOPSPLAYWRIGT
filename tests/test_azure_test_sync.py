import os
import tempfile
from unittest.mock import MagicMock, patch
import pytest
from core.azure_test_sync import AzureDevOpsTestSync, run_and_sync_tests


SAMPLE_JUNIT_XML = """<?xml version="1.0" encoding="utf-8"?>
<testsuites>
  <testsuite name="pytest" errors="0" failures="1" skipped="1" tests="3" time="2.45">
    <testcase classname="tests.test_planner" name="test_planner_agent_decomposition" time="0.52" />
    <testcase classname="tests.test_healer" name="test_healer_failure_case" time="1.10">
      <failure message="AssertionError: Locator not found">Traceback: Locator failed</failure>
    </testcase>
    <testcase classname="tests.test_rag" name="test_skipped_case" time="0.01">
      <skipped message="Skipped by condition" />
    </testcase>
  </testsuite>
</testsuites>
"""


def test_azure_devops_test_sync_headers():
    client = AzureDevOpsTestSync(
        organization="govidev",
        project="Frameworks",
        personal_access_token="dummy_pat_token"
    )
    headers = client._get_headers()
    assert headers["Content-Type"] == "application/json"
    assert headers["Authorization"].startswith("Basic ")


@patch("core.azure_test_sync.requests.post")
@patch("core.azure_test_sync.requests.patch")
def test_parse_and_upload_junit_xml(mock_patch, mock_post):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b'{"id": 99901, "totalTests": 3}'
    mock_response.json.return_value = {"id": 99901, "totalTests": 3}
    mock_post.return_value = mock_response

    with tempfile.TemporaryDirectory(dir="output") as tmp_dir:
        xml_path = os.path.join(tmp_dir, "sample-results.xml")
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(SAMPLE_JUNIT_XML)

        client = AzureDevOpsTestSync(
            organization="govidev",
            project="Frameworks",
            personal_access_token="dummy_pat_token"
        )
        res = client.parse_and_upload_junit_xml(
            xml_file_path=xml_path,
            run_name="Unit Test Run",
            plan_id=1045
        )

        assert res["id"] == 99901
        assert mock_post.called
        sent_payload = mock_post.call_args.kwargs["json"]
        assert sent_payload["name"] == "Unit Test Run"
        assert sent_payload["planId"] == 1045
        assert len(sent_payload["results"]) == 3
        assert sent_payload["results"][0]["outcome"] == "Passed"
        assert sent_payload["results"][1]["outcome"] == "Failed"
        assert sent_payload["results"][1]["errorMessage"] == "AssertionError: Locator not found"
        assert sent_payload["results"][2]["outcome"] == "NotExecuted"
