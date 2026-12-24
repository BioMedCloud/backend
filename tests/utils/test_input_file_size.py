import pytest
from botocore.exceptions import ClientError

from src.utils import lambda_client as lambda_module
from src.utils.input_file_size import get_trusted_input_file_size
from src.utils.s3_client import s3_client


def mock_head_object(monkeypatch: pytest.MonkeyPatch, result):
    calls = []

    def head_object(**kwargs):
        calls.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return {"ContentLength": result}
    monkeypatch.setattr(s3_client.client, "head_object", head_object)
    return calls


S3_ERROR = ClientError({"Error": {"Code": "403", "Message": "Forbidden"}}, "HeadObject")


def test_s3_size_overrides_stored_size(monkeypatch: pytest.MonkeyPatch):
    calls = mock_head_object(monkeypatch, 123)
    assert get_trusted_input_file_size("t", "s3://bucket/uploads/a b?#c.zip", 999) == 123
    assert calls == [{"Bucket": "bucket", "Key": "uploads/a b?#c.zip"}]


@pytest.mark.parametrize("stored_size, expected", [(999, 999), (0, None), (None, None)])
def test_fall_back_to_stored_size(monkeypatch: pytest.MonkeyPatch, stored_size, expected):
    mock_head_object(monkeypatch, S3_ERROR)
    assert get_trusted_input_file_size("t", "s3://bucket/a.zip", stored_size) == expected


def test_cloud_drive_file_uses_stored_size(monkeypatch: pytest.MonkeyPatch):
    calls = mock_head_object(monkeypatch, 123)
    assert get_trusted_input_file_size("t", "https://www.dropbox.com/a.zip", 999) == 999
    assert calls == []


@pytest.mark.parametrize("size", [805306368, None])
@pytest.mark.parametrize("response", [
    {"jobId": "j"},  # older version of the Lambda function
    {"jobId": "j", "resourceTier": "small", "jobQueue": "q", "jobDefinition": "d"},
])
def test_start_task_sends_size(monkeypatch: pytest.MonkeyPatch, size, response):
    payloads = []
    monkeypatch.setattr(lambda_module.LambdaClient, "invoke",
                        lambda self, name, request_payload: payloads.append(request_payload) or response)
    assert lambda_module.start_task("t", "two_d_gaussian", "s3://b/a.zip", {}, size) == "j"
    assert payloads[0]["input_file_size_bytes"] == size
    # the payload passed to the container is unchanged
    assert set(payloads[0]["batch_payload"]) == {"bucket", "output_folder", "input_file_url", "config"}
