import boto3
import pytest
from moto import mock_aws

from infraglance.collectors import Context

REGION = "us-east-1"


@pytest.fixture
def ctx(monkeypatch):
    """A Context on moto's in-memory AWS: no network, no real account."""
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        yield Context("dev", "123456789012", REGION, "Service", boto3.Session(region_name=REGION))
